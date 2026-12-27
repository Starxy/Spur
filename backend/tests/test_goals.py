"""Goal-directed team behavior observed through the workbench and the model endpoint."""

from .test_agent_loops import call
from .test_executor import receiver
from .test_harness import play as play_once
from .test_inquiries import new_study, order, run_team, state, submit, team
from .test_research import desk


def play(db, receiver, *moves):
    envelope = receiver.body
    try:
        return play_once(db, receiver, *moves)
    finally:
        receiver.body = envelope


def begin(desk, **kwargs):
    study = new_study(desk)
    body = order(consent="team_goals_v3", focus="各批用时怎样变化？值班簿记载了什么？", maxTurns=16)
    submit(desk, study, body | kwargs)
    return study


def opening():
    return {"plan": ["核对计时表"],
            **call("inspect", sources=["M1"])}


def test_requirements_persist_separately_from_the_agents_plan(desk, db, receiver):
    study = begin(desk)
    before = state(desk, study)
    assert before["objective"]["status"] == "active"
    assert before["objective"]["question"] == before["question"]
    prompts = play(db, receiver, opening(), call("read", source="M2", start=1, count=3))
    run = state(desk, study)
    assert run["state"] == "running"
    assert run["turns"][0]["answer"]["plan"] == ["核对计时表"]
    assert [(i["id"], i["text"], i["status"]) for i in run["objective"]["items"]] == [
        ("G1", "各批用时怎样变化？", "open"), ("G2", "值班簿记载了什么？", "open"),
    ]
    assert prompts[1]["objective"]["items"] == run["objective"]["items"]
    assert len(receiver.attempts) == 2


def answer(text, *cites):
    return {"move": {"action": "answer", "findings": [{"result": text, "cites": list(cites)}], "next": ""}}


def assess(*checks):
    return {"move": {"action": "assess", "checks": [
        {"id": f"G{i}", "outcome": "A1" if status == "met" else status, "reason": reason, "cites": refs}
        for i, (status, reason, refs) in enumerate(checks, 1)
    ]}}


def test_early_answer_is_checked_in_a_fresh_context_and_only_evidence_survives_reopening(desk, db, receiver):
    study = begin(desk)
    play(db, receiver, opening(), answer("只知道有两个批次。", "E1"))
    pending = state(desk, study)
    assert pending["state"] == "running"
    assert pending["turns"][-1]["phase"] == "review"
    assert pending["objective"]["status"] == "reviewing"
    review, retry, done, final = play(db, receiver,
        assess(("open", "没有逐批比较", ["E1"]), ("open", "缺少记录", [])),
        call("read", source="M1", start=1, count=3),
        answer("R2 变慢。", "E2"),
        assess(("met", "已比较", ["E2"]), ("open", "值班记录未调查", [])),
    )
    assert "history" not in review and "tools" not in review and "plan" not in review
    assert review["proposal"]["action"] == "answer" and review["evidence"]["E1"]["facts"]["scope"]
    assert retry["objective"]["items"][0]["reason"] == "没有逐批比较"
    assert retry["remaining"] == 13
    assert len(retry["history"]) == 1 and "只知道" not in str(retry["history"])
    assert "read" in done["tools"]
    assert final["phase"] == "review"
    assert state(desk, study)["objective"]["items"][0]["status"] == "met"


def test_a_complete_answer_can_finish_early_and_an_open_one_cannot_exceed_shared_budget(desk, db, receiver):
    for complete in (True, False):
        study = begin(desk, maxTurns=6, focus="值班簿记载了什么？")
        first = call("read", source="M2", start=2, count=1)
        done = answer("R2 遇到检修。", "E1")
        if complete:
            play(db, receiver, first, done, assess(("met", "按原行核对", ["E1"])))
            current = state(desk, study)
            assert current["state"] == "completed" and len(current["turns"]) == 3
            assert current["objective"]["proposalStep"] == 2
            continue
        checks = assess(("open", "未说明其他批次的情况", []))
        prompts = play(db, receiver, first, done, checks, call("read", source="M2", start=3, count=1),
                       answer("只有 R2 记载了检修。", "E1", "E2"), checks)
        current = state(desk, study)
        assert current["state"] == current["objective"]["status"] == "budget_limited"
        assert "call" not in prompts[4]["actions"] and not prompts[4]["remainingCalls"]
        assert sum(t["requests"] for t in current["turns"]) == current["maxTurns"] == 6


def assignment():
    return {"move": {"action": "delegate", "member": "小数",
            "task": "核查值班簿记载的情况。", "why": "核对登记情况。"}}


def report(text, *refs):
    return {"move": {"action": "report", "finding": text, "limit": "限于本次记录。", "cites": list(refs)}}


def test_member_review_reopens_only_the_assignment_and_success_returns_to_owner(desk, db, receiver):
    study = begin(desk, focus="值班簿记录了什么？", scopes={"data": ["read"]}, maxCalls=2)
    prompts = play(db, receiver, assignment(),
        call("read", source="M2", start=1, count=1), report("只找到封面。", "E1"),
        assess(("open", "需确认登记正文", ["E1"])),
        call("read", source="M2", start=2, count=2), report("R2 遇到检修。", "E2"),
        assess(("met", "有具体记录", ["E2"])),
        answer("R2 遇到检修。", "E2"), assess(("met", "原文有记录", ["E2"])))
    run = state(desk, study)
    assert [p["actor"] for p in prompts] == ["lead"] + ["data"] * 6 + ["lead"] * 2
    assert prompts[3]["question"] == assignment()["move"]["task"]
    assert prompts[3]["permissions"] == {"data": ["read"]}
    assert prompts[4]["remainingCalls"] == 1 and "需确认登记正文" in str(prompts[4]["objective"])
    assert "call" not in prompts[5]["actions"]
    assert "只找到封面" not in str(prompts[7]) and "遇到检修" in str(prompts[7])
    assert [s["answer"]["decision"]["result"] for s in run["turns"] if s.get("phase") == "review"] == [
        "continue", "handback", "completed",
    ]
    assert run["state"] == "completed" and run["objective"]["proposalStep"] == 8


def test_spent_member_allowance_returns_unresolved_scope_and_evidence_without_stopping_owner(desk, db, receiver):
    study = begin(desk, focus="值班簿记录了什么？", scopes={"data": ["read"]}, maxCalls=1, maxTurns=8)
    prompts = play(db, receiver, assignment(),
        call("read", source="M2", start=1, count=1), report("只找到封面。", "E1"),
        assess(("open", "缺少正文", [])),
        call("read", source="M2", start=2, count=2), answer("R2 遇到检修。", "E2"),
        assess(("met", "有具体记录", ["E2"])))
    assert prompts[4]["actor"] == "lead" and "E1" in prompts[4]["evidenceIndex"]
    assert "只找到封面" not in str(prompts[4]) and "缺少正文" in str(prompts[4]["handbacks"])
    run = state(desk, study)
    decision = run["turns"][3]["answer"]["decision"]
    assert decision["result"] == "handback" and not decision["accepted"]
    assert run["state"] == "completed"


def test_partial_cannot_bypass_required_outputs_even_when_the_reviewer_approves(desk, db, receiver):
    study = begin(desk, focus="逐批比较用时。", deliverables=["checked_rule"])
    first = call("read", source="M1", start=1, count=3)
    partial = answer("R2 变慢。", "E1")
    partial["move"].update(action="partial", next="后续可以检验规律。")
    play(db, receiver, first, partial, assess(("met", "已比较", ["E1"])))
    run = state(desk, study)
    assert run["state"] == "running"
    assert run["turns"][2]["answer"]["decision"]["result"] == "continue"
    assert run["objective"]["missing"] == ["checked_rule"]
    assert "未交付" in run["objective"]["lastCheck"]
    prompts = play(db, receiver, {"move": assignment()["move"]})
    assert prompts[0]["objective"]["missing"] == ["checked_rule"] and prompts[0]["producers"]["checked_rule"]


def test_a_request_for_input_is_reviewable_and_only_a_real_external_gap_can_end_the_run(desk, db, receiver):
    study = begin(desk, focus="值班簿中检修持续了多久？")
    ask = {"move": {"action": "needs_input", "cites": [], "summary": "需要检修时长。", "next": "请补充开始和结束时间。"}}
    prompts = play(db, receiver, ask,
        assess(("open", "还可以查阅原件", [])),
        call("read", source="M2", start=1, count=3),
        {"move": ask["move"] | {"cites": ["E1"]}},
        assess(("needs_input", "值班簿只有检修一事，没有起止时间", ["E1"])))
    run = state(desk, study)
    assert prompts[2]["objective"]["items"][0]["reason"] == "还可以查阅原件"
    assert run["state"] == "needs_input"
    assert run["objective"]["items"][0]["status"] == "needs_input"
    assert len(run["turns"]) == 5 and len(receiver.attempts) == 5


def test_rephrasing_the_same_unmet_result_cannot_consume_all_turns_or_pass_as_complete(desk, db, receiver):
    study = begin(desk, maxTurns=30, maxIdle=2)
    prompts = play(db, receiver, opening(), answer("有两批书。", "E1"),
        assess(("open", "还缺逐批明细", []), ("open", "请查值班簿", [])),
        answer("计时表含两批书。", "E1"),
        assess(("open", "没有明细", []), ("open", "没有登记", [])))
    run = state(desk, study)
    assert run["state"] == "stalled"
    assert run["objective"]["status"] == "stalled"
    assert "没有新增" in run["objective"]["lastCheck"]
    assert len(run["turns"]) == 5
    assert prompts[3]["objective"]["items"][0]["status"] == "open"


def test_distinct_queries_with_no_new_results_stop_but_preserve_available_evidence(desk, db, receiver):
    study = begin(desk, maxTurns=30)
    prompts = play(db, receiver, opening(),
        *(call("search", sources=["M2"], term=term) for term in ["盘点", "清点", "登记表"]),
        answer("计时表含两批书。", "E1"),
        assess(("open", "仍缺少用时", []), ("open", "登记记录未查明", [])))
    run = state(desk, study)
    assert run["state"] == "stalled" and run["turns"][0]["observation"]["id"] == "E1"
    assert prompts[4]["progress"]["idleActions"] == 3
    assert "call" not in prompts[4]["actions"]
    assert not prompts[4]["tools"] and "delegate" not in prompts[4]["actions"]
    assert "连续" in run["objective"]["lastCheck"]


def test_functions_allow_only_review_at_stop_and_cannot_use_review_as_an_extra_tool(desk, db, receiver):
    from .test_harness import native

    study = begin(desk, focus="批次数量？", calling="functions")
    template = receiver.body
    replies = iter([
        native("inspect", {"why": "核对批次。", "plan": ["统计批次"], "sources": ["M1"]}, "a"),
        native("answer", {"findings": [{"result": "有两个批次。", "cites": ["E1"]}], "next": ""}, "b"),
        native("read", {"source": "M2", "start": 1, "count": 2, "why": "越过检查。"}, "c"),
        native("assess", {"checks": [{"id": "G1", "outcome": "A1", "cites": ["E1"],
                                      "reason": "批次数相符"}]}, "d"),
    ])
    receiver.body = lambda _: template | {"message": {"role": "assistant", "content": "", "tool_calls": [next(replies)]}}
    run_team(db, 4)
    r = state(desk, study)
    assert r["state"] == "completed"
    assert r["turns"][2]["status"] == "revise"
    assert r["turns"][2]["reason"] == "invalid assessment"
    assert r["turns"][3]["answer"]["decision"]["proposalStep"] == 2
    assert len([s for s in r["turns"] if s["observation"]]) == 1
    for i, (_, body) in enumerate(receiver.attempts):
        tools = [t["function"]["name"] for t in body["tools"]]
        if i < 2:
            assert "assess" not in tools
        else:
            assert tools == ["assess"] and len(body["messages"]) == 2
    assert receiver.attempts[1][1]["messages"][2]["tool_calls"][0]["function"]["arguments"]["plan"] == ["统计批次"]


def test_review_recovers_without_replaying_the_proposed_work_and_respects_missing_receipts(desk, db, receiver):
    study = begin(desk)
    play(db, receiver, opening(), answer("有两个批次。", "E1"))
    models, receiver.models = receiver.models, []
    run_team(db, 1)
    paused = state(desk, study)
    assert paused["state"] == "unavailable" and paused["turns"][-1]["phase"] == "review"
    operation = paused["turns"][-1]["operationId"]
    assert len(receiver.attempts) == 2
    receiver.models, receiver.status = models, None
    resume = {"action": "resume", "id": paused["id"], "operationId": operation}
    submit(desk, study, resume)
    run_team(db, 1)
    after = state(desk, study)
    assert after["state"] == "unknown" and after["turns"][-1]["operationId"] == operation
    assert after["turns"][:2] == paused["turns"][:2] and len(receiver.attempts) == 3
    submit(desk, study, resume, 409)


def test_original_clauses_survive_an_incomplete_plan_and_the_review_must_cover_them(desk, db, receiver):
    focus = "按比例 0.5 比较用时。\nAre the rows comparable? 值班簿有什么记录？\nGive the limits."
    study = begin(desk, focus=focus)
    req = state(desk, study)["objective"]["items"]
    assert "".join(i["text"] for i in req) == focus
    assert 3 <= len(req) <= 8 and "0.5" in req[0]["text"]
    imp = {"plan": ["确认行数"], **call("inspect", sources=["M1"])}
    prompts = play(db, receiver, imp, answer("有两个批次。", "E1"), assess(("met", "已确认", ["E1"])))
    run = state(desk, study)
    assert all(i["text"] in str(prompts[2]["requirements"]) or i["text"].strip() in str(prompts[2]["requirements"]) for i in req)
    assert run["turns"][-2]["reason"] == "invalid assessment" and run["state"] == "running"
    assert run["turns"][-1]["phase"] == "review"


def test_review_preserves_short_passages_after_multiple_long_citations(desk, db, receiver):
    files = [{"name": f"日志{i}.txt", "text": "\n".join("现场记录" * 30 for _ in range(40))} for i in range(4)]
    files.append({"name": "批注.txt", "text": "备注\n尚未验收\n次日复查"})
    study = begin(desk, focus="现场验收如何？", materials=files)
    prompts = play(db, receiver, *(call("read", source=f"M{i}", start=1, count=40) for i in range(1, 6)),
                   answer("尚未验收。", "E1", "E2", "E3", "E4", "E5"),
                   assess(("met", "批注明确", ["E5"])))
    evidence = prompts[-1]["evidence"]
    assert all(f"E{i}" in evidence for i in range(1, 6))
    assert "尚未验收" in str(evidence["E5"])
    assert evidence["E1"]["omitted"] > 0 and not evidence["E5"]["omitted"]


def test_free_form_review_comments_cannot_invent_new_requirements(desk, db, receiver):
    study = begin(desk, focus="值班簿记载了什么？")
    check = assess(("met", "有具体记录。", ["E1"]))
    extra = {"move": {**check["move"], "omission": "追加一张分析图"}}
    play(db, receiver, call("read", source="M2", start=1, count=3), answer("R2 遇到检修。", "E1"),
         extra, check)
    r = state(desk, study)
    assert r["turns"][2]["status"] == "revise" and r["turns"][3]["phase"] == "review"
    assert r["state"] == "completed" and len(r["objective"]["items"]) == 1


def test_validated_classifications_can_support_group_counts_without_using_row_numbers(desk, db, receiver, monkeypatch):
    from spur.research.inquiries import records

    def run_rule(code, rows):
        return [row["库位"] == "外借" for row in rows], []

    monkeypatch.setattr(records, "_run_rule", run_rule)
    study = begin(desk, focus="两库各有多少书借出？", materials=[
        {"name": "甲.csv", "text": "条码,库位\nB9,外借\nB4,架上\nB3,外借\nB1,外借"},
        {"name": "乙.csv", "text": "条码,库位\nD9,架上\nD7,外借"},
    ])
    prompts = play(db, receiver, assignment(), call("test_rule", sources=["M1", "M2"], key="条码",
        code="def transform(row): return row['库位'] == '外借'"), report("甲库借出 3 本，乙库借出 1 本。", "E1"))
    obs = state(desk, study)["turns"][1]["observation"]
    distribution = obs["facts"]["distribution"]
    assert prompts[2]["evidenceIndex"]["E1"]["distribution"] == distribution
    assert [(d["source"], d["column"], d["rows"]) for d in distribution] == [
        ("M1", "规则输出", 4), ("M2", "规则输出", 2)]
    assert distribution[0]["groups"] == [{"value": "是", "count": 3}, {"value": "否", "count": 1}]
    assert state(desk, study)["turns"][2]["status"] == "done"


def test_review_cannot_approve_by_borrowing_other_evidence_or_an_index_entry(desk, db, receiver):
    study = begin(desk, focus="值班簿记载了什么？")
    prompts = play(db, receiver, call("read", source="M2", start=2, count=1),
        call("read", source="M2", start=1, count=1), answer("只有标题。", "E2"),
        assess(("met", "还有其他行", ["E1", "E2"])))
    r = state(desk, study)
    assert set(prompts[-1]["evidence"]) == {"E1", "E2"}
    assert r["state"] == "running" and r["objective"]["items"][0]["status"] == "open"
    assert r["turns"][-1]["phase"] == "review" and "引用" in r["turns"][-2]["fieldErrors"][0]


def test_review_can_cross_check_actual_values_within_the_submitted_finding_only(desk, db, receiver):
    study = begin(desk, focus="各批有何变化？", materials=[
        {"name": "春.csv", "text": "批次,用时\nR1,21\nR2,22"},
        {"name": "夏.csv", "text": "批次,用时\nR2,27\nR1,21"},
        {"name": "其他.csv", "text": "批次,用时\nR2,89\nR1,11"},
    ])
    prompts = play(db, receiver, *(call("read", source=f"M{i}", start=1, count=3) for i in (1, 2, 3)),
        answer("R1 用时相同，R2 从 22 到 27。", "E1", "E2"), assess(("met", "已核对", ["E1", "E2"])))
    assert prompts[-1]["sourceChecks"] == [{"finding": 1, "rows": [
        {"key": "R2", "column": "用时", "values": {"M1": "22", "M2": "27"}},
        {"key": "R1", "column": "用时", "values": {"M1": "21", "M2": "21"}}]}]
    assert state(desk, study)["state"] == "completed"


def test_native_correction_identifies_missing_function_and_preserves_the_budget(desk, db, receiver):
    from .test_harness import native

    study = begin(desk, focus="登记了什么？", calling="functions", maxTurns=6)
    template = receiver.body
    reply = native("read", {"source": "M2", "start": 1, "count": 3, "why": "核对记录"}, "a")
    done = native("answer", {"findings": [{"result": "R2 遇到检修。", "cites": ["E1"]}], "next": ""}, "b")
    review = native("assess", {"checks": [{"id": "G1", "outcome": "A1", "cites": ["E1"],
                                           "reason": "有登记"}]}, "c")
    raw = {"content": "未确认的内容，不可转给后续模型。"}
    wrong = native("unknown", {}, "not-available")
    replies = iter([{"tool_calls": [reply]}, raw, {"tool_calls": [wrong]}, {"tool_calls": [done]},
                    {"tool_calls": [review]}])
    receiver.body = lambda _: template | {"message": {"role": "assistant", "content": "", **next(replies)}}
    run_team(db, 3)
    run = state(desk, study)
    assert run["turns"][1]["fieldErrors"] == ["没有收到函数调用，文字答复也要使用本轮的函数提交。"]
    assert run["state"] == "running" and run["turns"][2]["status"] == "revise"
    assert run["turns"][2]["fieldErrors"] == ["请选择本轮列出的函数名。"]
    assert "未确认的内容" not in str(run) + str(receiver.attempts)
    second = receiver.attempts[2][1]["messages"]
    assert len(second) == 2 and "没有收到函数调用" in second[1]["content"] and "遇到检修" in second[1]["content"]
    run_team(db, 2)
    run = state(desk, study)
    assert len(receiver.attempts) == 5 and run["state"] == "completed"
    assert len([t for t in run["turns"] if t["observation"]]) == 1


def test_only_a_truncated_row_cannot_support_a_verified_answer(desk, db, receiver):
    study = begin(desk, focus="全文的判断是什么？", materials=[{"name": "长段.txt", "text": "观察" * 1200}])
    play(db, receiver, call("read", source="M1", start=1, count=1),
         answer("文中有观察内容。", "E1"), assess(("met", "已查全文", ["E1"])))
    r = state(desk, study)
    assert r["state"] == "running" and "截断" in r["objective"]["lastCheck"]


def test_repeating_a_delegation_after_review_is_not_a_new_assignment(desk, db, receiver):
    study = begin(desk, focus="值班簿记录了什么？", scopes={"data": ["read"]})
    play(db, receiver, assignment(), call("read", source="M2", start=1, count=3),
         report("R2 遇到检修。", "E1"), assess(("met", "原文明确", ["E1"])), assignment())
    run = state(desk, study)
    assert run["turns"][4]["reason"] == "repeated assignment"
    assert run["turns"][5]["actor"] == "lead"


def test_changing_the_plan_never_drops_researchers_requirements(desk, db, receiver):
    study = begin(desk, deliverables=["plot"])
    prompts = play(db, receiver, {**opening(), "deliverables": ["table"]},
                   {**call("read", source="M2", start=1, count=3),
                    "plan": ["复核耗时记录"], "deliverables": ["checked_rule"]},
                   call("read", source="M1", start=2, count=2))
    r = state(desk, study)
    assert r["delivery"]["planned"] == ["checked_rule"]
    assert r["delivery"] == prompts[2]["delivery"] and prompts[2]["plan"] == ["复核耗时记录"]
    assert r["objective"]["missing"] == ["plot"]


def test_frozen_idle_limit_counts_equivalent_measurements_and_does_not_charge_for_plan_edits(desk, db, receiver):
    study = begin(desk, maxIdle=2, maxTurns=24, focus="批次总数？")
    assert state(desk, study)["objective"]["maxIdle"] == 2

    def sql(text):
        return call("sql", sources=["M1"], sql=text)

    prompts = play(db, receiver,
        sql("SELECT count(*) AS n FROM M1"),
        {**sql("SELECT count(*) AS total FROM M1"), "plan": ["改用其他记法"]},
        sql("SELECT count(*) FROM M1 WHERE 1"),
        answer("有 2 个批次。", "E1"), assess(("met", "全表计数", ["E1"])))
    assert "call" in prompts[2]["actions"] and "call" not in prompts[3]["actions"]
    assert prompts[3]["progress"]["idleActions"] == 2 and prompts[3]["progress"]["lastGain"] == 1
    assert state(desk, study)["state"] == "completed"


def test_a_member_with_no_progress_hands_back_and_the_owner_can_still_investigate(desk, db, receiver):
    study = begin(desk, maxIdle=2, maxTurns=18, scopes={"data": ["search"]}, focus="是否有异常？")
    prompts = play(db, receiver, assignment(),
        call("search", sources=["M2"], term="断电"), call("search", sources=["M2"], term="暴雨"),
        report("两次没有命中。", "E1", "E2"), assess(("open", "还缺现场情况", [])),
        call("read", source="M2", start=1, count=3),
        answer("R2 遇到检修。", "E3"), assess(("met", "记录支持", ["E3"])))
    assert "call" not in prompts[3]["actions"]
    assert prompts[5]["actor"] == "lead" and prompts[5]["progress"]["idleActions"] == 1
    assert prompts[6]["progress"]["idleActions"] == 0
    assert state(desk, study)["state"] == "completed"


def test_covered_sources_that_leave_the_prompt_can_be_recalled_without_a_repeat_read(desk, db, receiver):
    files = [{"name": f"登记{i}.txt", "text": "\n".join(
        f"班次{j} " + "设备正常" * 21 for j in range(40))} for i in range(4)]
    study = begin(desk, focus="有哪些现场记录？", materials=files, scopes={"lead": ["read", "recall"]})
    prompts = play(db, receiver, *(call("read", source=f"M{i}", start=1, count=40) for i in range(1, 5)),
                   call("recall", evidence="E1"), answer("有设备正常的记录。", "E5"))
    assert all(m["coverage"]["complete"] for m in prompts[4]["materials"])
    assert "M1" not in prompts[4]["progress"]["visibleSources"]
    assert "read" not in prompts[4]["tools"] and "recall" in prompts[4]["tools"]
    assert prompts[4]["progress"]["recallable"]["E1"] == ["M1"]
    assert "E1" not in prompts[5]["progress"]["recallable"]
    assert prompts[5]["progress"]["idleActions"] == 1


def test_review_and_owner_see_the_columns_of_the_file_actually_delivered(desk, db, receiver):
    import csv

    study = begin(desk, focus="请在登记簿中标注异常。", deliverables=["table"])
    mark = {"source": "M2", "line": 2, "excerpt": "遇到检修", "label": "异常", "note": "现场记载"}
    prompts = play(db, receiver, call("read", source="M2", start=1, count=3),
                   call("annotate", items=[mark]), answer("登记现场检修。", "E1", "E2"),
                   assess(("met", "有出处和判断。", ["E2"])))
    run = state(desk, study)
    artifact = run["delivery"]["artifacts"][0]
    table = run["turns"][1]["observation"]["outputs"][artifact["file"]]
    assert artifact["columns"] == next(csv.reader(table.splitlines()))
    assert prompts[2]["delivery"]["artifacts"] == prompts[3]["delivery"]["artifacts"] == [artifact]


def test_offline_review_counts_review_calls_and_rejects_false_completion(desk, db, receiver, tmp_path):
    import json
    from subprocess import run
    from sys import executable
    from .database import ROOT

    study = begin(desk, focus="有检修吗？", maxTurns=12)
    play(db, receiver, call("read", source="M2", start=1, count=1), answer("有封面。", "E1"),
         assess(("open", "查登记内容", ["E1"])), call("read", source="M2", start=2, count=1),
         answer("R2 遇到检修。", "E2"), assess(("met", "有明确登记。", ["E2"])))
    current = state(desk, study)
    file = tmp_path / "record.json"

    def audit(status):
        file.write_text(json.dumps(current), encoding="utf8")
        process = run([executable, str(ROOT / "scripts/review_inquiries.py"), str(file)],
                      encoding="utf8", capture_output=True)
        assert process.returncode == status, process.stderr
        return json.loads(process.stdout)[0]

    result = audit(0)
    assert result["outcome"] == "answer" and result["proposal"] == 5
    assert result["requests"] == result["verifiedSteps"] == 6 and result["remaining"] == 6
    assert result["reviews"] == {"lead": 2} and result["reopened"] == {"lead": 1}
    assert result["criteria"] == {"met": 1} and result["observationsWithoutGain"] == 0
    current["objective"]["items"][0]["status"] = "open"
    assert "objective mismatch" in [p["reason"] for p in audit(1)["problems"]]


def test_review_correction_identifies_missing_ids_without_echoing_rejected_text(desk, db, receiver):
    study = begin(desk)
    prompts = play(db, receiver, opening(), answer("有两个批次。", "E1"),
        assess(("met", "未通过的说法", ["E1"])),
        assess(("met", "时间概况", ["E1"]), ("met", "新猜想", ["E99"])),
        assess(("open", "尚未比较", []), ("open", "缺记录", [])))
    assert "G2" in prompts[3]["feedback"] and "缺少" in prompts[3]["feedback"]
    assert "G2" in prompts[4]["feedback"] and "依据" in prompts[4]["feedback"]
    assert "未通过的说法" not in str(prompts[3:]) + str(state(desk, study))
    assert "新猜想" not in str(prompts[4]) + str(state(desk, study))


def test_neither_uncertainty_nor_missing_information_in_prose_short_circuits_the_review(desk, db, receiver):
    study = begin(desk, focus="登记内容能说明延误吗？")
    prompts = play(db, receiver, call("read", source="M2", start=1, count=1),
        answer("缺少现场情况，无法给出结论。", "E1"),
        assess(("open", "继续核实登记簿内容。", ["E1"])),
        call("read", source="M2", start=2, count=2),
        answer("已查完整登记，记录没有说明时长，缺少时长无法给出延误量。", "E1", "E2"),
        assess(("met", "已查原文，依据不足的范围明确。", ["E1", "E2"])))
    assert "继续核实登记簿" in str(prompts[3]["objective"])
    assert state(desk, study)["state"] == "completed"


def test_list_claims_check_both_inclusion_and_omission_from_observed_rows(desk, db, receiver):
    study = begin(desk, focus="哪些书的借出状态发生了改变？", materials=[
        {"name": "第一天.csv", "text": "条码,状态\nB2,馆内\nB5,外借\nB8,馆内\nB9,外借"},
        {"name": "第二天.csv", "text": "条码,状态\nB9,馆内\nB8,馆内\nB2,外借\nB5,外借"},
    ])
    verdict = assess(("met", "列出的记录都变了。", ["E1", "E2"]))
    verdict["move"]["lists"] = [{"id": "L1", "goal": "G1", "claim": "all_different"}]
    prompts = play(db, receiver, call("read", source="M1", start=1, count=5), call("read", source="M2", start=1, count=5),
        answer("状态变了的是 B2、B8。", "E1", "E2"), verdict,
        answer("状态变了的是 B2 和 B9。", "E1", "E2"), verdict)
    first = prompts[3]["lists"][0]
    assert first["named"] == ["B2", "B8"] and first["column"] == "状态"
    assert first["same"] == ["B8"] and first["different"] == ["B2"]
    gap = prompts[4]["objective"]["items"][0]
    assert gap["status"] == "open" and "B8" in gap["reason"] and "B9" in gap["reason"]
    assert state(desk, study)["state"] == "completed"


def test_examples_do_not_have_to_list_every_match_and_unread_rows_stay_private(desk, db, receiver):
    files = [{"name": "进库.csv", "text": "编号,门店\nK5,西\nK7,北\nK8,南\nK9,西"},
             {"name": "出库.csv", "text": "编号,门店\nK5,北\nK7,西\nK8,北\nK9,东"}]
    for count in [3, 5]:
        study = begin(desk, focus="举例说明门店变化。", materials=files)
        verdict = assess(("met", "例子正确。", ["E1", "E2"]))
        if count == 5:
            verdict["move"]["lists"] = [{"id": "L1", "goal": "G1", "claim": "some_different"}]
        prompts = play(db, receiver, *(call("read", source=s, start=1, count=count) for s in ("M1", "M2")),
                       answer("举例 K5, K7。", "E1", "E2"), verdict)
        if count == 3:
            assert "lists" not in prompts[-1] and "K9" not in str(prompts[-1])
        assert state(desk, study)["state"] == "completed"


def test_review_must_point_to_the_answer_itself_not_its_plan_or_unmentioned_details(desk, db, receiver):
    study = begin(desk, focus="登记的异常是什么？")
    first = answer("已读值班簿。", "E1")
    first["move"]["next"] = "请调查检修。"
    fabricated = assess(("met", "指出了异常", ["E1"]))
    fabricated["move"]["checks"][0]["outcome"] = "A2"
    play(db, receiver, call("read", source="M2", start=1, count=3), first, fabricated)
    run = state(desk, study)
    assert run["state"] == "running" and run["turns"][2]["status"] == "revise"
    assert run["turns"][-1]["phase"] == "review" and "quote" not in run["objective"]["items"][0]


def test_review_keeps_verbatim_spacing_and_cannot_move_a_citation_between_results(desk, db, receiver):
    study = begin(desk, focus="登记的异常是什么？")
    candidate = answer("值班簿记载R2遇到检修。", "E1")
    candidate["move"]["findings"].append({"result": "有两批书。", "cites": ["E2"]})
    prompts = play(db, receiver, call("read", source="M2", start=1, count=3), opening(), candidate,
         assess(("met", "这条引用属于另一项", ["E2"])), assess(("met", "已引用原行", ["E1"])))
    assert prompts[4]["phase"] == "review" and "其他原句" in prompts[4]["feedback"]
    run = state(desk, study)
    assert run["state"] == "completed"
    assert run["objective"]["items"][0]["quote"] == "值班簿记载R2遇到检修。"


def test_a_single_list_can_include_an_explanation_of_one_entry_but_not_merge_separate_groups(desk, db, receiver):
    study = begin(desk, focus="哪些仓位变动？", materials=[
        {"name": "昨日.csv", "text": "位置,货物\nP3,罐头\nP5,米\nP8,牛奶"},
        {"name": "今日.csv", "text": "位置,货物\nP8,茶\nP3,米\nP5,米"},
    ])
    check = assess(("met", "都列出了。", ["E1", "E2"]))
    check["move"]["lists"] = [{"id": "L1", "goal": "G1", "claim": "all_different"}]
    prompts = play(db, receiver, *(call("read", source=s, start=1, count=4) for s in ("M1", "M2")),
        answer("货物变化的是 P3、P5。其中 P3 现在放米。", "E1", "E2"), check)
    assert prompts[-1]["lists"][0]["named"] == ["P3", "P5"]
    assert "P8" in state(desk, study)["objective"]["lastCheck"]
    second = play(db, receiver, answer("P3、P8 货物改变。P5、P8 均有记录。", "E1", "E2"),
                  assess(("met", "已列出变化", ["E1", "E2"])))
    assert "lists" not in second[-1]
    assert state(desk, study)["state"] == "completed"


def test_review_selects_an_existing_passage_without_copying_lengthy_prose_or_future_plans(desk, db, receiver):
    study = begin(desk, focus="异常记录和局限在哪里？")
    explanation = "运行情况需以实际登记为准，" * 10 + "没有记录检修时长。"
    candidate = answer("值班簿记录了检修。" + explanation, "E1")
    candidate["move"]["next"] = "可咨询其他值班人员。"
    check = {"move": {"action": "assess", "checks": [
        {"id": "G1", "outcome": "A2", "reason": "已核对限制。", "cites": ["E1"]},
    ]}}
    prompts = play(db, receiver, call("read", source="M2", start=1, count=3), candidate, check)
    parts = prompts[-1]["proposal"]["passages"]
    assert [part["text"] for part in parts] == ["值班簿记录了检修。", explanation]
    assert parts[-1]["id"] == "A2" and parts[-1]["cites"] == ["E1"]
    run = state(desk, study)
    assert run["state"] == "completed" and run["objective"]["items"][0]["quote"] == explanation


def test_each_assignment_keeps_its_own_requirements_even_when_the_lead_has_only_one(desk, db, receiver):
    study = begin(desk, focus="该不该调整排班？", maxCalls=2)
    task = assignment()
    task["move"]["task"] = "有哪些异常？请说明记录的局限。"
    check = assess(("met", "已查到异常。", ["E1"]), ("open", "没有交代局限。", []))
    prompts = play(db, receiver, task, call("read", source="M2", start=2, count=1),
                   report("R2 遇到检修。", "E1"), check, call("read", source="M2", start=3, count=1))
    assert [item["text"] for item in prompts[3]["requirements"]] == ["有哪些异常？", "请说明记录的局限。"]
    assert [item["status"] for item in prompts[4]["objective"]["items"]] == ["met", "open"]
    assert [item["text"] for item in state(desk, study)["objective"]["items"]] == ["该不该调整排班？"]


def test_compare_actual_outputs_with_the_same_keys_and_labels_before_accepting_them_together(
    desk, db, receiver, monkeypatch,
):
    from spur.research.inquiries import records, sandbox

    def calculate(code, rows):
        return ["增" if row["本次"] > row["上次"] else "降" for row in rows], []

    def different_table(*args, **kwargs):
        return {"facts": {"stdout": ""}, "rows": [], "omitted": 0, "outputs": {
            "变化.csv": "批号,变化\nN4,降\nN2,增\nN7,降\n",
            "无关键.csv": "序号,变化\nN4,增\nN2,降\nN7,降\n",
        }}

    monkeypatch.setattr(records, "_run_rule", calculate)
    monkeypatch.setattr(sandbox, "analyze", different_table)
    study = begin(desk, focus="请交付复查后的变化表。", materials=[
        {"name": "周转量.csv", "text": "批号,上次,本次\nN2,8,10\nN4,14,6\nN7,5,3"},
    ])
    task = assignment()
    task["move"]["task"] = "核实周转量的变化。"
    prompts = play(db, receiver, task, call("python", sources=["M1"], code="print('x')"),
        call("test_rule", sources=["M1"], key="批号", code="def transform(row): return '增' if row['本次'] > row['上次'] else '降'"),
        report("两份记录一致。", "E1", "E2"), assess(("met", "都有结果", ["E1", "E2"])))
    differences = prompts[3]["delivery"]["differences"]
    assert len(differences) == 1
    diff, = differences
    assert diff["key"] == "批号" and diff["count"] == 2 and diff["refs"] == ["E1", "E2"]
    assert diff["examples"] == [{"id": "N2", "values": ["增", "降"]}, {"id": "N4", "values": ["降", "增"]}]
    assert prompts[4]["differences"] == state(desk, study)["delivery"]["differences"] == differences
    assert state(desk, study)["turns"][4]["answer"]["decision"]["result"] == "continue"
    corrected = assess(("met", "已解释差别并说明适用的类型。", ["E1", "E2"]))
    corrected["move"]["resolution"] = "A1"
    play(db, receiver, report("两表不一致，前表比较数量，后表按文本顺序比较，不能用于判断数量。", "E1", "E2"),
         corrected)
    result = state(desk, study)
    assert result["turns"][-1]["actor"] == "lead"
    assert result["turns"][-2]["answer"]["decision"]["accepted"]


def test_same_review_diagnostic_cannot_generate_an_identical_repair_request(desk, db, receiver):
    study = begin(desk, maxTurns=30)
    wrong = assess(("met", "缺了另一项。", ["E1"]))
    play(db, receiver, opening(), answer("有两批书。", "E1"), wrong, wrong)
    run = state(desk, study)
    assert run["state"] == "invalid" and len(run["turns"]) == 4
    assert [t["status"] for t in run["turns"][-2:]] == ["revise", "invalid"]
    assert len(receiver.attempts) == 4 and "proposalStep" not in run["objective"]


def test_duplicate_member_format_error_returns_control_without_spending_the_owners_budget(desk, db, receiver):
    study = begin(desk, focus="登记了什么？")
    wrong = {"move": {"action": "report", "finding": "臆测"}}
    play(db, receiver, assignment(), call("read", source="M2", start=2, count=1), wrong, wrong)
    run = state(desk, study)
    assert run["state"] == "running" and run["turns"][-1]["actor"] == "lead"
    prompts = play(db, receiver, answer("值班簿记载检修。", "E1"), assess(("met", "已核实。", ["E1"])))
    assert "臆测" not in str(prompts) and "E1" in prompts[0]["evidenceIndex"]
    assert state(desk, study)["state"] == "completed"


def test_unverified_measurement_sets_a_gap_and_a_different_error_gets_one_more_repair(desk, db, receiver):
    study = begin(desk, focus="库里有多少件物品？", materials=[
        {"name": "清单.csv", "text": "物品,件数\n茶,13\n米,18"},
    ])
    prompts = play(db, receiver, call("read", source="M1", start=1, count=3),
                   answer("据清单合计 29 件。", "E1"), answer("据清单合计 31 件。", "E1"),
                   call("sql", sources=["M1"], sql="SELECT sum(CAST(件数 AS INT)) FROM M1"),
                   answer("据清单合计 31 件。", "E2"), assess(("met", "已引用合计结果。", ["E2"])))
    assert prompts[2]["gap"]["unverified"] == ["29"]
    assert prompts[3]["gap"]["unverified"] == ["31"] and "合计 29 件" not in str(prompts)
    assert "sql" in prompts[3]["tools"] and "delegate" in prompts[3]["actions"]
    run = state(desk, study)
    assert run["state"] == "completed" and len(run["turns"]) == 6


def test_rule_comparison_preserves_raw_labels_when_exporter_localizes_a_boolean(desk, db, receiver, monkeypatch):
    from spur.research.inquiries import records, sandbox

    monkeypatch.setattr(records, "_run_rule", lambda code, rows: ([row["库存"] > row["起点"] for row in rows], []))
    monkeypatch.setattr(sandbox, "analyze", lambda *a, **kw: {
        "facts": {"stdout": ""}, "rows": [], "omitted": 0, "outputs": {
            "对照.csv": "编号,增加\nP4,False\nP1,True\nP8,False\n",
        }})
    study = begin(desk, focus="哪些库存有增加？", materials=[
        {"name": "仓库.csv", "text": "编号,库存,起点\nP4,3,14\nP1,12,7\nP8,3,4"},
    ])
    play(db, receiver, assignment(), call("python", sources=["M1"], code="print('x')"),
         call("test_rule", sources=["M1"], key="编号", code="def transform(row): return row['库存'] > row['起点']"))
    diff, = state(desk, study)["delivery"]["differences"]
    assert diff["examples"] == [{"id": "P1", "values": ["True", "否"]},
                                {"id": "P4", "values": ["False", "是"]}]


def test_review_separates_completed_checks_with_zero_changes_from_never_executed_checks(desk, db, receiver, monkeypatch):
    from spur.research.inquiries import records

    monkeypatch.setattr(records, "_run_rule", lambda code, rows: ([row["状态"] == "完好" for row in rows], []))
    study = begin(desk, focus="核对盘点规则的稳定性。", materials=[
        {"name": "盘点.csv", "text": "物品,状态\nA,完好\nB,损坏"},
    ])
    prompts = play(db, receiver, assignment(), call("search", sources=["M1"], term="未入库"),
        call("test_rule", sources=["M1"], key="物品", code="def transform(row): return row['状态'] == '完好'"),
        report("本次检验未发现输出变化。", "E2"), assess(("met", "复跑一致。", ["E2"])))
    ledger = prompts[4]["index"]
    assert ledger["E1"]["state"] == ledger["E2"]["state"] == "succeeded"
    assert "checks" not in ledger["E1"]
    assert ledger["E2"]["checks"] == [
        {"operation": op, "tested": 2, "changed": 0} for op in ("renamed", "reordered", "rotated", "repeated")
    ]
    assert len(receiver.attempts) == 5 and state(desk, study)["turns"][-1]["actor"] == "lead"


def test_offline_progress_distinguishes_a_members_first_read_from_a_team_repeat(desk, db, receiver, tmp_path):
    import json
    from subprocess import run
    from sys import executable
    from .database import ROOT

    study = begin(desk, focus="登记了什么？")
    observed = call("read", source="M2", start=2, count=1)
    play(db, receiver, observed, assignment(), observed, report("登记了检修。", "E2"),
         assess(("met", "查到检修。", ["E2"])), answer("登记了检修。", "E1"), assess(("met", "记录相符。", ["E1"])))
    record = tmp_path / "shared.json"
    record.write_text(json.dumps(state(desk, study)), encoding="utf8")
    result = run([executable, str(ROOT / "scripts/review_inquiries.py"), str(record)],
                 encoding="utf8", capture_output=True, check=True)
    data, = json.loads(result.stdout)
    assert data["observationsWithoutGain"] == 1
    assert data["evidenceProgress"] == [
        {"step": 1, "actor": "lead", "tool": "read", "newForTeam": True, "newForActor": True},
        {"step": 3, "actor": "data", "tool": "read", "newForTeam": False, "newForActor": True},
    ]


def test_an_approval_is_the_choice_of_a_real_answer_not_two_contradictory_fields(desk, db, receiver):
    study = begin(desk, focus="检修记录是什么？")
    decision = {"move": {"action": "assess", "checks": [
        {"id": "G1", "outcome": "A2", "reason": "第二句给出登记内容。"},
    ]}}
    play(db, receiver, call("read", source="M2", start=1, count=3),
         answer("已核查登记。值班簿记载检修。", "E1"), decision)
    check = receiver.attempts[-1][1]["format"]["properties"]["move"]["anyOf"][0]["properties"]["checks"]["items"]
    assert set(check["properties"]["outcome"]["enum"]) == {"A1", "A2", "open", "blocked", "needs_input"}
    assert "passage" not in check["properties"] and "status" not in check["properties"]
    run = state(desk, study)
    assert run["state"] == "completed"
    first = run["objective"]["items"][0]
    assert first["quote"] == "值班簿记载检修。" and first["cites"] == ["E1"]


def test_a_saved_table_must_belong_to_the_claimed_workspace_version(desk, db, receiver):
    study = begin(desk, focus="标注登记簿中的异常。")
    mark = {"source": "M2", "line": 2, "excerpt": "遇到检修", "label": "异常", "note": "现场记载"}
    prompts = play(db, receiver, call("read", source="M2", start=1, count=3),
                   call("annotate", items=[mark]),
                   answer("已标注检修，见 workspace/E1/逐条标注.csv。", "E1", "E2"),
                   answer("已标注检修，见 workspace/E2/逐条标注.csv。", "E2"), assess(("met", "文件可定位。", ["E2"])))
    run = state(desk, study)
    assert run["turns"][2]["status"] == "revise" and run["turns"][2]["reason"] == "wrong artifact"
    assert "workspace/E2/逐条标注.csv" in prompts[3]["feedback"]
    assert run["state"] == "completed" and len(run["delivery"]["artifacts"]) == 1


def test_a_broad_citation_does_not_hide_the_two_sources_named_in_a_list(desk, db, receiver):
    study = begin(desk, focus="各地库存是否变化？", materials=[
        {"name": "仓库甲.csv", "text": "部件,库存\nP7,低\nP9,高\nP3,低"},
        {"name": "仓库乙.csv", "text": "部件,库存\nP9,高\nP3,低\nP7,低"},
        {"name": "仓库丙.csv", "text": "部件,库存\nP7,高\nP9,高\nP3,高"},
    ])
    check = assess(("met", "列出差异。", ["E1", "E2", "E3"]))
    check["move"]["lists"] = [{"id": "L1", "goal": "G1", "claim": "all_different"}]
    prompts = play(db, receiver, *(call("read", source=s, start=1, count=4) for s in ("M1", "M2", "M3")),
                   answer("仓库乙和仓库丙不同的是 P7、P9。", "E1", "E2", "E3"), check)
    assert prompts[-1]["lists"][0]["sources"] == ["M2", "M3"]
    item = state(desk, study)["objective"]["items"][0]
    assert item["status"] == "open" and "P3" in item["reason"] and "P9" in item["reason"]
    second = play(db, receiver, answer("三张表的重点部件有 P7、P9。", "E1", "E2", "E3"),
                  assess(("open", "未给出变化", [])))
    assert "lists" not in second[-1]


def test_after_repeated_failure_to_ground_a_result_switch_from_editing_to_a_new_decision(desk, db, receiver):
    study = begin(desk, focus="仓库记录的总件数是多少？", materials=[
        {"name": "余量.csv", "text": "物品,件数\n布,13\n茶,18"},
    ])
    draft = answer("未查到的总数是 73。", "E1")
    draft["move"]["findings"].append({"result": "布有 13 件。", "cites": ["E1"]})
    prompts = play(db, receiver, call("read", source="M1", start=1, count=3), draft, draft,
                   call("sql", sources=["M1"], sql="SELECT sum(CAST(件数 AS INT)) FROM M1"),
                   answer("总数是 31 件。", "E2"), assess(("met", "已有求和结果。", ["E2"])))
    assert prompts[2]["gap"]["unverified"] == ["73"]
    fresh = prompts[3]
    assert fresh["gap"]["reconsider"] and fresh["objective"]["items"][0]["status"] == "open"
    assert "未查到的总数" not in str(prompts) and "布有 13 件" not in str(prompts)
    assert {"call", "delegate", "partial", "needs_input"} <= fresh["actions"].keys()
    result = state(desk, study)
    assert result["state"] == "completed" and len(result["turns"]) == 6
    assert result["turns"][2]["reason"] == "evidence gap" and not result["turns"][2]["answer"]


def test_an_evidence_gap_cannot_buy_more_requests_without_progress_or_a_review_slot(desk, db, receiver):
    for budget in (16, 6):
        study = begin(desk, maxTurns=budget)
        draft = answer("共延迟 735 分钟。", "E1")
        draft["move"]["findings"].append({"result": "记录里有 R2。", "cites": ["E2"]})
        attempts = 3 if budget == 16 else 2
        prompts = play(db, receiver, opening(), call("read", source="M1", start=1, count=3), *([draft] * attempts))
        run = state(desk, study)
        assert run["state"] == "invalid" and len(run["turns"]) == attempts + 2
        assert "共延迟" not in str(prompts) and "共延迟" not in str(run)
        assert run["turns"][-1]["draftFindings"] == draft["move"]["findings"][1:]
        assert sum(t.get("reason") == "evidence gap" for t in run["turns"]) == attempts - 2


def test_interleaving_empty_searches_and_invalid_reports_cannot_reset_an_assignment(desk, db, receiver):
    for term, gained in [("暴雨", False), ("检修", True)]:
        study = begin(desk, maxIdle=3, scopes={"data": ["search"]}, focus="是否有异常？")
        wrong = {"move": {"action": "report", "finding": "未验证的推断"}}
        play(db, receiver, assignment(), wrong, call("search", sources=["M2"], term=term), wrong)
        run = state(desk, study)
        assert run["state"] == "running"
        if gained:
            assert run["turns"][-1]["actor"] == "data" and run["turns"][-2]["status"] == "revise"
            play(db, receiver, report("R2 遇到检修。", "E1"), assess(("met", "有检修记录", ["E1"])))
        else:
            assert run["turns"][-1]["actor"] == "lead" and run["turns"][-2]["status"] == "invalid"
            assert "连续" in run["turns"][-2]["fieldErrors"][-1]
        prompts = play(db, receiver, call("read", source="M2", start=1, count=3),
                       answer("R2 遇到检修。", "E2"), assess(("met", "有检修记录", ["E2"])))
        assert "未验证的推断" not in str(prompts)
        assert state(desk, study)["state"] == "completed"


def test_repeated_early_answers_offer_one_change_of_approach_then_end_without_new_evidence(desk, db, receiver):
    for investigate in (True, False):
        study = begin(desk, focus="值班簿写了什么？", maxTurns=30)
        draft = answer("计时表有记录。", "E1")
        missing = assess(("open", "尚未核对值班簿。", []))
        prompts = play(db, receiver, opening(), draft, missing, draft, missing)
        run = state(desk, study)
        assert run["state"] == "running"
        assert run["turns"][4]["answer"]["decision"]["reconsider"]
        if investigate:
            more = play(db, receiver, call("read", source="M2", start=1, count=3),
                        answer("R2 遇到检修。", "E2"), assess(("met", "登记明确。", ["E2"])))
            assert state(desk, study)["state"] == "completed"
            assert "answer" in more[1]["actions"] and "reconsider" not in more[1]
        else:
            partial = answer("计时表有两批。", "E1")
            partial["move"].update(action="partial", next="尚缺登记。")
            more = play(db, receiver, partial, missing)
            stopped = state(desk, study)
            assert stopped["state"] == "stalled" and len(stopped["turns"]) == 7
            assert "没有新增" in stopped["objective"]["lastCheck"]
        assert more[0]["reconsider"]["open"] == ["G1"] and "answer" not in more[0]["actions"]
        assert {"delegate", "call", "partial", "needs_input"} <= set(more[0]["actions"])
        assert "answer" in prompts[3]["actions"] and "计时表有记录" not in str(more[0]["history"])


def test_reconsideration_is_not_offered_when_only_submission_and_review_fit(desk, db, receiver):
    study = begin(desk, focus="需要哪些原始记录？", maxTurns=7)
    draft = answer("计时表有记录。", "E1")
    missing = assess(("open", "查询缺少新依据。", []))
    play(db, receiver, opening(), draft, missing, draft, missing)
    run = state(desk, study)
    assert run["state"] == "stalled" and len(run["turns"]) == 5
    assert not run["turns"][-1]["answer"]["decision"].get("reconsider")


def test_member_rejected_output_or_forbidden_call_only_ends_that_assignment(desk, db, receiver):
    for fault in ("invalid_receipt", "forbidden_tool"):
        study = begin(desk, focus="登记了什么？", scopes={"data": ["read"]})
        play(db, receiver, assignment(), call("read", source="M2", start=2, count=1))
        if fault == "invalid_receipt":
            envelope = receiver.body
            receiver.body = {**envelope, "message": {"role": "assistant", "content": "", "thinking": "not-a-result"}}
            try:
                run_team(db, 1)
            finally:
                receiver.body = envelope
        else:
            play(db, receiver, call("inspect", sources=["M1"]))
        run = state(desk, study)
        assert run["state"] == "running" and run["turns"][-1]["actor"] == "lead"
        assert run["turns"][-2]["status"] == "invalid"
        assert not run["turns"][-2]["observation"] and len(receiver.attempts) % 5 == 3
        prompts = play(db, receiver, answer("值班簿记载检修。", "E1"), assess(("met", "原文可核实。", ["E1"])))
        assert state(desk, study)["state"] == "completed"
        assert prompts[0]["unaccepted"][-1]["available"] == ["E1"] and "not-a-result" not in str(prompts)


def test_unknown_member_receipt_never_hands_back_or_runs_another_call(desk, db, receiver):
    study = begin(desk)
    play(db, receiver, assignment())
    receiver.status = None
    run_team(db, 1)
    run = state(desk, study)
    assert run["state"] == "unknown" and len(run["turns"]) == len(receiver.attempts) == 2
    assert run["turns"][-1]["actor"] == "data" and not run["turns"][-1]["observation"]


def test_saved_requirements_cannot_drop_a_clause_or_reset_the_idle_limit(desk, db, receiver):
    import json

    for damage in ({"maxTurns": 24}, {"maxIdle": 4}, {"criteria": ["只剩这一项。"]},
                   {"maxIdle": 999}, {"maxCalls": 0}, {"online": True}, {"deliverables": ["plot"]}):
        study = begin(desk)
        with db.begin() as con:
            con.exec_driver_sql("UPDATE inquiry SET mandate = mandate || %s::jsonb WHERE study_id=%s",
                                (json.dumps(damage), study))
        run_team(db, 1)
        run = state(desk, study)
        assert run["state"] == "withheld" and run["turns"][0]["requests"] == 0
        assert not receiver.attempts


def test_unoffered_completion_or_summary_cannot_bypass_the_action_contract(desk, db, receiver):
    study = begin(desk, focus="登记了什么？", maxTurns=16)
    draft = answer("计时表有两个批次。", "E1")
    gap = assess(("open", "还需查看值班簿。", []))
    legacy = {"move": {"action": "answer", "summary": "旧格式。", "cites": ["E1"], "next": ""}}
    play(db, receiver, opening(), legacy)
    run = state(desk, study)
    assert run["turns"][1]["status"] == "revise"
    prompts = play(db, receiver, draft, gap, draft, gap, draft)
    assert "answer" not in prompts[-1]["actions"]
    run = state(desk, study)
    assert run["turns"][-2]["status"] == "revise"
    assert "旧格式" not in str(run)
    play(db, receiver, call("read", source="M2", start=2, count=1),
         answer("R2 遇到检修。", "E2"), assess(("met", "已有记录。", ["E2"])))
    assert state(desk, study)["state"] == "completed"


def test_authority_drift_while_review_is_outstanding_cannot_publish_a_result(desk, db, receiver):
    from spur.research.inquiries.worker import receive, reserve
    from spur.diagnosis.executor import Receipt
    import json

    study = begin(desk, focus="计时表有几个批次？")
    play(db, receiver, opening(), answer("有两个批次。", "E1"))
    run = state(desk, study)
    params = {"project": "R17", "run": run["id"], "operation": run["turns"][-1]["operationId"]}
    packet = reserve(db, params, True)
    assert packet
    with db.begin() as con:
        con.exec_driver_sql("""UPDATE inquiry SET mandate=jsonb_set(mandate,'{maxCalls}','7') WHERE study_id=%s""",
                            (study,))
    reply = json.dumps(assess(("met", "已核实。", ["E1"])))
    receive(db, params, Receipt(params["operation"], "completed", 1, {}, reply), packet=packet)
    current = state(desk, study)
    assert current["state"] == "withheld" and not current["turns"][-1]["answer"]
    assert len(current["turns"]) == 3 and current["turns"][-1]["requests"] == 1


def test_reconsideration_can_use_a_member_even_when_the_owner_has_no_tool(desk, db, receiver):
    study = begin(desk, focus="登记了什么？", scopes={"lead": [], "data": ["read"]}, maxTurns=20)
    draft = answer("计时表有两个批次。", "E1")
    missing = assess(("open", "缺值班簿。", []))
    play(db, receiver, assignment(), call("read", source="M1", start=1, count=3),
         report("计时表有两个批次。", "E1"), assess(("blocked", "本次还没查明。", [])),
         draft, missing, draft, missing)
    run = state(desk, study)
    assert run["state"] == "running" and run["turns"][-2]["answer"]["decision"]["reconsider"]
    delegate = assignment()
    delegate["move"]["task"] = "值班簿中登记的异常是什么？"
    prompts = play(db, receiver, delegate, call("read", source="M2", start=2, count=1),
                   report("R2 遇到检修。", "E2"), assess(("met", "值班簿有登记。", ["E2"])),
                   answer("R2 遇到检修。", "E2"), assess(("met", "有登记。", ["E2"])))
    assert "delegate" in prompts[0]["actions"] and not prompts[0]["tools"]
    assert state(desk, study)["state"] == "completed"


def test_member_can_decline_an_assignment_without_a_token_tool_call_and_still_needs_review(desk, db, receiver):
    for blocked in (True, False):
        study = begin(desk, focus="登记了哪些异常？", scopes={"data": ["read"]}, maxCalls=1)
        claim = report("需要另一份记录。")
        decision = assess(("needs_input" if blocked else "open", "核实登记范围。", []))
        prompts = play(db, receiver, assignment(), claim, decision)
        assert "report" in prompts[1]["actions"] and "read" in prompts[1]["tools"]
        assert prompts[2]["phase"] == "review" and not prompts[2]["evidence"]
        run = state(desk, study)
        assert run["state"] == "running" and not run["turns"][2]["answer"]["decision"]["accepted"]
        if blocked:
            assert run["turns"][-1]["actor"] == "lead"
            prompts = play(db, receiver, call("read", source="M2", start=2, count=1))
            assert prompts[0]["handbacks"] and "需要另一份记录" not in str(prompts[0])
        else:
            assert run["turns"][-1]["actor"] == "data"
            prompts = play(db, receiver, call("read", source="M2", start=2, count=1),
                           report("值班簿记载检修。", "E1"), assess(("met", "有登记。", ["E1"])))
            assert prompts[0]["remainingCalls"] == 1
        play(db, receiver, answer("值班簿记载检修。", "E1"), assess(("met", "有登记。", ["E1"])))
        final = state(desk, study)
        assert final["state"] == "completed" and sum(bool(t["observation"]) for t in final["turns"]) == 1


def test_progress_uses_visible_columns_not_the_requested_table_list(desk, db, receiver):
    def wide(prefix):
        header = ",".join(f"{prefix}{n}" for n in range(32))
        return {"name": prefix + ".csv", "text": header + "\n" + ",".join(["值"] * 32)}

    study = begin(desk, focus="两份表有哪些列？", materials=[wide("甲"), wide("乙")], maxIdle=2)
    prompts = play(db, receiver, call("inspect", sources=["M1", "M2"]), call("inspect", sources=["M2"]),
                   call("inspect", sources=["M1"]), answer("两份表都含有完整的列名。", "E2"))
    first = state(desk, study)["turns"][0]["observation"]
    assert first["omitted"] == 16
    assert prompts[2]["progress"]["lastGain"] == 2 and prompts[2]["progress"]["idleActions"] == 0
    assert prompts[3]["progress"]["idleActions"] == 1 and "call" in prompts[3]["actions"]


def test_review_cannot_approve_a_computation_using_only_clipped_stdout(desk, db, receiver, monkeypatch):
    from spur.research.inquiries import sandbox

    def long_result(*args, **kwargs):
        return {"facts": {"stdout": "原始记录" * 1220 + "登记没有异常。", "truncated": False,
                          "access": {"sources": ["M1"], "files": []}}, "rows": [], "omitted": 0}

    monkeypatch.setattr(sandbox, "analyze", long_result)
    study = begin(desk, focus="汇总登记结果。")
    prompts = play(db, receiver, assignment(), call("python", sources=["M1"], code="print(files['M1'])"),
                   report("登记没有异常。", "E1"), assess(("met", "末尾已核对", ["E1"])))
    result = prompts[-1]["evidence"]["E1"]
    assert result["facts"]["truncated"] and "登记没有异常" not in str(result)
    checked = state(desk, study)["turns"][3]["answer"]["decision"]
    assert not checked["accepted"] and checked["result"] == "continue"
    assert checked["items"][0]["status"] == "open" and "截断" in checked["items"][0]["reason"]


def test_spent_read_scope_cannot_reopen_a_member_who_has_no_remaining_investigation(desk, db, receiver):
    study = begin(desk, focus="有哪些登记？", maxCalls=4, scopes={"data": ["read"]},
                  materials=[{"name": "记录簿.txt", "text": "维修登记\n停止营业"}])
    prompts = play(db, receiver, assignment(), call("read", source="M1", start=1, count=2),
                   report("记录了维修。", "E1"), assess(("open", "还要调查影响范围。", [])))
    assert not prompts[2]["tools"]
    run = state(desk, study)
    assert run["turns"][3]["answer"]["decision"]["result"] == "handback"
    assert run["turns"][4]["actor"] == "lead" and run["state"] == "running"
    play(db, receiver, answer("记录了维修和停止营业。", "E1"), assess(("met", "原行可查。", ["E1"])))
    assert state(desk, study)["state"] == "completed"


def test_current_tool_arguments_are_enforced_even_when_the_tool_is_generally_authorized(desk, db, receiver):
    from .test_harness import native

    for transport in ("structured", "functions"):
        study = begin(desk, calling=transport, focus="登记了什么？", scopes={"lead": ["read"]})
        calls = [("M1", 3), ("M1", 8), ("M2", 3)]
        if transport == "structured":
            prompts = play(db, receiver, *(call("read", source=k, start=1, count=n) for k, n in calls))
            assert "read" in prompts[1]["tools"]
        else:
            envelope = receiver.body
            replies = iter(native("read", {"source": k, "start": 1, "count": n, "why": "核对登记。"}, f"c{i}")
                           for i, (k, n) in enumerate(calls))
            receiver.body = lambda _: envelope | {"message": {"role": "assistant", "content": "",
                                                               "tool_calls": [next(replies)]}}
            try:
                run_team(db, len(calls))
            finally:
                receiver.body = envelope
            funcs = [f["function"] for f in receiver.attempts[-2][1]["tools"]]
            schema = next(f["parameters"] for f in funcs if f["name"] == "read")
            assert schema["properties"]["source"]["enum"] == ["M2"]
        run = state(desk, study)
        steps = run["turns"]
        assert steps[1]["status"] == "revise" and steps[1]["observation"] is None
        assert steps[2]["observation"]["id"] == "E2" and steps[2]["observation"]["sources"] == ["M2"]
        assert sum(s["requests"] or 0 for s in steps) == 3
        assert run["state"] == "running"
        submit(desk, study, {"action": "stop", "id": run["id"]})
