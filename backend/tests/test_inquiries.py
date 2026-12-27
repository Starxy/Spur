"""A researcher starts on an empty board and gives the lead only a goal and selected sources."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest

from spur.research.inquiries.worker import run_inquiry_once
from spur.research.inquiries.grounding import UnsupportedClaim, verify_claim, verify_outcome

from .support import BASE
from .test_executor import receiver
from .test_research import ROOT, desk, edit, snapshot


def new_study(client, goal="更换上架顺序后，每批书都更快了吗？", title="还书上架"):
    study = uuid4().hex
    edit(client, {"type": "create", "title": title, "goal": goal}, study)
    return study


def order(**overrides):
    return {
        "action": "start", "id": uuid4().hex, "revision": 1, "consent": "local_inquiry_9",
        "materials": [
            {"name": "计时.csv", "text": "批次,原来,现在\r\nR1,21,16\r\nR2,22,27\r\n"},
            {"name": "值班簿.txt", "text": "封面\nR2 遇到检修\n其他班次未登记"},
        ],
    } | overrides


def url(study):
    return ROOT + "/" + study + "/inquiries"


def submit(client, study, body, status=200):
    response = client.post(url(study), json=body)
    assert response.status_code == status, response.text
    return response.json()


def state(client, study, run=None):
    result = client.get(url(study), params={"run": run} if run else {})
    assert result.status_code == 200, result.text
    return result.json()["current"]


def test_start_binds_goal_files_and_roster_once_before_background_work(desk, receiver):
    study = new_study(desk)
    assert state(desk, study) is None
    assert snapshot(desk, study)["cards"] == []
    body = order()
    for _ in range(2):
        assert submit(desk, study, body) == {"id": body["id"]}
    submit(desk, study, body | {"materials": body["materials"][1:]}, 409)
    submit(desk, study, order(), 409)
    run = state(desk, study)
    assert run["state"] == "running" and run["question"] == "更换上架顺序后，每批书都更快了吗？"
    assert [m["name"] for m in run["sources"]] == ["计时.csv", "值班簿.txt"]
    assert run["sources"][0]["columns"] == ["批次", "原来", "现在"]
    assert run["sources"][0]["rows"] == 2 and run["sources"][1]["lines"] == 3
    assert len(run["turns"]) == 1 and run["turns"][0]["actor"] == "lead"
    assert run["turns"][0]["status"] == "queued" and run["turns"][0]["operationId"]
    source = desk.get(url(study) + "/" + run["id"] + "/sources/M1")
    assert source.json()["text"] == body["materials"][0]["text"]
    assert source.json()["rev"] == run["sources"][0]["rev"]
    other = new_study(desk)
    assert desk.get(url(other) + "?run=" + run["id"]).status_code == 404
    assert desk.get(url(other) + "/" + run["id"] + "/sources/M1").status_code == 404
    assert not receiver.attempts


def team(receiver, respond):
    envelope = receiver.body

    def reply(body):
        context = json.loads(body["messages"][1]["content"])
        answer = respond(context)
        return envelope | {"message": {"role": "assistant", "content": json.dumps(answer)}}

    receiver.body = reply


def launch(first="小数"):
    return {
        "plan": ["逐批比对同批图书的耗时", "查清反例有无现场记录"],
        "assignment": {"member": first, "question": "每一批用时怎样变化？",
                       "query": {"tool": "compare", "source": "M1", "columns": ["现在", "原来"]}},
    }


def passage(context):
    if context["phase"] == "plan":
        return launch()
    if context["phase"] == "report":
        observation = context["evidence"]
        if observation["id"] == "E1":
            finding = "有批次变慢。" if observation["facts"]["increased"] else "都更快。"
        else:
            return {"lines": [2], "limit": "检修的影响还要复查。", "cites": ["E2"]}
        return {"finding": finding, "limit": "不能据此推断原因。", "cites": [observation["id"]]}
    seen = context["history"]
    if len(seen) == 1 and seen[0]["evidence"]["facts"]["increased"]:
        return {"cites": ["E1"], "move": {
            "action": "assign", "why": "有一批反而变慢了，需要查阅 M2 的现场记录。",
            "assignment": {"member": "拾文", "question": "这批书上架时发生了什么？",
                           "query": {"tool": "search", "source": "M2", "term": "R2"}},
        }}
    return {"cites": [item["evidence"]["id"] for item in seen], "move": {
        "action": "needs_input" if len(seen) > 1 else "answer",
        "summary": "检修期间的数据还要复查。" if len(seen) > 1 else "每批都变快了。",
        "next": "在相同条件下再测一次。",
    }}


def run_team(db, count):
    for _ in range(count):
        assert run_inquiry_once(db)


def test_lead_uses_member_and_tool_results_to_replan_after_one_measurement_changes(desk, db, receiver):
    study = new_study(desk)
    body = order()
    team(receiver, passage)
    submit(desk, study, body)
    run_team(db, 5)
    first = state(desk, study)
    assert first["state"] == "needs_input"
    steps = first["turns"]
    assert [turn["actor"] for turn in steps] == ["lead", "data", "lead", "papers", "lead"]
    assert all(t["status"] == "done" and t["requests"] == 1 for t in steps)
    assert steps[0]["answer"]["plan"] == launch()["plan"]
    assert steps[0]["observation"]["facts"]["meanChange"] == 0
    assert steps[0]["observation"]["query"]["columns"] == ["原来", "现在"]
    assert steps[0]["observation"]["rows"][1]["line"] == 3
    assert steps[0]["observation"]["rows"][1]["change"] == 5
    assert steps[2]["observation"]["rows"] == [{"line": 2, "text": "R2 遇到检修"}]
    assert steps[4]["answer"]["cites"] == ["E1", "E2"]
    assert len(receiver.attempts) == 5
    prompts = [json.loads(b["messages"][1]["content"]) for _, b in receiver.attempts]
    assert "检修" not in str(prompts[:3]) and "其他班次" not in str(prompts)
    assert prompts[2]["history"][0]["report"] == steps[1]["answer"]
    assert prompts[4]["history"][1]["report"] == steps[3]["answer"]
    materials = [
        {"name": "计时.csv", "text": body["materials"][0]["text"].replace("22,27", "22,20")},
        {"rev": first["sources"][1]["rev"]},
    ]
    submit(desk, study, order(materials=materials, parent=first["id"]))
    run_team(db, 3)
    revised = state(desk, study)
    assert revised["state"] == "answered" and revised["parent"] == first["id"]
    assert len(receiver.attempts) == 8 and len(revised["turns"]) == 3
    assert revised["sources"][0]["rev"] != first["sources"][0]["rev"]
    assert revised["sources"][1] == first["sources"][1]
    assert revised["turns"][0]["observation"]["facts"]["meanChange"] == -3.5
    assert revised["turns"][2]["answer"]["move"]["summary"] == "每批都变快了。"
    assert state(desk, study, first["id"]) == first
    assert not snapshot(desk, study)["reports"] and not snapshot(desk, study)["cards"]


def test_invented_number_requires_a_new_accounted_correction_not_more_tool_work(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, order())

    def mistake(context):
        if context["phase"] != "decide":
            return passage(context)
        corrected = "feedback" in context
        return {"move": {"action": "answer", "summary": "有一批变慢了。" if corrected else "平均用时为 35.83 分钟。",
                          "next": "复测异常批次。"}, "cites": ["E1"]}

    team(receiver, mistake)
    run_team(db, 3)
    pending = state(desk, study)
    assert pending["state"] == "running"
    assert pending["turns"][2]["reason"] == "unsupported number"
    assert pending["turns"][2]["answer"] is None and pending["turns"][2]["requests"] == 1
    run_team(db, 1)
    current = state(desk, study)
    assert current["state"] == "answered"
    assert current["turns"][-1]["answer"]["move"]["summary"] == "有一批变慢了。"
    assert len(receiver.attempts) == 4
    assert sum(1 for t in current["turns"] if t["observation"]) == 1
    assert current["turns"][0]["observation"]["facts"]["meanBefore"] == 21.5
    assert current["turns"][0]["observation"]["facts"]["meanAfter"] == 21.5


def test_custom_member_can_be_chosen_for_a_group_summary_with_a_missing_value(desk, db, receiver):
    study = new_study(desk, "按馆区对比开放时长，有没有漏记？")
    member = dict(id=uuid4().hex, name="朝夕", role="运营记录", instructions="列出时长及缺项。", avatar="leaf")
    edit(desk, {"type": "agent", "revision": 1, "agent": member}, study)
    files = [{"name": "运营.tsv", "text": "区域\t时长\n甲\t2.5\n乙\t9\n甲\t3.5\n乙\t\n甲\t待查"}]
    submit(desk, study, order(materials=files, revision=2))
    edit(desk, {"type": "agent", "revision": 2, "agent": member | {"name": "子夜"}}, study)

    def summary(c):
        if c["phase"] == "plan":
            assert "朝夕" in c["team"]
            return {"plan": ["核实有效记录和漏记"], "assignment": {
                "member": "朝夕", "question": "各馆区平均时长是多少？",
                "query": {"tool": "summarize", "source": "M1", "column": "时长", "groupBy": "区域"},
            }}
        if c["phase"] == "report":
            assert c["role"]["instructions"] == member["instructions"]
            return {"finding": "乙馆有一次漏记。", "limit": "甲馆有待查。", "cites": ["E1"]}
        return {"move": {"action": "needs_input", "summary": "先找回漏记。", "next": "补记时长。"}, "cites": ["E1"]}

    team(receiver, summary)
    run_team(db, 3)
    run = state(desk, study)
    assert run["turns"][1]["actor"] == member["id"] and run["turns"][1]["name"] == "朝夕"
    evidence = run["turns"][0]["observation"]
    assert evidence["facts"]["skipped"] == 2 and evidence["facts"]["skippedLines"] == [5, 6]
    assert [(r["group"], r["count"], r["mean"]) for r in evidence["rows"]] == [("甲", 2, 3), ("乙", 1, 9)]
    assert evidence["rows"][0]["lines"] == [2, 4]


def test_text_only_count_and_search_have_no_dependency_on_the_example_or_timing_headers(desk, db, receiver):
    study = new_study(desk, "两个版本的展签在展出日期上是否有冲突？")
    documents = [{"name": "第一稿.md", "text": "一层\n展出日期：周六\n"}, {"name": "二稿.txt", "text": "展出日期：周日"}]
    submit(desk, study, order(materials=documents))

    def compare_text(c):
        if c["phase"] == "plan":
            return {"plan": ["确认第一稿的日期", "核对二稿"], "assignment": {
                "member": "拾文", "question": "第一稿写的哪天？", "query": {"tool": "read", "source": "M1", "start": 2},
            }}
        if c["phase"] == "report":
            return {"lines": [c["evidence"]["rows"][0]["line"]], "limit": "仅代表本稿。", "cites": [c["evidence"]["id"]]}
        if len(c["history"]) == 1:
            return {"cites": ["E1"], "move": {"action": "assign", "why": "还要确认第二稿。", "assignment": {
                "member": "方差", "question": "二稿写的哪天？", "query": {"tool": "search", "source": "M2", "term": "日期"},
            }}}
        return {"cites": ["E1", "E2"], "move": {"action": "answer", "summary": "周六和周日不一致。", "next": "核对展期。"}}

    team(receiver, compare_text)
    run_team(db, 5)
    result = state(desk, study)
    assert result["state"] == "answered"
    assert result["turns"][-1]["answer"]["move"]["summary"] == "周六和周日不一致。"
    for _, packet in receiver.attempts:
        assert "Q48" not in str(packet) and "short_answers" not in str(packet)
    assert "一层" not in str(receiver.attempts)


@pytest.mark.parametrize("issue", ["outsider", "cross_source", "bad_column", "fake_cite", "repetition", "unlisted_tool"])
def test_out_of_scope_actions_stop_before_new_work(desk, db, receiver, issue):
    study = new_study(desk)
    body = order()
    submit(desk, study, body)

    def attempt(c):
        answer = passage(c)
        if c["phase"] == "plan":
            work = answer["assignment"]
            if issue == "outsider":
                work["member"] = "别的课题成员"
            if issue == "cross_source":
                work["query"]["source"] = "M6"
            if issue == "bad_column":
                work["query"]["columns"][0] = "没有的列名"
            if issue == "unlisted_tool":
                work["query"]["tool"] = "unlisted"
        elif issue == "fake_cite":
            answer["cites"] = ["E4"]
        elif c["phase"] == "decide" and issue == "repetition":
            answer["move"]["assignment"] = launch("拾文")["assignment"]
            answer["move"]["why"] = "再算一次。"
        return answer

    team(receiver, attempt)
    count = {"fake_cite": 2, "repetition": 3}.get(issue, 1)
    run_team(db, count)
    run = state(desk, study)
    assert run["state"] == "invalid" and run["turns"][-1]["answer"] is None
    assert not run_inquiry_once(db) and len(receiver.attempts) == count


def test_inquiry_cannot_send_after_a_grant_change_or_read_through_an_unscoped_url(desk, db, receiver):
    study = new_study(desk)
    cmd = order()
    submit(desk, study, cmd)
    team(receiver, passage)
    run_team(db, 1)
    run = state(desk, study)
    rev = run["sources"][1]["rev"]
    assert desk.get(BASE + "/artifacts/" + rev + "/content").status_code == 404
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE artifact_grant SET revision=revision+1 WHERE rev=%s", (rev,))
    run_team(db, 1)
    assert state(desk, study)["state"] == "withheld"
    assert len(receiver.attempts) == 1
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE artifact_grant SET can_read=false WHERE rev=%s", (rev,))
    assert desk.get(url(study)).status_code == 403
    assert desk.get(url(study) + "/" + run["id"] + "/sources/M1").status_code == 403
    submit(desk, study, cmd, 403)
    assert "值班簿" not in str(snapshot(desk, study))
    submit(desk, study, order(materials=[{"name": "新.txt", "text": "重新开始。"}]))
    assert state(desk, study)["state"] == "running"


def test_manual_resume_only_before_a_request_and_lost_reply_is_not_retried(desk, db, receiver):
    study = new_study(desk)
    body = order()
    models, receiver.models = receiver.models, []
    submit(desk, study, body)
    run_team(db, 1)
    first = state(desk, study)
    turn = first["turns"][0]
    assert first["state"] == "unavailable" and turn["requests"] == 0
    resume = {"action": "resume", "id": first["id"], "operationId": turn["operationId"]}
    submit(desk, study, resume | {"operationId": "other"}, 409)
    receiver.models, receiver.status = models, None
    submit(desk, study, resume)
    run_team(db, 1)
    after = state(desk, study)
    assert after["state"] == "unknown" and after["turns"][0]["operationId"] == turn["operationId"]
    submit(desk, study, resume, 409)
    submit(desk, study, body)
    assert not run_inquiry_once(db) and len(receiver.attempts) == 1
    assert after == state(desk, study)


def test_two_workers_and_stop_during_call_never_duplicate_or_adopt_late_work(desk, db, receiver):
    study = new_study(desk)
    body = order()
    submit(desk, study, body)
    sent, release = Event(), Event()

    def wait_for_stop(context):
        sent.set()
        assert release.wait(8)
        return launch()

    team(receiver, wait_for_stop)
    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = pool.submit(run_inquiry_once, db)
        try:
            assert sent.wait(5)
            assert not run_inquiry_once(db)
            assert state(desk, study)["turns"][0]["status"] == "running"
            for _ in range(2):
                submit(desk, study, {"action": "stop", "id": body["id"]})
        finally:
            release.set()
        assert worker.result(timeout=8)
    result = state(desk, study)
    assert len(receiver.attempts) == 1 and len(result["turns"]) == 1
    assert result["state"] == "stopped" and result["turns"][0]["requests"] == 1
    assert not result["turns"][0]["answer"] and not run_inquiry_once(db)


def test_invalid_material_is_identified_by_physical_line_and_the_whole_order_rolls_back(desk, receiver):
    study = new_study(desk)
    item = order()
    item["materials"].append({"name": "错误.csv", "text": "a,b\r\n\r\n1,2,3\r\n"})
    problem = submit(desk, study, item, 422)
    assert problem["file"] == 3 and problem["line"] == 3
    assert state(desk, study) is None and not receiver.attempts
    submit(desk, study, order(materials=[]), 422)
    submit(desk, study, order(consent="without"), 422)
    submit(desk, study, order(revision=42), 409)
    submit(desk, study, order(materials=[{"rev": "someone-elses-file"}]), 422)
    submit(desk, study, order(id=item["id"]))


def test_text_member_may_select_only_the_lines_the_tool_actually_returned(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, order())

    def select_unseen_line(c):
        if c["phase"] == "plan":
            return {"plan": ["核查值班簿"], "assignment": {
                "member": "拾文", "question": "值班簿中哪条与这批书有关？",
                "query": {"tool": "search", "source": "M2", "term": "R2"},
            }}
        return {"lines": [3], "limit": "相关性待确认。", "cites": ["E1"]}

    team(receiver, select_unseen_line)
    run_team(db, 2)
    current = state(desk, study)
    assert current["state"] == "invalid"
    assert current["turns"][1]["reason"] == "unknown evidence"
    assert len(receiver.attempts) == 2
    assert current["turns"][1]["answer"] is None
    assert not run_inquiry_once(db)


def test_per_order_budget_prohibits_a_fifth_delegation(desk, db, receiver):
    study = new_study(desk, "各场次的报名分布是否相同？")
    data = [{"name": f"报名{i}.csv", "text": "时间,场地\n早,甲\n早,乙\n晚,乙\n,甲"} for i in range(5)]
    submit(desk, study, order(materials=data))

    def investigate(c):
        if c["phase"] == "report":
            return {"finding": "有空白记录。", "limit": "需要查报名表。", "cites": [c["evidence"]["id"]]}
        index = len(c.get("history", [])) + 1
        work = {"member": "方差", "question": "统计各时段", "query": {"tool": "count", "source": f"M{index}", "column": "时间"}}
        if c["phase"] == "plan":
            return {"plan": ["核实各组频次"], "assignment": work}
        return {"cites": c["references"], "move": {"action": "assign", "why": "需对照下一组", "assignment": work}}

    team(receiver, investigate)
    run_team(db, 9)
    run = state(desk, study)
    assert run["state"] == "invalid"
    assert len(receiver.attempts) == run["maxTurns"] == len(run["turns"]) == 9
    assert "Assignment" not in receiver.attempts[-1][1]["format"]["$defs"]
    assert not run_inquiry_once(db)
    evidence = run["turns"][0]["observation"]
    assert evidence["facts"]["groups"] == 3 and evidence["facts"]["blank"] == 1
    assert evidence["rows"][0] == {"group": "早", "count": 2, "lines": [2, 3]}


def test_fully_read_document_cannot_be_queried_again_with_a_new_start_line(desk, db, receiver):
    study = new_study(desk, "两份通知是否一致？")
    submit(desk, study, order(materials=[{"name": "早.txt", "text": "器材\n讲座"}, {"name": "晚.txt", "text": "讲座"}]))

    def reassign(c):
        if c["phase"] == "report":
            return {"lines": [2], "limit": "还有一份通知待查。", "cites": ["E1"]}
        work = {"member": "拾文", "question": "查通知", "query": {"tool": "read", "source": "M1", "start": 1}}
        if c["phase"] == "plan":
            return {"plan": ["对比两份通知"], "assignment": work}
        assert "M1" not in c["available"] and "M2" in c["available"]
        work["query"]["start"] = 2
        return {"cites": ["E1"], "move": {"action": "assign", "why": "请再读一次", "assignment": work}}

    team(receiver, reassign)
    run_team(db, 3)
    result = state(desk, study)
    assert result["state"] == "invalid" and result["turns"][-1]["reason"] == "repeated query"
    assert not run_inquiry_once(db)


def test_unread_source_is_not_empty_and_coincidence_is_not_causation():
    evidence = [{"id": "E1", "facts": {}, "query": {"source": "M1"}, "rows": [{"text": "线路变更"}]}]
    with pytest.raises(UnsupportedClaim, match="causal claim"):
        verify_claim("该批次变慢因线路变更。", evidence, "")
    with pytest.raises(UnsupportedClaim, match="unread source"):
        verify_claim("但 M2 为空。", evidence, "", "M2")
    verify_claim("原因不明，还要查 M2。", evidence, "", "M2")
    verify_claim("因材料未提供计数，无法计算占比。", evidence, "")
    verify_claim("由于缺少对照，无法判断。", evidence, "")
    with pytest.raises(UnsupportedClaim, match="missing input"):
        verify_outcome("answer", "因缺少基数无法计算占比。", "补充记录。")
    verify_outcome("needs_input", "因缺少基数无法计算占比。", "补充记录。")
    verify_claim("未确认是否因线路变更而变慢。", evidence, "")
    verify_claim("数据无法说明因果。", evidence, "")
    with pytest.raises(UnsupportedClaim, match="unsupported number"):
        verify_claim("M2 记录了 X27。", evidence, "", "M2")


def test_whole_column_summary_reports_its_scope_and_lead_can_request_a_breakdown(desk, db, receiver):
    study = new_study(desk, "各站平均等车多久？")
    submit(desk, study, order(materials=[{"name": "记录.tsv", "text": "站点\t分钟\n甲\t9\n乙\t17\n乙\t19"}]))

    def compare(c):
        if c["phase"] == "report":
            return {"finding": "本次查询有结果。", "limit": "范围仅限记录。", "cites": [c["evidence"]["id"]]}
        work = {"member": "方差", "question": "平均等候时间是多少？", "query": {
            "tool": "summarize", "column": "分钟", "groupBy": "", "source": "M1",
        }}
        if c["phase"] == "plan":
            return {"plan": ["比较站点等候时间"], "assignment": work}
        if len(c["history"]) == 1:
            work["query"]["groupBy"] = "站点"
            return {"cites": ["E1"], "move": {"action": "assign", "why": "整体平均值不能说明各站的情况。", "assignment": work}}
        return {"cites": ["E2"], "move": {"action": "answer", "summary": "甲站平均9分钟，乙站平均18分钟。", "next": "检查时段。"}}

    team(receiver, compare)
    run_team(db, 5)
    result = state(desk, study)
    assert result["state"] == "answered"
    observations = [t["observation"] for t in result["turns"] if t["observation"]]
    assert observations[0]["facts"]["distinct"] == {"站点": 2}
    assert observations[0]["rows"][0]["group"] is None
    assert observations[0]["rows"][0]["mean"] == 15
    assert [r["mean"] for r in observations[1]["rows"]] == [9, 18]
    assert "groupBy" in receiver.attempts[0][1]["format"]["$defs"]["Summarize"]["required"]


def test_line_numbers_follow_only_cr_and_lf_like_the_browser_and_the_csv_reader():
    from spur.research.inquiries.sources import parse

    raw = "地点,时长\r\n北\u2028街,19\r南街,20\n"
    doc = parse(1, "记录.csv", raw)
    assert doc.lines == ["地点,时长", "北\u2028街,19", "南街,20"]
    assert [n for n, _ in doc.rows] == [2, 3]


def test_group_ratio_uses_matched_totals_excludes_invalid_rows_and_names_its_inputs(desk, db, receiver):
    study = new_study(desk, "两条线路各有多少乘客预约了座位？占乘客总数的百分之几？")
    submit(desk, study, order(materials=[{
        "name": "预约.csv", "text": "线路,乘客,预约\n甲,10,2\n乙,15,9\n甲,40,18\n丙,0,3\n乙,5,缺\n丙,-1,0",
    }]))

    def ratios(c):
        if c["phase"] == "plan":
            return {"plan": ["按线路合计有效记录，比较占比"], "assignment": {
                "member": "小数", "question": "有效记录中预约乘客占比是多少？",
                "query": {"tool": "ratio", "source": "M1", "numerator": "预约", "denominator": "乘客", "groupBy": "线路"},
            }}
        if c["phase"] == "report":
            return {"finding": "甲线路有效记录中预约占40%。", "limit": "丙没有可用的分母。", "cites": ["E1"]}
        return {"cites": ["E1"], "move": {"action": "needs_input", "summary": "乙线路有效记录预约占60%。",
                                            "next": "补齐缺失的预约数，复查没有有效乘客数的记录。"}}

    team(receiver, ratios)
    run_team(db, 3)
    run = state(desk, study)
    assert run["state"] == "needs_input"
    result = run["turns"][0]["observation"]
    assert result["facts"]["skippedLines"] == [5, 6, 7]
    assert [(r["group"], r["percent"], r["lines"]) for r in result["rows"]] == [
        ("甲", 40, [2, 4]), ("乙", 60, [3]), ("丙", None, []),
    ]
    row = result["rows"][0]
    assert (row["numeratorSum"], row["denominatorSum"], row["mean"]) == (20, 50, 10)
    assert result["query"]["numerator"] == "预约" and result["query"]["denominator"] == "乘客"


def test_a_count_is_not_a_percent_even_if_the_same_number_occurs_in_the_evidence():
    records = [{"id": "E1", "facts": {"total": 60}, "query": {"tool": "count", "source": "M1"}, "rows": []}]
    with pytest.raises(UnsupportedClaim, match="unverified percent"):
        verify_claim("完成率是60%。", records, "")
    verify_claim("共有60条记录。", records, "")
    verify_claim("还不确定是否达到60%。", records, "能否达到60%？")
    measured = [{"id": "E2", "facts": {}, "query": {"tool": "ratio", "source": "M1"},
                 "rows": [{"group": "甲", "percent": 63.2555, "mean": 60}]}]
    verify_claim("甲为63.26%。", measured, "")
    with pytest.raises(UnsupportedClaim, match="unverified percent"):
        verify_claim("甲占60%。", measured, "")


@pytest.mark.parametrize("action, proposal, expected", [
    ("answer", "", "answered"), ("needs_input", "", "invalid"), ("needs_input", "暂无。", "invalid"),
])
def test_a_complete_answer_may_end_without_a_suggested_action_but_a_request_must_name_one(
        desk, db, receiver, action, proposal, expected):
    study = new_study(desk, "哪类回访最多？")
    submit(desk, study, order(materials=[{"name": "回访.tsv", "text": "类型\n一\n二\n二\n"}]))

    def classify(c):
        if c["phase"] == "plan":
            return {"plan": ["统计回访类型"], "assignment": {
                "member": "小数", "question": "回访分布如何？", "query": {"tool": "count", "column": "类型", "source": "M1"},
            }}
        if c["phase"] == "report":
            return {"finding": "第二类最多。", "limit": "只限本表。", "cites": ["E1"]}
        return {"cites": ["E1"], "move": {"action": action, "summary": "第二类最多，有2条。", "next": proposal}}

    team(receiver, classify)
    run_team(db, 3)
    result = state(desk, study)
    assert result["state"] == expected and len(receiver.attempts) == 3
    assert not run_inquiry_once(db)


def test_expired_worker_claim_is_unknown_and_not_dispatched_again(desk, db, receiver):
    study = new_study(desk)
    cmd = order()
    submit(desk, study, cmd)
    operation = state(desk, study)["turns"][0]["operationId"]
    with db.begin() as connection:
        connection.exec_driver_sql("""
            UPDATE inquiry_turn SET status='running', started_at=clock_timestamp()-interval '5 minutes'
            WHERE operation_id=%s
        """, (operation,))
    run_team(db, 1)
    result = state(desk, study)
    assert result["state"] == "unknown" and result["turns"][0]["requests"] is None
    submit(desk, study, {"action": "resume", "id": cmd["id"], "operationId": operation}, 409)
    assert not run_inquiry_once(db) and not receiver.attempts


def test_revocation_during_model_call_records_usage_without_releasing_a_query(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, order())
    rev = state(desk, study)["sources"][0]["rev"]

    def revoke(c):
        with db.begin() as connection:
            connection.exec_driver_sql("UPDATE artifact_grant SET can_analyze=false WHERE rev=%s", (rev,))
        return launch()

    team(receiver, revoke)
    run_team(db, 1)
    result = state(desk, study)
    turn, = result["turns"]
    assert result["state"] == "withheld" and turn["requests"] == 1
    assert turn["answer"] is None and turn["observation"] is None
    assert len(receiver.attempts) == 1 and not run_inquiry_once(db)
