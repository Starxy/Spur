"""Public workbench and model boundary for self-directed study teams."""

from uuid import uuid4

from .test_executor import receiver
from .test_inquiries import new_study, order, run_team, state, submit, team
from .test_research import desk, edit, snapshot


def test_catalog_shows_presets_and_persists_overrides_without_crossing_studies(desk):
    study = new_study(desk)
    board = snapshot(desk, study)
    inventory = board["toolbox"]
    tools = {t["id"] for t in inventory["tools"]}
    assert {"read", "search", "sql", "python", "align", "relations"} <= tools
    assert len({t["category"] for t in inventory["tools"]}) >= 3
    assert "python" in inventory["presets"]["stats"]
    assert "python" not in inventory["presets"]["lead"]
    member = next(a for a in board["agents"] if a["id"] == "data")
    for invalid in (["shell"], ["read", "read"]):
        edit(desk, {"type": "agent", "agent": member | {"tools": invalid}, "revision": 1}, study, status=422)
    edit(desk, {"type": "agent", "agent": member | {"tools": ["search"]}, "revision": 1}, study)
    assert next(a for a in snapshot(desk, study)["agents"] if a["id"] == "data")["tools"] == ["search"]
    assert not next(a for a in snapshot(desk)["agents"] if a["id"] == "data").get("tools")
    custom = member | {"name": "白露", "id": uuid4().hex, "tools": []}
    edit(desk, {"type": "agent", "agent": custom, "revision": 2}, study)
    assert snapshot(desk, study)["agents"][-1]["tools"] == []


def start_order(**kwargs):
    return order(consent="team_tools_v2", maxTurns=24, **kwargs)


def test_permission_snapshot_can_only_narrow_the_saved_team_and_preserves_an_empty_selection(desk):
    study = new_study(desk)
    member = next(a for a in snapshot(desk, study)["agents"] if a["id"] == "data")
    edit(desk, {"type": "agent", "agent": member | {"tools": ["read"]}, "revision": 1}, study)
    for bad in ({"data": ["sql"]}, {"ghost": ["read"]}):
        submit(desk, study, start_order(revision=2, scopes=bad), 422)
    body = start_order(revision=2, scopes={"lead": [], "data": ["read"]}, focus="哪批要重查？")
    submit(desk, study, body)
    edit(desk, {"type": "agent", "agent": member | {"tools": None}, "revision": 2}, study)
    submit(desk, study, body)
    submit(desk, study, body | {"online": True}, 409)
    current = state(desk, study)
    assert current["protocol"] == "inquiry/v2" and current["maxTurns"] == 24
    assert current["question"] == "哪批要重查？"
    assert current["scopes"]["lead"] == [] and current["scopes"]["data"] == ["read"]
    assert "literature" not in current["scopes"]["papers"]
    assert current["online"] is False
    submit(desk, study, {"action": "stop", "id": body["id"]})
    submit(desk, study, start_order(revision=3, online=True))
    current = state(desk, study)
    assert "literature" in current["scopes"]["papers"]
    assert "sql" in current["scopes"]["data"]


def delegate():
    return {"plan": ["回查记录"], "move": {"action": "delegate", "member": "小数",
                                    "task": "哪些批次有检修记录？", "why": "先查现场材料。"}}


def call(tool, **options):
    return {"move": {"action": "call", "why": "回查原文。", "query": {"tool": tool, **options}}}


def report(*refs):
    return {"move": {"action": "report", "finding": "R2 遇到检修。", "limit": "影响未明。", "cites": list(refs)}}


def conclude(*refs):
    return {"move": {"action": "answer", "summary": "R2 遇到检修。", "next": "复测。", "cites": list(refs)}}


def test_owner_delegates_the_problem_and_member_chooses_followups_then_hands_back_evidence(desk, db, receiver):
    study = new_study(desk)
    prompts = []

    def decide(prompt):
        prompts.append(prompt)
        if prompt["actor"] == "lead":
            return delegate() if not prompt["history"] else conclude("E1", "E2")
        if len(prompt["history"]) == 1:
            return call("search", sources=["M2"], term="检修")
        if len(prompt["history"]) == 2:
            return call("read", source="M1", start=3, count=1)
        return report("E1", "E2")

    team(receiver, decide)
    submit(desk, study, start_order(scopes={"data": ["read", "search"]}))
    run_team(db, 5)
    current = state(desk, study)
    assert current["state"] == "answered", current["turns"]
    steps = current["turns"]
    assert [s["actor"] for s in steps] == ["lead", "data", "data", "data", "lead"]
    assert not steps[0]["observation"] and "query" not in steps[0]["answer"]["move"]
    assert steps[1]["observation"]["rows"][0] == {"source": "M2", "line": 2, "text": "R2 遇到检修"}
    assert steps[2]["observation"]["rows"][0]["text"] == "R2,22,27"
    assert all(set(p["tools"]) == {"read", "search"} for p in prompts[1:4])
    assert prompts[2]["history"][-1]["observation"]["id"] == "E1"
    assert prompts[-1]["history"][-1]["move"]["finding"] == "R2 遇到检修。"
    assert all(s["requests"] == 1 for s in steps)


def test_forbidden_call_is_rejected_even_when_the_model_ignores_its_own_menu(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(scopes={"data": ["search"]}))
    team(receiver, lambda p: delegate() if not p["history"] else call("read", source="M1", start=1, count=3))
    run_team(db, 2)
    run = state(desk, study)
    assert run["state"] == "invalid"
    assert run["turns"][-1]["reason"] == "tool forbidden"
    assert not any(s["observation"] for s in run["turns"])


def compare_order():
    return start_order(materials=[
        {"name": "甲.csv", "text": "id,状态\nx1,开\nx2,关\nx3,开\nx4,开\nx4,关\n"},
        {"name": "乙.csv", "text": "id,状态\nx3,开\nx2,开\nx4,开\nx5,关\n"},
    ])


def test_member_aligns_unordered_tables_reporting_duplicates_changes_and_both_line_numbers(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, compare_order())
    team(receiver, lambda p: delegate() if not p["history"] else
         call("align", left="M1", right="M2", key="id", column="状态"))
    run_team(db, 2)
    run = state(desk, study)
    assert run["state"] == "running"
    obs = run["turns"][1]["observation"]
    assert obs["facts"]["counts"] == {"相同": 1, "变化": 1, "仅左表": 1, "仅右表": 1, "重复": 1}
    change = next(r for r in obs["rows"] if r["key"] == "x2")
    assert change["leftLine"] == 3 and change["rightLine"] == 3
    assert change["left"] == "关" and change["right"] == "开"
    assert obs["sources"] == ["M1", "M2"]


def test_read_only_query_can_recover_from_an_error_then_join_original_tables(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, compare_order())
    requests = iter([
        delegate(),
        call("sql", sources=["M1"], sql="DELETE FROM M1"),
        call("sql", sources=["M1"], sql="SELECT id FROM M2"),
        call("sql", sources=["M1", "M2"], sql=(
            'SELECT a.id, a.状态, b.状态, a._line AS 原行 FROM M1 a JOIN M2 b ON a.id=b.id '
            'WHERE a.状态 <> b.状态 ORDER BY a.id'
        )),
        {"move": {"action": "report", "finding": "x2 的状态不同。", "limit": "需查重复。", "cites": ["E3"]}},
    ])
    team(receiver, lambda p: next(requests))
    run_team(db, 5)
    turns = state(desk, study)["turns"]
    assert turns[1]["observation"]["error"]
    assert turns[2]["observation"]["error"]
    obs = turns[3]["observation"]
    assert obs["facts"]["columns"] == ["id", "状态", "状态", "原行"]
    assert obs["rows"] == [["x2", "关", "开", 3], ["x4", "关", "开", 6]]
    assert turns[5]["actor"] == "lead"


def test_candidate_graph_retains_origins_and_flags_incompatible_attributes_without_domain_rules(desk, db, receiver):
    study = new_study(desk, goal="两份运输记录能否组成一条连续证据？")
    submit(desk, study, start_order(materials=[{
        "name": "运输.txt", "text": "货源增加后仓库库存上升\n仓库出库量增加时港口吞吐增加\n港口吞吐增加后下游延误减少",
    }]))
    rows = [
        {"source": "M1", "line": i, "fromNode": a, "fromState": x, "toNode": b, "toState": y,
         "relation": verb, "stance": "支持", "condition": "当月",
         "excerpt": ["货源增加后仓库库存上升", "仓库出库量增加时港口吞吐增加", "港口吞吐增加后下游延误减少"][i-1]}
        for i, (a, x, b, y, verb) in enumerate([
            ("货源", "数量", "仓库", "库存", "增加"), ("仓库", "出库量", "港口", "吞吐", "增加"),
            ("港口", "吞吐", "下游", "延误", "减少")], 1)
    ]
    requests = iter([
        {"plan": ["检查不同阶段的衔接"], "move": delegate()["move"] | {"member": "拾文", "task": "查运输证据"}},
        call("read", source="M1", start=1, count=3),
        call("relations", edges=[rows[0] | {"line": 97}]),
        call("relations", edges=rows),
        call("paths", start="", end="", maxDepth=3),
        {"move": report("E3")["move"] | {"finding": "两次记录对仓库的测量不一致。"}},
        {"move": conclude("E3")["move"] | {"summary": "两次记录的测量不一致。"}},
    ])
    prompts = []

    def respond(packet):
        prompts.append(packet)
        return next(requests)

    team(receiver, respond)
    run_team(db, 7)
    turns = state(desk, study)["turns"]
    results = [t["observation"] for t in turns]
    check = [{"node": "仓库", "incoming": "库存", "outgoing": "出库量", "edges": ["E3.1", "E3.2"]}]
    assert "attributeChecks" not in prompts[3]
    assert prompts[4]["attributeChecks"] == prompts[6]["attributeChecks"] == check
    assert turns[5]["attributeChecks"] == turns[6]["attributeChecks"] == check
    assert results[2]["error"]
    assert results[3]["rows"][0]["quote"] == "货源增加后仓库库存上升"
    assert "仓库出库量增加时港口吞吐增加" in results[3]["outputs"]["候选关系.csv"]
    assert "E1" in results[3]["outputs"]["候选关系.csv"]
    assert results[4]["facts"]["compatible"] == 1
    assert results[4]["facts"]["blocked"] == 1
    assert {r["via"] for r in results[4]["rows"]} == {"仓库", "港口"}
    assert "E3.1" in results[4]["outputs"]["路径检查.csv"]


def test_member_can_search_a_corpus_diff_a_revision_and_recover_the_original_hit(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(materials=[
        {"name": "v1.txt", "text": "早班正常。\n雨后部分道路中断。\n晚班正常。"},
        {"name": "v2.txt", "text": "早班正常。\n雨后部分道路中断，晚班延误。\n另有补报。"},
    ]))
    requests = iter([
        {"plan": ["对照原件"], "move": delegate()["move"] | {"member": "拾文"}},
        call("retrieve", sources=["M1", "M2"], terms=["晚班", "中断"]),
        call("diff", left="M1", right="M2"),
        call("recall", evidence="E1"),
    ])
    team(receiver, lambda p: next(requests))
    run_team(db, 4)
    results = [t["observation"] for t in state(desk, study)["turns"]]
    assert results[1]["rows"][0]["source"] == "M2"
    assert results[1]["rows"][0]["line"] == 2
    assert results[2]["rows"][0]["leftLine"] == 2
    assert results[2]["rows"][0]["rightLine"] == 2
    assert results[3]["rows"] == results[1]["rows"]


def test_paper_search_requires_both_permissions_and_replay_never_resends_a_search(desk, db, receiver, monkeypatch):
    import http.client

    calls = []

    class Remote:
        status = 200

        def __init__(self, host, timeout):
            assert host == "www.ebi.ac.uk"

        def request(self, method, path, **kwargs):
            calls.append((method, path))

        def getresponse(self):
            return self

        def read(self, limit):
            return b'{"hitCount":1,"resultList":{"result":[{"title":"Text mining","id":"1234","source":"MED","pubYear":"2020","abstractText":"Study."}]}}'

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", Remote)
    study = new_study(desk)
    first = {"plan": ["核对出处"], "move": delegate()["move"] | {"member": "拾文"}}
    search = call("literature", terms="text mining")
    actions = iter([first, search, first, search, {"move": {
        "action": "report", "finding": "找到一项文献记录。", "limit": "只有摘要。", "cites": ["E1"]}},
        {"move": {"action": "needs_input", "summary": "需要核对全文。", "next": "请补充全文。", "cites": ["E1"]}}])
    team(receiver, lambda p: next(actions))
    submit(desk, study, start_order())
    run_team(db, 2)
    assert not calls and state(desk, study)["state"] == "invalid"
    submit(desk, study, start_order(online=True))
    run_team(db, 4)
    run = state(desk, study)
    assert run["state"] == "needs_input"
    assert run["turns"][1]["observation"]["rows"][0]["title"] == "Text mining"
    assert len(calls) == 1 and calls[0][0] == "GET" and "text+mining" in calls[0][1]


def test_assignment_budget_reserves_a_handoff_and_numeric_bounds_are_computed_from_the_question(desk, db, receiver):
    study = new_study(desk, goal="运量每批至少 23 件，表中两次都达标吗？")
    body = start_order(maxCalls=1)
    submit(desk, study, body)
    prompts = []
    actions = iter([
        delegate(),
        call("sql", sources=["M1"], sql='SELECT 批次, CAST(现在 AS INT) AS 运量 FROM M1'),
        {"move": {"action": "report", "finding": "R1 不足，R2 达到要求。", "limit": "仅供本轮参考。", "cites": ["E1"]}},
        {"move": {"action": "answer", "summary": "R1 有 16 件，R2 有 27 件。并非都达标。", "next": "", "cites": ["E1"]}},
    ])

    def decide(prompt):
        prompts.append(prompt)
        return next(actions)

    team(receiver, decide)
    run_team(db, 4)
    current = state(desk, study)
    assert current["state"] == "answered"
    assert current["maxCalls"] == 1
    assert not prompts[2]["tools"] and prompts[2]["remainingCalls"] == 0
    assert current["turns"][1]["observation"]["facts"]["comparisons"] == [
        {"criterion": "至少 23", "satisfied": [27], "outside": [16]},
    ]


def test_duplicate_sql_across_input_lists_is_not_executed_twice_and_can_hand_back(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, compare_order())
    sql = "SELECT COUNT(*) AS n FROM M1"
    actions = iter([
        delegate(), call("sql", sources=["M1", "M2"], sql=sql),
        call("sql", sources=["M1"], sql=sql + ";"),
        {"move": {"action": "report", "finding": "共有 5 行。", "limit": "有重复记录。", "cites": ["E1"]}},
    ])
    team(receiver, lambda p: next(actions))
    run_team(db, 4)
    turns = state(desk, study)["turns"]
    assert turns[2]["status"] == "revise" and turns[2]["reason"] == "repeated query"
    assert turns[2]["observation"] is None
    assert turns[-1]["actor"] == "lead"


def test_stop_during_a_slow_tool_preserves_the_model_receipt_without_adopting_late_data(
    desk, db, receiver, monkeypatch,
):
    import http.client
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    called, release = Event(), Event()

    class SlowConnection:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, *args, **kwargs):
            called.set()
            release.wait(12)
            raise OSError("Connection closed")

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", SlowConnection)
    study = new_study(desk)
    body = start_order(online=True)
    submit(desk, study, body)
    actions = iter([{"plan": ["查题名"], "move": delegate()["move"] | {"member": "拾文"}},
                    call("literature", terms="text mining")])
    team(receiver, lambda p: next(actions))
    run_team(db, 1)
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(run_team, db, 1)
        try:
            assert called.wait(8)
            submit(desk, study, {"action": "stop", "id": body["id"]})
        finally:
            release.set()
        pending.result(timeout=8)
    run = state(desk, study)
    assert run["state"] == "stopped"
    assert run["turns"][-1]["observation"] is None
    assert run["turns"][-1]["requests"] == 1


def test_new_member_receives_only_the_task_and_evidence_index_until_they_recall(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    first_report = report("E1")
    first_report["move"]["limit"] = "盲查前不应看见这条解释"
    actions = iter([
        delegate(), call("read", source="M2", start=2, count=1), first_report,
        {"move": delegate()["move"] | {"member": "棱镜", "task": "独立查原句。"}},
        call("recall", evidence="E1"), report("E2"), conclude("E1", "E2"),
    ])
    prompts = []

    def decide(p):
        prompts.append(p)
        return next(actions)

    team(receiver, decide)
    run_team(db, 7)
    reviewer = prompts[4]
    assert reviewer["assignment"] == "独立查原句。"
    assert reviewer["question"] == reviewer["assignment"]
    assert [e["id"] for e in reviewer["index"]] == ["E1"]
    assert "盲查前不应看见" not in str(reviewer)
    assert "R2 遇到检修" not in str(reviewer)
    assert "R2 遇到检修" in str(prompts[5])
    assert "recall" not in prompts[5]["tools"]
    assert prompts[5]["index"] == []
    assert prompts[5]["history"][-1]["observation"]["id"] == "E2"
    assert "recall" in prompts[6]["tools"]  # Another actor can still consult the original.
    assert "盲查前不应看见" in str(prompts[6])
    assert state(desk, study)["state"] == "answered"


def test_misattributed_net_difference_must_be_corrected_by_citing_a_changed_identifier(desk, db, receiver):
    study = new_study(desk)
    body = start_order(materials=[
        {"name": "早.csv", "text": "编号,停留\nA27,3\nA29,2\n"},
        {"name": "晚.csv", "text": "编号,停留\nA29,3\nA27,3\n"},
    ])
    submit(desk, study, body)
    actions = iter([
        {"plan": ["核对停留变化"], **call("read", source="M1", start=1, count=3)},
        call("read", source="M2", start=1, count=3),
        {"move": {"action": "answer", "summary": "两组相差 1，即编号 A27。", "next": "", "cites": ["E1", "E2"]}},
        {"move": {"action": "answer", "summary": "A29 从 2 变为 3。", "next": "", "cites": ["E1", "E2"]}},
    ])
    team(receiver, lambda p: next(actions))
    run_team(db, 4)
    run = state(desk, study)
    assert run["state"] == "answered"
    assert run["turns"][2]["reason"] == "same record"
    assert run["turns"][-1]["references"] == [{"key": "A29", "source": "M1", "line": 3},
                                                {"key": "A29", "source": "M2", "line": 2}]


def test_repeated_unsupported_member_conclusion_returns_control_without_importing_the_claim(desk, db, receiver):
    study = new_study(desk, goal="每批至少 23 件，同一批书是否都达标？")
    submit(desk, study, start_order(maxCalls=1))
    invalid = {"move": {"action": "report", "finding": "两批分别为 16、27 件；两批均满足至少 23 件的要求。",
                        "limit": "仅限这两批。", "cites": ["E1"]}}
    actions = iter([
        delegate(),
        call("sql", sources=["M1"], sql="SELECT 批次, CAST(现在 AS INT) AS 件数 FROM M1"),
        invalid, invalid,
        {"move": {"action": "answer", "summary": "两批分别为 16、27 件，并非都满足至少 23 件的要求。",
                  "next": "复测低于要求的一批。", "cites": ["E1"]}},
    ])
    prompts = []

    def decide(prompt):
        prompts.append(prompt)
        return next(actions)

    team(receiver, decide)
    run_team(db, 5)
    result = state(desk, study)
    assert result["state"] == "answered"
    assert [t["status"] for t in result["turns"]] == ["done", "done", "revise", "invalid", "done"]
    assert result["turns"][2]["reason"] == "contradicted bound"
    assert prompts[3]["feedback"]
    assert "均满足" not in str(prompts[-1])
    assert prompts[-1]["unaccepted"][0]["name"] == "小数"
    assert prompts[-1]["history"][-1]["observation"]["id"] == "E1"


def test_invalid_report_at_budget_limit_still_leaves_the_owner_a_turn(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order() | {"maxTurns": 6})
    actions = iter([
        delegate(),
        call("read", source="M2", start=2, count=1),
        call("read", source="M1", start=2, count=1),
        call("search", sources=["M1"], term="R2"),
        report("E99"), conclude("E1"),
    ])
    team(receiver, lambda _: next(actions))
    run_team(db, 6)
    result = state(desk, study)
    assert result["state"] == "answered"
    assert result["turns"][-2]["status"] == "invalid"
    assert result["turns"][-2]["answer"] is None
    assert result["turns"][-1]["actor"] == "lead"


def test_analysis_notes_are_versioned_and_only_visible_after_explicit_recall(desk, db, receiver, monkeypatch):
    import json
    from spur.research.inquiries import sandbox

    jobs, packets = [], []

    def compute(payload):
        jobs.append(json.loads(payload))
        return json.dumps({"stdout": "已复查", "outputs": {"结果.csv": "id,n\nA," + str(len(jobs))}}).encode()

    monkeypatch.setattr(sandbox, "run_container", compute)
    study = new_study(desk)
    submit(desk, study, start_order())
    actions = iter([
        delegate(), call("python", sources=["M1"], code="print('第一次计算')"),
        call("python", sources=["M1"], code="print('第二次计算')"),
        {"move": report("E2")["move"] | {"finding": "已复查。"}},
        {"move": delegate()["move"] | {"member": "方差"}},
        call("python", sources=["M1"], code="print('独立计算')"),
        call("recall", evidence="E1"),
        call("python", sources=["M1"], code="print('复查他人结果')"),
    ])

    def decide(p):
        packets.append(p)
        return next(actions)

    team(receiver, decide)
    run_team(db, 8)
    current = state(desk, study)
    turns = current["turns"]
    assert len(jobs) == 4
    assert jobs[0]["workspace"] == jobs[2]["workspace"] == {}
    assert jobs[1]["workspace"] == {"E1/结果.csv": "id,n\nA,1"}
    assert turns[1]["observation"]["outputs"] == {"结果.csv": "id,n\nA,1"}
    assert turns[2]["observation"]["outputs"] == {"结果.csv": "id,n\nA,2"}
    assert "E1/结果.csv" in packets[2]["workspace"]
    assert not packets[5]["workspace"]
    assert "workspace/E3" in packets[5]["pythonHelp"] and "workspace/E1" not in packets[5]["pythonHelp"]
    assert jobs[2]["references"] == ["E3"]
    assert "workspace/E5" in packets[7]["pythonHelp"]
    assert jobs[-1]["workspace"] == {"E1/结果.csv": "id,n\nA,1", "E3/结果.csv": "id,n\nA,3"}
    assert "E1/结果.csv" in turns[7]["observation"]["workspaceInputs"]


def test_bad_generated_file_is_recoverable_and_no_host_file_can_be_named(desk, db, receiver, monkeypatch):
    from spur.research.inquiries import sandbox

    monkeypatch.setattr(sandbox, "run_container", lambda _: b'{"outputs":{"../output.txt":"forged"}}')
    study = new_study(desk)
    submit(desk, study, start_order())
    actions = iter([delegate(), call("python", sources=["M1"], code="print(0)")])
    team(receiver, lambda p: next(actions))
    run_team(db, 2)
    steps = state(desk, study)["turns"]
    assert steps[1]["observation"]["error"]
    assert "outputs" not in steps[1]["observation"]
    assert steps[2]["actor"] == "data"


def test_online_only_team_follows_an_open_paper_and_reuses_the_quoted_passage(desk, db, receiver, monkeypatch):
    import http.client

    sent, prompts = [], []

    class Papers:
        status = 200

        def __init__(self, host, timeout):
            assert host == "www.ebi.ac.uk"

        def request(self, method, path, **kwargs):
            sent.append((method, path))

        def getresponse(self):
            return self

        def read(self, limit):
            if "/search?" in sent[-1][1]:
                return (b'{"hitCount":2,"resultList":{"result":[{"title":"Libraries","pmcid":"PMC2222",'
                        b'"isOpenAccess":"Y"},{"title":"Locked","pmcid":"PMC7777","isOpenAccess":"N"}]}}')
            return (b'<article><body><sec><title>Results</title><p>Local survey.</p>'
                    b'<p>Delivery takes <i>longer</i> during repairs.</p></sec></body></article>')

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", Papers)
    study = new_study(desk, goal="公开论文如何描述送书耗时？")
    submit(desk, study, start_order(materials=[]), 422)
    submit(desk, study, start_order(materials=[], scopes={"papers": ["read"]}, online=True), 422)
    submit(desk, study, start_order(materials=[], online=True))
    actions = iter([
        {"plan": ["查找文献原句"], "move": delegate()["move"] | {"member": "拾文", "task": "检索公开依据。"}},
        call("literature", terms="library delivery"),
        call("paper", pmcid="PMC2222", start=1, term="repairs"),
        call("relations", edges=[{
            "source": "PMC2222", "line": 2, "excerpt": "Delivery takes longer during repairs.",
            "fromNode": "repairs", "fromState": "进行", "toNode": "Delivery", "toState": "时间",
            "relation": "同时发生", "stance": "相关", "condition": "调查期间",
        }]),
        {"move": report("E2", "E3")["move"] | {"finding": "检修期间耗时较长。"}},
        {"move": conclude("E2", "E3")["move"] | {"summary": "检修期间耗时较长。"}},
    ])

    def choose(p):
        prompts.append(p)
        return next(actions)

    team(receiver, choose)
    run_team(db, 6)
    run = state(desk, study)
    assert not prompts[0]["tools"]
    assert set(prompts[1]["tools"]) == {"literature"}
    assert "paper" in prompts[2]["tools"] and "read" not in prompts[2]["tools"]
    assert "relations" not in prompts[2]["tools"] and "relations" in prompts[3]["tools"]
    assert run["state"] == "answered"
    assert run["turns"][2]["observation"]["rows"] == [
        {"pmcid": "PMC2222", "paragraph": 2, "text": "Delivery takes longer during repairs."},
    ]
    result = run["turns"][3]["observation"]
    row, = result["rows"]
    assert row["paragraph"] == 2 and row["basis"] == "E2"
    assert row["sha256"] == run["turns"][2]["observation"]["facts"]["sha256"]
    assert row["sha256"] in result["outputs"]["候选关系.csv"]
    assert "PMC2222" in result["outputs"]["候选关系.csv"]
    assert len(sent) == 2
    assert sent[1] == ("GET", "/europepmc/webservices/rest/PMC2222/fullTextXML")


def test_unseen_publication_id_is_never_requested(desk, db, receiver, monkeypatch):
    from spur.research.inquiries import literature

    def mocked_search(terms):
        return {"facts": {"matches": 2}, "rows": [
            {"pmcid": "PMC2222", "open": True}, {"pmcid": "PMC3333", "open": False},
        ], "omitted": 0}

    monkeypatch.setattr(literature, "search", mocked_search)
    study = new_study(desk)
    submit(desk, study, start_order(online=True))
    moves = iter([
        {"plan": ["文献"], "move": delegate()["move"] | {"member": "拾文"}},
        call("literature", terms="library delivery"),
        call("paper", pmcid="PMC3333", start=1, term=""),
        call("paper", pmcid="PMC9999", start=1, term=""),
    ])
    team(receiver, lambda p: next(moves))
    run_team(db, 4)
    run = state(desk, study)
    assert run["turns"][2]["observation"]["error"]
    assert run["turns"][3]["observation"]["error"]
    assert "paper" in run["scopes"]["papers"]


def test_correction_identifies_the_unsubstantiated_value_and_does_not_repeat_the_faulty_answer(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    prompts = []
    actions = iter([
        {"plan": ["核对现场"], **call("read", source="M2", start=2, count=1)},
        {"move": conclude("E1")["move"] | {"summary": "R2 遇到检修，耽搁了 72 分钟。"}},
        conclude("E1"),
    ])

    def decide(p):
        prompts.append(p)
        return next(actions)

    team(receiver, decide)
    run_team(db, 3)
    result = state(desk, study)
    assert result["turns"][1]["unverified"] == ["72"]
    assert "72" in prompts[-1]["feedback"] and "耽搁" not in str(prompts[-1])
    assert result["turns"][-1]["references"] == [{"source": "M2", "key": "R2", "line": 2}]


def test_a_conclusion_does_not_lose_early_observations_under_later_long_code_and_printouts(desk, db, receiver, monkeypatch):
    import json
    from spur.research.inquiries import sandbox

    monkeypatch.setattr(sandbox, "run_container", lambda _: json.dumps({
        "stdout": "结果 16\n" + "重复内容" * 1200,
    }).encode())
    study = new_study(desk)
    submit(desk, study, start_order())
    prompts = []
    actions = iter([
        delegate(), call("read", source="M2", start=2, count=1),
        *(call("python", sources=["M1"], code=f"print({i}) #" + "z" * 2900) for i in range(3)),
        report("E1"), conclude("E1"),
    ])

    def decide(p):
        prompts.append(p)
        return next(actions)

    team(receiver, decide)
    run_team(db, 7)
    assert state(desk, study)["state"] == "answered"
    assert "R2 遇到检修" in str(prompts[-1]["history"])
    assert "结果 16" in str(prompts[-1]["history"])
    assert len(json.dumps(prompts[-1]["history"], ensure_ascii=False)) < 14000


def test_repeated_ids_in_a_union_are_traced_to_source_tables_not_assumed_to_be_duplicates(desk, db, receiver):
    study = new_study(desk, goal="有哪些重复编号？")
    lead = next(a for a in snapshot(desk, study)["agents"] if a["id"] == "lead")
    edit(desk, {"type": "agent", "agent": lead | {"tools": ["sql"]}, "revision": 1}, study)
    submit(desk, study, start_order(revision=2, materials=[
        {"name": "本月.csv", "text": "code,重量\nX12,23\nX13,25"},
        {"name": "下月.csv", "text": "code,重量\nX13,24\nX15,25"},
        {"name": "其他.csv", "text": "code,重量\nX13,2"},
    ]))
    actions = iter([
        {"plan": ["核对各版编号"], **call("sql", sources=["M1", "M2", "M3"],
                                            sql="SELECT code FROM M1 UNION ALL SELECT code FROM M2")},
        {"move": conclude("E1")["move"] | {"summary": "存在编号重复（如 X13）的数据异常。"}},
        {"move": conclude("E1")["move"] | {"summary": "两份表均有 X13，各自只有一次。"}},
    ])
    team(receiver, lambda _: next(actions))
    run_team(db, 3)
    steps = state(desk, study)["turns"]
    assert steps[0]["observation"]["facts"]["tables"] == ["M1", "M2"]
    assert steps[0]["observation"]["facts"]["repeatedKeys"] == [
        {"key": "X13", "column": "code", "occurrences": {"M1": 1, "M2": 1}},
    ]
    assert steps[1]["reason"] == "shared key"
    assert steps[2]["references"] == [{"key": "X13", "source": "M1", "line": 3},
                                       {"key": "X13", "source": "M2", "line": 2}]


def test_real_within_table_duplicates_are_preserved_as_an_observation(desk, db, receiver):
    study = new_study(desk)
    lead = next(a for a in snapshot(desk, study)["agents"] if a["id"] == "lead")
    edit(desk, {"type": "agent", "agent": lead | {"tools": ["sql"]}, "revision": 1}, study)
    submit(desk, study, compare_order() | {"revision": 2})
    actions = iter([
        {"plan": ["检查表格"], **call("sql", sources=["M1", "M2"], sql="SELECT id FROM M1 UNION ALL SELECT id FROM M2")},
        {"move": conclude("E1")["move"] | {"summary": "甲表存在编号重复（如 x4）。"}},
    ])
    team(receiver, lambda _: next(actions))
    run_team(db, 2)
    run = state(desk, study)
    assert run["state"] == "answered"
    assert run["turns"][0]["observation"]["facts"]["repeatedKeys"][-1]["occurrences"]["M1"] == 2


def test_batch_analyses_respect_sql_strings_and_keep_successful_reads_apart_from_bad_ones(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, compare_order())
    batch = ("SELECT 'x;1', COUNT(*) FROM M1; SELECT bad FROM M2; "
             "DELETE FROM M2; SELECT COUNT(*) FROM M2;")
    actions = iter([delegate(), call("sql", sources=["M1", "M2"], sql=batch)])
    team(receiver, lambda _: next(actions))
    run_team(db, 2)
    step = state(desk, study)["turns"][1]["observation"]
    assert step["facts"]["sets"] == 4
    assert step["facts"]["tables"] == ["M1", "M2"]
    assert step["rows"][0]["values"] == [["x;1", 5]]
    assert step["rows"][0]["tables"] == ["M1"]
    assert "error" in step["rows"][1] and "error" in step["rows"][2]
    assert step["rows"][3]["values"] == [[4]]
    assert step["rows"][3]["tables"] == ["M2"]


def test_file_identifiers_can_name_unread_materials_without_grounding_their_contents(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    actions = iter([
        {"plan": ["核对现场"], **call("read", source="M2", start=2, count=1)},
        {"move": conclude("E1")["move"] | {"summary": "M1 有 R99。"}},
        {"move": conclude("E1")["move"] | {"summary": "M2 显示 R2 遇到检修，M1 尚未查看。"}},
    ])
    team(receiver, lambda _: next(actions))
    run_team(db, 3)
    run = state(desk, study)
    assert run["turns"][1]["unverified"] == ["R99"]
    assert run["state"] == "answered"


def test_after_a_repeated_read_an_agent_can_change_methods_and_see_their_actual_tool_signatures(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(scopes={"data": ["read", "sql"]}))
    read = call("read", source="M1", start=1, count=2)
    moves = iter([delegate(), read, read, call("sql", sources=["M1"], sql="SELECT 批次 FROM M1")])
    packets = []

    def decide(prompt):
        packets.append(prompt)
        return next(moves)

    team(receiver, decide)
    run_team(db, 4)
    run = state(desk, study)
    assert run["turns"][2]["reason"] == "repeated query"
    assert run["turns"][3]["observation"]["rows"] == [["R1"], ["R2"]]
    assert set(packets[3]["tools"]) == {"sql", "read"}
    assert "sources" in packets[3]["tools"]["sql"]
    assert "read" in packets[3]["tools"] and "count" in packets[3]["tools"]["read"]
    assert packets[3]["assignment"] == delegate()["move"]["task"]


def test_recalled_or_reannotated_relations_do_not_multiply_paths_or_promote_correlation(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(materials=[{
        "name": "物流.txt", "text": "仓库供货增加后港口库存增加\n港口库存上升后船厂库存上升\n船厂库存与仓库供货正相关",
    }]))
    edges = [
        {"source": "M1", "line": i, "fromNode": a, "fromState": x, "toNode": b, "toState": y,
         "relation": relation, "stance": "支持", "condition": "旺季",
         "excerpt": ["仓库供货增加后港口库存增加", "港口库存上升后船厂库存上升", "船厂库存与仓库供货正相关"][i-1]}
        for i, (a, x, b, y, relation) in enumerate([
            ("仓库", "供货", "港口", "库存", "增加"), ("港口", "库存", "船厂", "库存", "增加"),
            ("船厂", "库存", "仓库", "供货", "正相关")], 1)
    ]
    packets = []
    moves = iter([
        {"plan": ["检查衔接"], "move": delegate()["move"] | {"member": "拾文"}},
        call("read", source="M1", start=1, count=3),
        call("relations", edges=edges),
        call("recall", evidence="E2"),
        call("relations", edges=edges[:2]),
        call("paths", start="", end="", maxDepth=4),
    ])

    def respond(packet):
        packets.append(packet)
        return next(moves)

    team(receiver, respond)
    run_team(db, 6)
    observations = [t["observation"] for t in state(desk, study)["turns"]]
    assert observations[2]["rows"][2]["stance"] == "支持"
    assert "相关" in observations[2]["rows"][2]["warning"]
    assert "edges" not in packets[3]["history"][-1]["observation"]["result"]["query"]
    assert observations[5]["facts"]["compatible"] == 1
    assert observations[5]["facts"]["excluded"] == 1
    assert observations[5]["rows"][0]["edges"] == ["E2.1", "E2.2"]


def test_python_findings_keep_the_two_original_values_with_the_group_and_row(desk, db, receiver, monkeypatch):
    from spur.research.inquiries import sandbox

    monkeypatch.setattr(sandbox, "run_container", lambda _: b'{"stdout":"x2 x999"}')
    study = new_study(desk)
    submit(desk, study, compare_order())
    packets = []
    actions = iter([
        delegate(), call("python", sources=["M1", "M2"], code="print('x2 x999')"),
        {"move": report("E1")["move"] | {"finding": "x2 两次读数不同。"}},
        {"move": conclude("E1")["move"] | {"summary": "x2 在甲表为关，在乙表为开。"}},
    ])

    def respond(packet):
        packets.append(packet)
        return next(actions)

    team(receiver, respond)
    run_team(db, 4)
    result = state(desk, study)
    assert result["state"] == "answered"
    assert result["turns"][-1]["references"] == [{"key": "x2", "source": "M1", "line": 3},
                                                {"key": "x2", "source": "M2", "line": 3}]
    for index in (2, 3):
        checked = packets[index]["sourceCheck"]
        assert len(checked) == 1
        assert checked[0]["key"] == "x2" and checked[0]["column"] == "状态"
        assert checked[0]["values"] == {"M1": "关", "M2": "开"}
    assert result["turns"][-1]["sourceCheck"] == checked


def test_when_assignment_stalls_the_lead_can_review_or_ask_somebody_else(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    read = call("read", source="M2", start=2, count=1)
    actions = iter([delegate(), read, read, read, conclude("E1")])
    prompts = []

    def respond(prompt):
        prompts.append(prompt)
        return next(actions)

    team(receiver, respond)
    run_team(db, 5)
    run = state(desk, study)
    assert run["state"] == "answered"
    assert run["turns"][3]["reason"] == "repeated query"
    assert prompts[3]["alreadyChecked"]["id"] == "E1"
    assert "小数" not in prompts[4]["team"] and "棱镜" in prompts[4]["team"]
    assert "E1" in prompts[4]["unaccepted"][0]["available"]
    assert sum(t["observation"] is not None for t in run["turns"]) == 1


def test_direct_inline_citation_to_an_observed_result_is_linked_with_the_report(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    actions = iter([
        delegate(), call("read", source="M2", start=2, count=1),
        call("read", source="M1", start=1, count=3), report("E1"),
        {"move": conclude("E2")["move"] | {"summary": "现场记录 E1 提到 R2 遇到检修。"}},
    ])
    prompts = []

    def respond(p):
        prompts.append(p)
        return next(actions)

    team(receiver, respond)
    run_team(db, 5)
    result = state(desk, study)
    assert result["state"] == "answered"
    assert result["turns"][-1]["answer"]["move"]["cites"] == ["E2", "E1"]
    assert prompts[-1]["quotedSources"][0]["source"] == "M2"
    assert "R2" in prompts[-1]["quotedSources"][0]["text"]


def test_bound_check_handles_qualifiers_and_keeps_distinct_units_or_negative_findings():
    import pytest

    from spur.research.inquiries.grounding import UnsupportedClaim, check_bounds

    observations = [{"facts": {"comparisons": [{"criterion": "至少 23", "satisfied": [23, 24], "outside": [22]}]}}]
    for claim in ("甲为 24，乙为 22，均满足每组至少 23 的标准。", "甲 23、乙 22；全部符合每天至少23件。"):
        with pytest.raises(UnsupportedClaim, match="contradicted bound"):
            check_bounds(claim, observations)
    for claim in ("甲 24，乙 22，并非均满足每批至少 23 件。", "甲为 23、乙为 24，均达到至少 23 件。另有工时 22。"):
        check_bounds(claim, observations)


def test_previous_answers_are_not_rewritten_when_a_new_check_finds_a_conflict(desk, db, receiver, monkeypatch):
    from spur.research.inquiries import team as decisions

    study = new_study(desk, goal="每批至少 23 件，同一批书是否都达标？")
    submit(desk, study, start_order())
    summary = "两批分别为 16、27 件，均满足每批至少 23 件的要求。"
    actions = iter([
        delegate(), call("sql", sources=["M1"], sql="SELECT 批次, CAST(现在 AS INT) AS 件数 FROM M1"),
        {"move": report("E1")["move"] | {"finding": "读数是 16、27。"}},
        {"move": conclude("E1")["move"] | {"summary": summary}},
    ])
    team(receiver, lambda _: next(actions))
    with monkeypatch.context() as patch:
        patch.setattr(decisions, "check_bounds", lambda *args: None)
        run_team(db, 4)
    result = state(desk, study)
    final = result["turns"][-1]
    assert result["state"] == "answered" and final["answer"]["move"]["summary"] == summary
    assert final["reviewFlags"] == [{"evidence": "E1", "criterion": "至少 23", "values": [16]}]
    assert not result["turns"][-2].get("reviewFlags")
    assert len(receiver.attempts) == 4


def test_quote_resolves_same_entity_pairs_only_within_complete_observed_lines(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(materials=[{
        "name": "运输.txt", "text": "店家推测货车带来延误\n店家记录货车准时抵达\n店家记录货车延误一天",
    }]))
    edge = {"source": "M1", "line": 1, "fromNode": "货车", "fromState": "抵达",
            "toNode": "店家", "toState": "记录", "relation": "准时", "stance": "支持", "condition": "当日"}
    actions = iter([
        {"plan": ["复核引用"], "move": delegate()["move"] | {"member": "拾文"}},
        call("read", source="M1", start=1, count=2),
        call("relations", edges=[edge | {"excerpt": "店家记录货车准时抵达"},
                                 edge | {"excerpt": "店家记录货车延误一天"},
                                 edge | {"excerpt": "店家记录货车提前到达"}]),
    ])
    team(receiver, lambda _: next(actions))
    run_team(db, 3)
    result = state(desk, study)["turns"][2]["observation"]
    assert not result.get("error")
    assert len(result["rows"]) == 1
    row, = result["rows"]
    assert row["line"] == 2 and row["requestedLine"] == 1 and row["quote"] == "店家记录货车准时抵达"
    assert row["basis"] == "E1"
    assert len(result["facts"]["rejected"]) == 2


def test_only_hide_a_full_read_when_its_complete_contents_are_still_visible(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(materials=order()["materials"][1:]))
    moves = iter([delegate(), call("read", source="M1", start=1, count=80), report("E1"), conclude("E1")])
    prompts = []

    def respond(packet):
        prompts.append(packet)
        return next(moves)

    team(receiver, respond)
    run_team(db, 4)
    assert state(desk, study)["state"] == "answered"
    assert "read" in prompts[1]["tools"]
    assert "read" not in prompts[2]["tools"] and "recall" not in prompts[2]["tools"]
    assert prompts[2]["materials"][0]["readIn"] == "E1"
    assert "search" in prompts[2]["tools"] and "python" in prompts[2]["tools"]
    assert "read" not in prompts[3]["tools"]


def test_clipped_or_partial_contents_do_not_hide_reading_or_recall(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(materials=[{"name": "值班记录.txt", "text": "多" * 1300 + "\nR2 遇到检修"}]))
    actions = iter([delegate(), call("read", source="M1", start=1, count=2), report("E1"), conclude("E1")])
    prompts = []

    def respond(packet):
        prompts.append(packet)
        return next(actions)

    team(receiver, respond)
    run_team(db, 4)
    assert state(desk, study)["state"] == "answered"
    assert {"read", "recall"} <= prompts[2]["tools"].keys()
    assert "readIn" not in prompts[2]["materials"][0]


def test_malformed_action_can_be_repaired_once_without_running_or_retaining_unvalidated_data(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    malformed = call("read", source="M2", start=2, count="secret")
    actions = iter([delegate(), malformed, call("read", source="M2", start=2, count=1),
                    report("E1"), conclude("E1")])
    packets = []

    def respond(packet):
        packets.append(packet)
        return next(actions)

    team(receiver, respond)
    run_team(db, 5)
    result = state(desk, study)
    assert result["state"] == "answered"
    turns = result["turns"]
    assert turns[1]["status"] == "revise" and turns[1]["reason"] == "invalid action"
    assert "secret" not in str(result) and "secret" not in str(packets)
    assert "格式" in packets[2]["feedback"] and packets[2]["actor"] == "data"
    assert [t["observation"]["id"] for t in turns if t["observation"]] == ["E1"]
    assert len(receiver.attempts) == 5 and all(t["requests"] == 1 for t in turns)


def test_persistent_malformed_member_actions_return_control_and_keep_prior_results(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    malformed = {"move": {"action": "report", "cites": ["E1"]}}
    actions = iter([delegate(), call("read", source="M2", start=2, count=1), malformed, malformed, conclude("E1")])
    team(receiver, lambda _: next(actions))
    run_team(db, 5)
    result = state(desk, study)
    assert result["state"] == "answered"
    assert [t["status"] for t in result["turns"]] == ["done", "done", "revise", "invalid", "done"]
    assert result["turns"][-1]["actor"] == "lead"


def test_different_measurements_can_explain_an_abstention_without_justifying_a_causal_claim():
    import pytest
    from spur.research.inquiries.grounding import UnsupportedClaim, verify_claim

    verify_claim("由于测量口径不一致，无法比较两次记录。", [], "")
    verify_claim("因指标不同，不能直接连接。", [], "")
    verify_claim("没有足够证据证明施工导致延误。", [], "")
    for claim in ("线路变更导致送达时间增加。", "同时出现证明两者有因果关系。",
                  "因为换了路线，送达变晚。", "发送变晚是因为路线不同。"):
        with pytest.raises(UnsupportedClaim, match="causal claim"):
            verify_claim(claim, [], "")


def test_distinguish_record_specific_classification_from_an_analysis_of_the_values(desk, db, receiver, monkeypatch):
    from spur.research.inquiries import sandbox

    monkeypatch.setattr(sandbox, "run_container", lambda _: b'{"stdout":"A21 A14 A08"}')
    study = new_study(desk)
    submit(desk, study, start_order(materials=[{
        "name": "值班.txt", "text": "分组 A21 和 A14\nA21 正常\nA14 维修\nA08 值守",
    }]))
    specific = """for row in files['M1'].splitlines():
    if 'A21' in row and '正常' in row: suggestion = '核对'
    elif 'A14' in row and '维修' in row: suggestion = '延后'
    elif 'A08' in row: suggestion = '照常'"""
    neutral = """for row in files['M1'].splitlines():
    if '维修' in row or row.split()[0] in ('A21', 'A14', 'A08'): print(row)
print('A21 A14 A08')"""
    moves = iter([delegate(), call("python", sources=["M1"], code=specific),
                  call("python", sources=["M1"], code=neutral),
                  {"move": report("E1", "E2")["move"] | {"finding": "需要复核。"}},
                  {"move": conclude("E1", "E2")["move"] | {"summary": "需要复核。"}}])
    prompts = []

    def respond(prompt):
        prompts.append(prompt)
        return next(moves)

    team(receiver, respond)
    run_team(db, 5)
    turns = state(desk, study)["turns"]
    flags = [{"evidence": "E1", "keys": ["A08", "A14", "A21"]}]
    assert turns[1]["codeChecks"] == turns[3]["codeChecks"] == turns[4]["codeChecks"] == flags
    assert "codeChecks" not in turns[2]
    assert prompts[2]["codeChecks"] == prompts[4]["codeChecks"] == flags
    assert "codeChecks" not in prompts[1]
    assert turns[1]["observation"]["query"]["code"] == specific


def test_stalled_lead_can_switch_to_a_different_tool_or_delegate_without_losing_the_study(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    query = call("retrieve", sources=["M2"], terms=["检修"])
    actions = iter([{"plan": ["复查值班记录"], **query}, query,
                    call("search", sources=["M2"], term="R2"), conclude("E1", "E2")])
    prompts = []

    def respond(packet):
        prompts.append(packet)
        return next(actions)

    team(receiver, respond)
    run_team(db, 4)
    assert state(desk, study)["state"] == "answered"
    assert "retrieve" in prompts[1]["tools"] and "retrieve" not in prompts[2]["tools"]
    assert "search" in prompts[2]["tools"] and "小数" in prompts[2]["team"]
    assert prompts[2]["alreadyChecked"]["id"] == "E1"
    assert "retrieve" in prompts[3]["tools"]
