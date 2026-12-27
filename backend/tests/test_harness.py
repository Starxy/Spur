"""The same research contract applies outside any demonstration study."""
import json

import pytest

from .test_agent_loops import call, conclude, delegate, report, start_order
from .test_executor import receiver
from .test_inquiries import new_study, run_team, state, submit, team
from .test_research import desk, snapshot


def play(db, receiver, *moves):
    prompts = []
    replies = iter(moves)

    def respond(p):
        prompts.append(p)
        return next(replies)

    team(receiver, respond)
    run_team(db, len(moves))
    return prompts


def test_analyst_can_label_seen_passages_without_a_program_or_claiming_a_general_method(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    mark = {"source": "M2", "line": 2, "excerpt": "遇到检修", "label": "计划变动", "note": "时长未说明"}
    prompts = play(db, receiver,
        delegate(), call("read", source="M2", start=2, count=1),
        call("annotate", items=[mark | {"line": 3}]),
        call("annotate", items=[mark | {"excerpt": "晚点"}]),
        call("annotate", items=[mark]), report("E4"), conclude("E4"),
    )
    r = state(desk, study)
    assert r["state"] == "answered", r["turns"][-1]
    assert "annotate" not in prompts[1]["tools"] and "annotate" in prompts[2]["tools"]
    _, _, unseen, mismatch, marked, member, final = r["turns"]
    assert "未完整查阅" in unseen["observation"]["error"]
    assert "原文" in mismatch["observation"]["error"]
    obs = marked["observation"]
    assert obs["sources"] == ["M2"] and obs["rows"][0]["basis"] == "E1"
    assert obs["rows"][0]["quote"] == "R2 遇到检修"
    assert obs["rows"][0]["label"] == "计划变动" and "时长未说明" in obs["outputs"]["逐条标注.csv"]
    assert obs["provenance"]["kind"] == "annotation"
    assert obs["provenance"]["parents"] == ["E1"]
    assert member["references"] == final["references"] == [{"key": "R2", "source": "M2", "line": 2}]
    assert final["evidenceKinds"] == {"E4": "annotation"}
    assert prompts[5]["history"][-1]["observation"]["result"]["provenance"]["kind"] == "annotation"


def test_a_recalled_id_lookup_or_derived_file_is_never_upgraded_to_independent_measurement(
    desk, db, receiver, monkeypatch,
):
    from spur.research.inquiries import sandbox

    results = iter([{"stdout": "P11 P12 P13 97", "outputs": {"草稿.csv": "id,value\nP11,97"}},
                    {"stdout": "P11 97"}])
    monkeypatch.setattr(sandbox, "run_container", lambda _: json.dumps(next(results)).encode())
    study = new_study(desk)
    submit(desk, study, start_order(materials=[{"name": "馆藏.csv", "text": "id,status\nP11,in\nP12,out\nP13,in"}]))
    first = call("python", sources=["M1"], code='scores = {"P11":97,"P12":86,"P13":70}; print(scores)')
    follow = call("python", sources=["M1"], code='print(workspace["E1/草稿.csv"])')
    prompts = play(db, receiver, delegate(), first, follow,
        {"move": report("E2")["move"] | {"finding": "需要复核。"}},
        call("recall", evidence="E2"),
        {"move": conclude("E3")["move"] | {"summary": "这批馆藏的实测分数为 97。"}},
        {"move": {"action": "needs_input", "summary": "编号赋值需要另外核实。", "next": "请提供原始分数。", "cites": ["E3"]}},
    )
    r = state(desk, study)
    assert r["state"] == "needs_input"
    first, second, recalled = [t["observation"]["provenance"] for t in r["turns"] if t["observation"]]
    assert first["kind"] == second["kind"] == recalled["kind"] == "record_bound"
    assert second["parents"] == ["E1"] and recalled["parents"] == ["E2"]
    assert prompts[5]["history"][-1]["observation"]["result"]["provenance"]["kind"] == "record_bound"
    assert r["turns"][5]["reason"] == "unsupported number"
    assert r["turns"][5]["unverified"] == ["97"]


def test_model_labels_do_not_introduce_new_measured_values(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    mark = {"source": "M2", "line": 2, "excerpt": "遇到检修", "label": "延时 87 分钟", "note": "估计"}
    play(db, receiver,
         delegate(), call("read", source="M2", start=2, count=1), call("annotate", items=[mark]),
         {"move": report("E2")["move"] | {"finding": "检修历时 87 分钟。"}}, report("E2"), conclude("E2"))
    r = state(desk, study)
    assert r["state"] == "answered"
    assert r["turns"][3]["reason"] == "unsupported number"
    assert r["turns"][3]["unverified"] == ["87"]
    assert "87" in str(r["turns"][2]["observation"]["rows"])


def native(name, arguments, uid):
    return {"id": uid, "type": "function", "function": {"name": name, "arguments": arguments}}


def test_function_calls_round_trip_with_actual_arguments_tool_receipts_and_no_permission_leak(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(calling="functions", scopes={"data": ["search"]}))
    template = receiver.body
    replies = iter([
        native("delegate", {"plan": ["查值班簿"], "why": "需要原行。", "task": "哪些批次有检修记录？", "member": "小数"}, "a"),
        native("search", {"why": "确认原行。", "term": "检修", "sources": ["M2"]}, "b"),
        native("report", {"finding": "R2 遇到检修。", "limit": "影响未明。", "cites": ["E1"]}, "c"),
        native("answer", {"summary": "R2 遇到检修。", "next": "另核对耗时。", "cites": ["E1"]}, "d"),
    ])
    receiver.body = lambda _: template | {"message": {"role": "assistant", "content": "", "tool_calls": [next(replies)]}}
    run_team(db, 4)
    r = state(desk, study)
    assert r["state"] == "answered" and r["calling"] == "functions"
    assert [t["functionCall"]["id"] for t in r["turns"]] == ["a", "b", "c", "d"]
    assert r["turns"][1]["observation"]["rows"][0]["text"] == "R2 遇到检修"
    assert len(receiver.attempts) == 4
    bodies = [body for _, body in receiver.attempts]
    assert all("format" not in body and body["tools"] for body in bodies)
    functions = {t["function"]["name"]: t["function"] for t in bodies[1]["tools"]}
    assert "search" in functions and "python" not in functions and "delegate" not in functions
    assert "term" in functions["search"]["parameters"]["required"]
    assistant, result = bodies[2]["messages"][-2:]
    assert assistant["tool_calls"][0]["function"]["name"] == result["tool_name"] == "search"
    assert result["role"] == "tool" and result["tool_call_id"] == "b"
    assert "R2 遇到检修" in result["content"]
    assert all(t["requests"] == 1 for t in r["turns"])


def test_native_batch_or_unadvertised_tool_cannot_execute_under_a_single_action(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(calling="functions", scopes={"lead": ["read"]}))
    read = native("read", {"plan": ["核对原文"], "why": "看看原文。", "source": "M2", "start": 1, "count": 3}, "first")
    template = receiver.body
    receiver.body = template | {"message": {"role": "assistant", "content": "", "tool_calls": [read, read]}}
    run_team(db, 1)
    r = state(desk, study)
    assert not any(t["observation"] for t in r["turns"])
    assert len(receiver.attempts) == 1 and r["turns"][0]["status"] == "revise"
    forged = native("python", {"plan": ["查记录"], "sources": ["M1"], "code": "print(1)", "why": "核对"}, "forged")
    receiver.body = template | {"message": {"role": "assistant", "content": "", "tool_calls": [forged]}}
    run_team(db, 1)
    r = state(desk, study)
    assert r["state"] == "invalid" and not any(t["observation"] for t in r["turns"])
    assert "print(1)" not in str(r)


def test_context_keeps_read_coverage_and_refuses_to_turn_present_files_into_missing_inputs(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    read = {"plan": ["核实到馆情况"], **call("read", source="M2", start=1, count=3)}
    prompts = play(db, receiver, read, call("read", source="M1", start=2, count=1),
        {"move": conclude("E1")["move"] | {"summary": "M2 目前为空，请补交原始文件。"}},
        conclude("E1"))
    r = state(desk, study)
    assert r["state"] == "answered"
    m1, m2 = prompts[2]["materials"]
    assert "rows" not in m2 and m2["lines"] == 3
    assert m1["coverage"] == {"readLines": 1, "complete": False, "evidence": ["E2"]}
    assert m2["coverage"] == {"readLines": 3, "complete": True, "evidence": ["E1"]}
    assert r["turns"][2]["reason"] == "source conflict"
    assert "M2" in prompts[3]["feedback"] and "E1" in prompts[3]["feedback"]
    assert r["turns"][2]["unverified"] == ["M2"]


def test_coverage_does_not_claim_a_field_is_filled_or_an_unread_line_has_been_seen(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(materials=[{"name": "库存.csv", "text": "id,count\nR2,\nR3,3\n"}]))
    prompts = play(db, receiver,
        {"plan": ["复核库存"], **call("search", sources=["M1"], term="R2")},
        {"move": conclude("E1")["move"] | {"summary": "M1 中 R2 的 count 为空，无法判断库存。"}})
    assert state(desk, study)["state"] == "answered"
    assert prompts[1]["materials"][0]["coverage"]["readLines"] == 1


def test_skills_are_loaded_by_choice_without_becoming_evidence_or_granting_tools(desk, db, receiver):
    study = new_study(desk)
    catalog = snapshot(desk, study)["toolbox"]
    card = next(s for s in catalog["skills"] if s["name"] == "record-judgments")
    assert len(card["digest"]) == 64 and "body" not in card
    submit(desk, study, start_order(scopes={"data": ["read_skill", "read"]}))
    prompts = play(db, receiver, delegate(), call("read_skill", name=card["name"]),
                   report("E1"), call("read", source="M2", start=2, count=1), report("E2"), conclude("E2"))
    r = state(desk, study)
    assert r["state"] == "answered", r["turns"][-1]
    assert "record-judgments" in prompts[1]["skills"]
    assert "python" not in prompts[2]["tools"]
    first = r["turns"][1]["observation"]
    assert first["provenance"]["kind"] == "guidance"
    assert first["facts"]["digest"] == card["digest"]
    assert first["facts"]["instructions"] and first["facts"]["instructions"] not in str(prompts[1])
    assert first["facts"]["instructions"] in prompts[2]["history"][-1]["observation"]["result"]["facts"]["instructions"]
    assert "record-judgments" not in prompts[2].get("skills", {})
    assert r["turns"][2]["reason"] == "unknown evidence"
    assert r["turns"][-1]["evidenceKinds"] == {"E2": "source"}
    assert "E1" not in [i["id"] for i in prompts[5].get("index", [])]


def test_mcp_checks_declared_output_before_exposing_structured_tool_values(monkeypatch):
    from spur.research import extensions
    from .test_mcp_tools import IMAGE, SPEC

    spec = SPEC | {"outputSchema": {"type": "object", "properties": {
        "length": {"type": "integer", "minimum": 0}}, "required": ["length"], "additionalProperties": False}}
    tool = extensions.register(IMAGE, spec)

    def invoke(reply):
        results = iter([{"protocolVersion": extensions.VERSION, "capabilities": {"tools": {}}},
                        {"tools": [spec]}, reply])

        def fake(message):
            if "id" in message:
                return {"id": message["id"], "jsonrpc": "2.0", "result": next(results)}

        return extensions.session(fake, tool, {"text": "午间"})

    ok = {"content": [{"type": "text", "text": "two"}], "structuredContent": {"length": 2}}
    monkeypatch.setattr(extensions, "request", lambda *args: invoke(ok))
    facts = tool.run({"text": "午间"})["facts"]
    assert facts["structured"] == {"length": 2}
    assert facts["stdout"] == "two"
    for bad in ({"content": ok["content"]}, ok | {"structuredContent": {"length": "2"}},
                ok | {"structuredContent": {"length": -1}}, ok | {"isError": True}):
        with pytest.raises(ValueError):
            invoke(bad)
    with pytest.raises(ValueError):
        extensions.register(IMAGE, SPEC | {"outputSchema": {"$ref": "https://example.invalid"}})


def test_registered_cli_has_fixed_entry_arguments_json_only_and_the_same_per_member_grant(
    desk, db, receiver, monkeypatch, tmp_path,
):
    from io import BytesIO
    from spur.research import containers, extensions, toolbox
    from .test_research import edit
    from .test_mcp_tools import IMAGE

    schema = {"type": "object", "properties": {"values": {"type": "array", "items": {"type": "integer"},
                                                         "minItems": 1, "maxItems": 8}}, "required": ["values"]}
    spec = {"name": "record_count", "inputSchema": schema,
            "outputSchema": {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}}
    manifest = tmp_path / "cli.json"
    manifest.write_text(json.dumps([{"image": IMAGE, "argv": ["--json"], "tool": spec}]), encoding="utf8")
    tool, = extensions.load_cli(manifest).values()
    assert tool.id.startswith("cli_")
    assert tool.id != extensions.register(IMAGE, spec, argv=["--other"]).id
    for bad in ({"values": ["5"]}, {"values": [1], "argv": ["--other"]}, {"values": []}):
        with pytest.raises(ValueError):
            tool.validate(bad)
    monkeypatch.setitem(toolbox.EXTENSIONS, tool.id, tool)
    monkeypatch.setitem(toolbox.CATALOG, tool.id, toolbox.extension_entry(tool))
    observed = []

    class Sink(BytesIO):
        def close(self):
            if not self.closed:
                observed.append(json.loads(self.getvalue()))
            super().close()

    def run(image, args, exchange, *rest):
        assert image == IMAGE and args == ["--json"]
        return exchange(Sink(), BytesIO(b'{"n": 3}'))

    monkeypatch.setattr(containers, "run", run)
    study = new_study(desk)
    submit(desk, study, start_order(scopes={"data": [tool.id]}), 422)
    data = next(a for a in snapshot(desk, study)["agents"] if a["id"] == "data")
    edit(desk, {"type": "agent", "revision": 1, "agent": data | {"tools": [tool.id]}}, study)
    submit(desk, study, start_order(revision=2))
    play(db, receiver, delegate(), call(tool.id, arguments={"values": [2, 3, 8]}))
    obs = state(desk, study)["turns"][1]["observation"]
    assert observed == [{"values": [2, 3, 8]}] and not obs["sources"]
    assert obs["facts"]["structured"]["n"] == 3 and obs["facts"]["transport"] == "cli"
    assert obs["provenance"]["kind"] == "extension"
    assert tool.id not in toolbox.PRESETS["data"]


def test_turn_keeps_typed_evidence_and_comparison_scope_after_more_work(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(materials=[
        {"name": "旧.csv", "text": "批次,到达\nB15,上午\nC33,下午"},
        {"name": "新.csv", "text": "批次,到达\nC33,下午\nB15,下午"},
    ]))
    prompts = play(db, receiver, delegate(),
         call("align", left="M2", right="M1", key="批次", column="到达"),
         call("search", sources=["M1"], term="下午"),
         {"move": report("E1")["move"] | {"finding": "B15 到达时间有差异。"}},
         {"move": conclude("E1")["move"] | {"summary": "B15 到达时间有差异。"}})
    ledger = prompts[4]["evidenceIndex"]
    assert ledger["E1"]["kind"] == "measurement"
    assert ledger["E1"]["scope"] == {"left":"M2", "right":"M1", "key":"批次", "column":"到达"}
    assert ledger["E1"]["counts"] == {"相同": 1, "变化": 1}
    assert ledger["E2"]["kind"] == "source" and ledger["E2"]["sources"] == ["M1"]
    assert state(desk, study)["turns"][-1]["evidenceKinds"] == {"E1": "measurement"}


def test_own_visible_results_do_not_entice_another_lookup_but_unread_sources_stay_available(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    prompts = play(db, receiver,
        {"plan": ["核对各批次"], **call("read", source="M2", start=1, count=10)},
        call("search", sources=["M2"], term="未出现的词"),
        call("read", source="M1", start=1, count=10),
        call("read_skill", name="record-judgments"),
        call("search", sources=["M1", "M2"], term="遇到检修"),
        conclude("E1"),
    )
    assert state(desk, study)["state"] == "answered"
    assert "recall" not in prompts[2]["tools"]
    assert {"read", "search"} <= prompts[2]["tools"].keys()
    assert "read_skill" not in prompts[4]["tools"]
    assert not {"read", "search", "retrieve", "recall"} & prompts[5]["tools"].keys()
    assert {"delegate", "answer"} <= prompts[5]["actions"].keys()
    assert set(prompts[5]["progress"]["visibleSources"]) == {"M1", "M2"}
    assert prompts[5]["progress"]["noNewLines"] == ["E5"]
    assert any("检验逐条规则" in agent["tools"] for agent in prompts[5]["team"].values())


def test_context_hides_only_redundant_reads_and_not_the_other_analytical_tools(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(materials=[{"name": "日志.txt", "text": "封面\nR2 遇到检修\n正常"}]))
    prompts = play(db, receiver, delegate(),
        call("read", source="M1", start=1, count=1),
        call("read", source="M1", start=2, count=2),
        call("retrieve", sources=["M1"], terms=["检修"]),
        report("E2"), conclude("E2"))
    assert state(desk, study)["state"] == "answered"
    assert "read" in prompts[2]["tools"]
    assert "read" not in prompts[3]["tools"]
    assert "search" not in prompts[4]["tools"]
    assert {"python", "annotate", "test_rule"} <= prompts[4]["tools"].keys()
    assert "report" in prompts[4]["actions"] and "delegate" not in prompts[4]["actions"]
    assert prompts[4]["progress"]["noNewLines"] == ["E3"]
    assert "recall" in prompts[5]["tools"]  # Cross-actor review is still possible.


def test_a_repair_names_the_invalid_field_without_echoing_raw_values_or_undeclared_keys(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    malformed = call("read", source="M2", start=1, count="private-text", invented_private_key="secret")
    prompts = play(db, receiver, delegate(), malformed, call("read", source="M2", start=2, count=1),
                   report("E1"), conclude("E1"))
    r = state(desk, study)
    assert r["state"] == "answered"
    attempted = r["turns"][1]
    assert attempted["status"] == "revise" and attempted["observation"] is None
    assert "count" in prompts[2]["feedback"] and "整数" in prompts[2]["feedback"]
    assert "count" in str(attempted["fieldErrors"])
    for private in ("invented_private_key", "private-text", "secret"):
        assert private not in str(r) + str(prompts)


def test_a_repair_can_identify_missing_fields_in_a_control_move(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    prompts = play(db, receiver, delegate(), call("read", source="M2", start=2, count=1),
                   {"move": {"action": "report", "cites": ["E1"]}}, report("E1"), conclude("E1"))
    assert state(desk, study)["state"] == "answered"
    assert "finding" in prompts[3]["feedback"] and "limit" in prompts[3]["feedback"]


def test_committed_outputs_are_checked_from_executed_tools_not_an_agents_claim(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(deliverables=["table"]))
    fake = {"move": conclude("E1")["move"] | {"summary": "已做出记录表。"}}
    queries = [{"source": "M2", "line": 2, "excerpt": "遇到检修", "label": "检查", "note": "时长未明"}]
    prompts = play(db, receiver,
        {"plan": ["核实是否检修"], "deliverables": [], **call("read", source="M2", start=2, count=1)},
        fake, {"move": delegate()["move"]}, call("read", source="M2", start=2, count=1),
        call("annotate", items=queries), report("E3"), conclude("E1", "E3"))
    r = state(desk, study)
    assert r["state"] == "answered"
    assert prompts[1]["delivery"]["missing"] == ["table"]
    assert "answer" not in prompts[1]["actions"] and "partial" in prompts[1]["actions"]
    assert r["turns"][1]["reason"] == "missing deliverable" and "表格" in prompts[2]["feedback"]
    assert r["delivery"]["requested"] == ["table"]
    assert r["delivery"]["missing"] == []
    assert r["delivery"]["artifacts"] == [{"type": "table", "evidence": "E3", "file": "逐条标注.csv",
                                            "kind": "annotation", "rows": 1}]


def test_model_commitments_cannot_be_cleared_by_changing_the_plan_or_quoting_exploratory_code(
    desk, db, receiver, monkeypatch
):
    from spur.research.inquiries import sandbox
    study = new_study(desk)
    submit(desk, study, start_order(deliverables=["checked_rule", "table"]))
    monkeypatch.setattr(sandbox, "analyze", lambda *_a, **_kw: {
        "facts": {"stdout": "换号和倒序均通过"}, "outputs": {"运行.csv": "没有实际表格"},
        "rows": [], "omitted": 0,
    })
    prompts = play(db, receiver,
        delegate() | {"deliverables": ["checked_rule", "table"]},
        call("python", sources=["M1"], code="print('换号和倒序均通过')"),
        {"move": report("E1")["move"] | {"finding": "程序只打印了一行文字。"}},
        {"move": {"action": "partial", "summary": "只运行了探索程序。", "next": "还需检验并输出逐条结果。", "cites": ["E1"]}})
    r = state(desk, study)
    assert r["turns"][-1]["answer"]["move"]["action"] == "partial"
    assert r["delivery"]["planned"] == r["delivery"]["missing"] == ["checked_rule", "table"]
    assert r["delivery"]["artifacts"] == []
    assert prompts[1]["delivery"]["missing"] == ["checked_rule", "table"]
    assert "answer" not in prompts[-1]["actions"] and "partial" in prompts[-1]["actions"]


def test_position_numbers_are_not_measurements_but_source_lines_can_still_be_cited(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(materials=[{"name": "值班.txt", "text": "早班\n交接正常\n待补值班信息"}]))
    prompts = play(db, receiver,
        {"plan": ["核查说明"], **call("read", source="M1", start=1, count=3)},
        {"move": conclude("E1")["move"] | {"summary": "当天收到 2 起投诉。"}},
        {"move": conclude("E1")["move"] | {"summary": "第 2 行记载交接正常。"}})
    r = state(desk, study)
    assert r["state"] == "answered"
    assert r["turns"][1]["reason"] == "unsupported number" and "2" in prompts[2]["feedback"]


def test_a_frequency_must_match_its_source_column_and_value_not_any_number_in_the_prompt(desk, db, receiver):
    study = new_study(desk)
    alpha = {"name": "北馆.csv", "text": "批次,状态\nA,开\nB,开\nC,开\nD,关\nE,关"}
    beta = {"name": "南馆.csv", "text": "批次,状态\nA,开\nB,关\nC,关\nD,关\nE,关"}
    submit(desk, study, start_order(materials=[alpha, beta], focus="请比较两表状态。"))
    def answer(summary):
        return {"move": conclude("E1", "E2")["move"] | {"summary": summary}}
    prompts = play(db, receiver,
        {"plan": ["比较开馆批次"], **call("read", source="M1", start=1, count=6)},
        call("read", source="M2", start=1, count=6),
        answer("M1 状态=开 有 4 条，M2 状态=开 有 3 条。"),
        answer("M1 状态=开 有 3 条，M2 状态=开 有 1 条。"))
    r = state(desk, study)
    assert r["state"] == "answered", r["turns"][-1]
    assert r["turns"][2]["reason"] == "count conflict"
    assert "M1" in prompts[3]["feedback"] and "3" in prompts[3]["feedback"]
    assert prompts[2]["evidenceIndex"]["E1"]["distribution"][0]["column"] == "状态"
    assert r["turns"][-1]["distributions"][1]["source"] == "M2"
    assert r["turns"][-1]["distributions"][1]["groups"][0] == {"value": "开", "count": 1}


def test_partial_reads_cannot_reveal_unread_categories_or_counts(desk, db, receiver):
    study = new_study(desk)
    materials = [{"name": "设备.csv", "text": "批次,状态\nA,开\nB,开\nC,开\nD,隐藏状态"}]
    submit(desk, study, start_order(materials=materials))
    prompts = play(db, receiver,
        {"plan": ["核实字段"], **call("read", source="M1", start=1, count=3)},
        {"move": conclude("E1")["move"] | {"summary": "所读批次均为开。"}})
    r = state(desk, study)
    assert r["state"] == "answered"
    assert "隐藏状态" not in str(prompts) + str(r["turns"])
    assert "distribution" not in prompts[1]["evidenceIndex"]["E1"]


def test_a_model_plan_does_not_turn_optional_additions_into_user_requirements(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    prompts = play(db, receiver, {"plan": ["核实检修"], "deliverables": ["plot"],
                                  **call("read", source="M2", start=2, count=1)}, conclude("E1"))
    r = state(desk, study)
    assert r["state"] == "answered"
    assert "answer" in prompts[1]["actions"]
    assert r["delivery"]["unproduced"] == ["plot"] and r["delivery"]["missing"] == []
    assert r["delivery"]["requested"] == []
    assert "python" not in r["scopes"]["lead"]


def test_provider_binding_is_visible_and_a_different_revision_cannot_finish_a_pending_order(
    desk, db, monkeypatch
):
    from spur.diagnosis.executor import Receipt
    from spur.research.inquiries import calling

    class AlternateProvider:
        revision = "a" * 64

        def __init__(self):
            self.events = []

        def binding(self):
            return {"provider": "fixture", "model": "independent", "digest": self.revision}

        def ready(self):
            return True

        def request(self, operation, turn):
            self.events.append((operation, turn))
            reply = {"plan": ["核对原行"], **call("read", source="M2", start=2, count=1)}
            return Receipt(operation, "completed", 1, {"private": "not-public"}, json.dumps(reply))

    provider = AlternateProvider()
    monkeypatch.setattr(calling, "active", lambda: provider)
    study = new_study(desk)
    submit(desk, study, start_order())
    run_team(db, 1)
    r = state(desk, study)
    assert r["provider"] == "fixture" and r["model"] == "independent"
    assert r["modelDigest"] == "a" * 64 and "not-public" not in str(r)
    op, turn = provider.events[0]
    assert op == r["turns"][0]["operationId"] and turn.calling == "structured"
    provider.revision = "b" * 64
    run_team(db, 1)
    assert state(desk, study)["state"] == "withheld"
    assert len(provider.events) == 1


def test_trace_exposes_reproducible_fingerprints_without_publishing_provider_payloads(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    play(db, receiver, {"plan": ["核对原行"], **call("read", source="M2", start=2, count=1)}, conclude("E1"))
    run = state(desk, study)
    assert run["modelDigest"]
    for step in run["turns"]:
        trace = step["trace"]
        assert set(trace) == {"requestSha256", "responseSha256", "recordHash"}
        assert all(len(value) == 64 for value in trace.values())


def test_offline_inspector_compares_inputs_and_flags_an_edited_result_without_executing_it(
    desk, db, receiver, tmp_path
):
    from subprocess import run
    from sys import executable
    from .database import ROOT

    study = new_study(desk)
    submit(desk, study, start_order())
    play(db, receiver, {"plan": ["核对检修"], **call("read", source="M2", start=2, count=1)}, conclude("E1"))
    record = state(desk, study)
    original, edited = tmp_path / "原始.json", tmp_path / "改动.json"
    original.write_text(json.dumps(record), encoding="utf-8")
    command = [executable, str(ROOT / "scripts/review_inquiries.py"), str(original)]
    result = run(command, encoding="utf-8", capture_output=True)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)[0]
    assert data["verifiedSteps"] == data["requests"] == 2 and data["calls"] == {"read": 1}
    assert data["changed"] == [] and "R2 遇到检修" not in result.stdout
    record["calling"] = "functions"
    record["turns"][0]["observation"]["rows"][0]["text"] = "已被修改"
    edited.write_text(json.dumps(record), encoding="utf-8")
    result = run([*command, str(edited)], encoding="utf-8", capture_output=True)
    assert result.returncode == 1, result.stderr
    first, second = json.loads(result.stdout)
    assert first["problems"] == []
    assert second["changed"] == ["calling"]
    assert second["problems"] == [{"step": 1, "reason": "record mismatch"}]


def test_a_confirmed_length_stop_can_be_repaired_but_never_executes_the_truncated_call(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(calling="functions"))
    template = receiver.body
    native_call = native("read", {"plan": ["读原文"], "why": "核对", "source":"M2", "start":2, "count":1}, "x")
    receiver.body = template | {"done_reason": "length", "message": {
        "role": "assistant", "content": "unfinished-private", "tool_calls": [native_call],
    }}
    run_team(db, 1)
    r = state(desk, study)
    assert r["state"] == "running"
    assert r["turns"][0]["reason"] == "output limit" and r["turns"][0]["observation"] is None
    receiver.body = template | {"message": {"role": "assistant", "content": "", "tool_calls": [native_call]}}
    run_team(db, 1)
    r = state(desk, study)
    assert r["turns"][1]["observation"]["id"] == "E1"
    assert "unfinished-private" not in str(r) + str(receiver.attempts)
    assert "长度" in json.loads(receiver.attempts[1][1]["messages"][1]["content"])["feedback"]


def test_missing_input_access_does_not_prove_a_measurement_even_if_the_program_prints_one(
    desk, db, receiver, monkeypatch
):
    from spur.research.inquiries import sandbox

    monkeypatch.setattr(sandbox, "run_container", lambda _: b'{"stdout":"87","access":{"sources":[],"files":[]}}')
    study = new_study(desk)
    submit(desk, study, start_order())
    prompts = play(db, receiver, delegate(), call("python", sources=["M1"], code="print(87)"),
                   {"move": report("E1")["move"] | {"finding":"记录数是 87。"}},
                   call("read", source="M2", start=2, count=1), report("E2"), conclude("E2"))
    run = state(desk, study)
    assert run["state"] == "answered"
    assert run["turns"][1]["observation"]["provenance"]["kind"] == "unlinked"
    assert run["turns"][2]["reason"] == "unsupported number"
    assert "M1" in prompts[2]["history"][-1]["observation"]["result"]["facts"]["inputNote"]


def test_worker_receives_only_reviewed_model_and_tool_configuration_with_its_database(tmp_path, monkeypatch):
    from runpy import run_path
    from .database import ROOT

    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    launcher = run_path(str(ROOT / "scripts/workbench.py"))
    monkeypatch.chdir(tmp_path)
    for key in ("SPUR_MCP_CATALOG", "SPUR_CLI_CATALOG", "SPUR_SKILLS_DIR"):
        monkeypatch.setenv(key, "internal")
    monkeypatch.setenv("SPUR_ANALYSIS_IMAGE", "sha256:" + "a" * 64)
    monkeypatch.setenv("SPUR_DATABASE_URL", "outside")
    monkeypatch.setenv("SPUR_MODEL_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("SPUR_MODEL_NAME", "simulated")
    monkeypatch.setenv("SPUR_MODEL_API_KEY", "worker-only-sample")
    monkeypatch.setenv("SPUR_UNRELATED", "ignored")
    base = {"SPUR_DATABASE_URL": "isolated", "SPUR_ENV": "development"}
    result = launcher["worker_environment"](base)
    assert all(result[k] == str(tmp_path / "internal") for k in (
        "SPUR_MCP_CATALOG", "SPUR_CLI_CATALOG", "SPUR_SKILLS_DIR"))
    assert result["SPUR_ANALYSIS_IMAGE"] == "sha256:" + "a" * 64
    assert result["SPUR_MODEL_NAME"] == "simulated" and result["SPUR_MODEL_PROVIDER"] == "ollama"
    assert result["SPUR_MODEL_BASE_URL"] == "https://example.invalid/v1"
    assert result["SPUR_MODEL_API_KEY"] == "worker-only-sample"
    assert result["SPUR_DATABASE_URL"] == "isolated" and "SPUR_UNRELATED" not in result
    assert base == {"SPUR_DATABASE_URL": "isolated", "SPUR_ENV": "development"}


def test_each_finding_must_be_supported_by_its_own_citations(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    conclusions = [
        {"result": "R2 上架用了 27 分钟。", "cites": ["E1"]},
        {"result": "R2 当天遇到检修。", "cites": ["E2"]},
    ]
    # The number is present in the union of all cited observations, but not in the log.
    wrong = [conclusions[0] | {"cites": ["E2"]}, conclusions[1] | {"cites": ["E1"]}]
    prompts = play(db, receiver,
        {"plan": ["查耗时", "查当班记录"], **call("read", source="M1", start=1, count=3)},
        call("read", source="M2", start=1, count=3),
        {"move": {"action": "answer", "findings": wrong, "next": ""}},
        {"move": {"action": "answer", "findings": conclusions, "next": ""}},
    )
    r = state(desk, study)
    assert r["state"] == "answered" and r["turns"][2]["reason"] == "unsupported number"
    assert "27" in prompts[-1]["feedback"] and "第 1 项" in prompts[-1]["feedback"]
    move = r["turns"][-1]["answer"]["move"]
    assert move["findings"] == conclusions
    assert move["summary"].splitlines() == [f["result"] for f in conclusions]
    assert move["cites"] == ["E1", "E2"]
    variants = receiver.attempts[-1][1]["format"]["properties"]["move"]["anyOf"]
    answer = next(s for s in variants if "findings" in s["properties"])
    assert "findings" in answer["required"]
    assert set(answer["properties"]["findings"]["items"]["properties"]["cites"]["items"]["enum"]) == {"E1", "E2"}


def test_functions_and_structured_answers_share_the_evidence_contract(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(calling="functions"))
    template = receiver.body
    finding = {"result": "R2 遇到检修。", "cites": ["E1"]}
    replies = iter([
        native("read", {"plan": ["查看记录"], "why": "查原文。", "source": "M2", "start": 2, "count": 1}, "a"),
        native("answer", {"findings": [finding | {"cites": ["E9"]}], "next": ""}, "b"),
        native("answer", {"findings": [finding], "next": ""}, "c"),
    ])
    receiver.body = lambda _: template | {"message": {"role": "assistant", "content": "", "tool_calls": [next(replies)]}}
    run_team(db, 3)
    r = state(desk, study)
    assert r["state"] == "answered" and r["turns"][1]["reason"] == "unknown evidence"
    assert r["turns"][2]["answer"]["move"]["findings"] == [finding]
    functions = {t["function"]["name"]: t["function"] for t in receiver.attempts[-1][1]["tools"]}
    assert set(functions["answer"]["parameters"]["required"]) == {"findings", "next"}
    assert "summary" in functions["needs_input"]["parameters"]["properties"]


def test_no_identical_handback_without_new_work_and_eligible_producers_follow_roles(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(deliverables=["checked_rule"], scopes={"data": ["read"]}))
    prompts = play(db, receiver,
        delegate(), call("read", source="M2", start=2, count=1), report("E1"),
        {"move": delegate()["move"] | {"why": "重复上次请求。"}},
        {"move": {"action": "partial", "summary": "R2 遇到检修。", "cites": ["E1"], "next": "还要检验规则。"}},
    )
    r = state(desk, study)
    assert r["state"] == "answered"
    assert r["turns"][3]["reason"] == "repeated assignment"
    assert "同一成员" in prompts[4]["feedback"] and prompts[4]["history"][-1]["move"]["action"] == "report"
    eligible = prompts[0]["producers"]["checked_rule"]
    assert eligible == {next(a["name"] for a in r["members"] if a["id"] == "stats"): ["test_rule"]}
    assert "producers" not in prompts[1]  # Don't expand the assignee's permissions or roster.


def test_fresh_observations_allow_the_same_member_to_revisit_a_question(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    play(db, receiver, delegate(), call("read", source="M2", start=2, count=1), report("E1"),
         call("read", source="M1", start=1, count=3), {"move": delegate()["move"]},
         call("recall", evidence="E2"), report("E1", "E3"), conclude("E1", "E3"))
    assert state(desk, study)["state"] == "answered"


def test_a_query_without_an_input_table_does_not_establish_a_measurement(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    fake = call("sql", sources=["M1"], sql="SELECT 906 AS elapsed")
    play(db, receiver, delegate(), fake,
        {"move": report("E1")["move"] | {"finding": "上架耗时 906。"}},
        {"move": report("E1")["move"] | {"finding": "未读取输入表。"}},
        call("read", source="M2", start=2, count=1), conclude("E2"))
    r = state(desk, study)
    assert r["state"] == "answered"
    assert r["turns"][1]["observation"]["provenance"]["kind"] == "unlinked"
    assert r["turns"][2]["reason"] == "unsupported number"


def test_numbered_markdown_and_source_locators_are_not_new_measurements(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(materials=[
        {"name": "记录.txt", "text": "记录摘要\nP5 当天到货\nP7 包装破损\nP9 没有新消息"},
    ]))
    findings = [{"result": "1. P5 (M1, L2) 当天到货。\n2. P7 （L3）包装破损。\n3. P9 [M1:L4] 没有新消息。",
                 "cites": ["E1"]}]
    play(db, receiver, {"plan": ["核对原行"], **call("read", source="M1", start=1, count=4)},
         {"move": {"action": "answer", "findings": findings, "next": ""}})
    r = state(desk, study)
    assert r["state"] == "answered" and r["turns"][1]["answer"]["move"]["findings"] == findings


def test_locators_must_belong_to_cited_complete_passages_and_do_not_license_arithmetic(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    def answer(result):
        return {"move": {"action": "answer", "findings": [{"result": result, "cites": ["E1"]}], "next": ""}}
    play(db, receiver,
        {"plan": ["核对值班簿"], **call("read", source="M2", start=2, count=1)},
        answer("R2 [M1:L2] 遇到检修。"),
        answer("1. R2 (M2, L2) 遇到检修。\n2. 实测时间为 2 分钟。"),
        answer("R2 (M2, L2) 遇到检修。"))
    r = state(desk, study)
    assert r["state"] == "answered"
    assert r["turns"][1]["reason"] == "unknown location"
    assert r["turns"][2]["reason"] == "unsupported number" and r["turns"][2]["unverified"] == ["2"]


def test_comparing_real_numbers_in_the_wrong_direction_is_not_a_valid_finding(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    def answer(result):
        return {"move": {"action": "answer", "findings": [{"result": result, "cites": ["E1"]}], "next": ""}}
    prompts = play(db, receiver,
        {"plan": ["核对时间"], **call("read", source="M1", start=1, count=3)},
        answer("R2 更快了（27 ≤ 22）。"), answer("R2 用时增加（27 > 22）。"))
    r = state(desk, study)
    assert r["state"] == "answered" and r["turns"][1]["reason"] == "false comparison"
    assert "27 ≤ 22" in prompts[-1]["feedback"]


def test_unavailable_is_not_the_same_as_an_unexamined_document_or_an_unknown_effect(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    prompts = play(db, receiver,
        {"plan": ["检查到货时间"], **call("read", source="M1", start=1, count=3)},
        {"move": conclude("E1")["move"] | {"summary": "因 M2 缺失，目前不作评估。"}},
        {"move": conclude("E1")["move"] | {"summary": "M2 尚未查阅。因未核对现场记录，暂时不作归因。"}})
    r = state(desk, study)
    assert r["state"] == "answered" and r["turns"][1]["reason"] == "source conflict"
    assert "M2" in prompts[-1]["feedback"]
    assert r["turns"][-1]["causalityReview"] is True


def test_a_strong_causal_assertion_still_needs_repair_and_numeric_claims_cannot_use_a_list_prefix(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    play(db, receiver, {"plan": ["核对值班簿"], **call("read", source="M2", start=2, count=1)},
         {"move": conclude("E1")["move"] | {"summary": "检修导致了延误。"}},
         {"move": conclude("E1")["move"] | {"summary": "行号 2 只记有检修，影响不明。"}})
    r = state(desk, study)
    assert r["state"] == "answered" and r["turns"][1]["reason"] == "causal claim"


def test_presets_enable_direct_read_only_cross_checks_without_granting_code_execution(desk):
    study = new_study(desk)
    submit(desk, study, start_order())
    scopes = state(desk, study)["scopes"]
    assert {"align", "sql", "annotate"} <= set(scopes["lead"])
    assert not {"analysis_job", "python", "test_rule"}.intersection(scopes["lead"])


def test_bound_comparisons_survive_trimming_and_stay_separate_from_an_agents_interpretation(desk, db, receiver):
    study = new_study(desk)
    files = [{"name": "一楼.csv", "text": "编号,情况\nA,到\nB,到\nC,到\nD,到\nE,缺"},
             {"name": "二楼.csv", "text": "编号,情况\nA,到\nB,缺\nC,到\nD,缺\nE,到"}]
    submit(desk, study, start_order(materials=files, focus="每层到勤人数是否至少 4 人？"))
    prompts = play(db, receiver,
        {"plan": ["核对出勤"], **call("read", source="M1", start=1, count=6)},
        call("read", source="M2", start=1, count=6),
        {"move": conclude("E1", "E2")["move"] | {"summary": "实到人数分别为 4 和 3。均达到至少 4 人的要求。"}},
        {"move": conclude("E1", "E2")["move"] | {"summary": "一楼有 4 人，二楼有 3 人。只有一楼达标。"}})
    r = state(desk, study)
    assert r["state"] == "answered" and r["turns"][2]["reason"] == "contradicted bound"
    assert prompts[2]["evidenceIndex"]["E1"]["comparisons"][0]["satisfied"] == [4]
    assert r["turns"][3]["valueChecks"] == [
        {"criterion": "至少 4", "satisfied": [4], "outside": [3], "evidence": ["E1","E2"]}]


def test_a_false_comparison_check_does_not_evaluate_questions_negative_examples_or_parts_of_arithmetic():
    from spur.research.inquiries.grounding import check_comparisons, UnsupportedClaim
    for statement in ("3 / 4 < 2", "8 + 6 = 14", "1.25 >= 1", "2 ≥ 2", "反例 9 < 5 不成立", "假如 2 > 3 呢？"):
        check_comparisons(statement)
    for statement in ("2 > 3", "3.72 ≤ -12", "12.1 = 12.2"):
        with pytest.raises(UnsupportedClaim, match="false comparison"):
            check_comparisons(statement)


def test_column_profiles_are_scope_limited_even_when_recalled_or_historically_tagged(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    prompts = play(db, receiver,
        {"plan": ["确认列概况"], **call("inspect", sources=["M1"])},
        {"move": {"action": "answer", "findings": [{"result": "计时表有 2 行。", "cites": ["E1"]}], "next": ""}})
    r = state(desk, study)
    assert r["state"] == "answered" and r["turns"][1]["profileOnly"]
    assert r["turns"][0]["observation"]["provenance"]["kind"] == "profile"
    assert prompts[1]["evidenceIndex"]["E1"]["kind"] == "profile"
    assert "逐行" in prompts[1]["history"][-1]["observation"]["result"]["facts"]["scope"]


def test_partial_research_does_not_require_a_file_to_be_missing(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    prompts = play(db, receiver,
        {"plan": ["确认现有记录"], **call("read", source="M2", start=2, count=1)},
        {"move": {"action": "partial", "findings": [{"result": "R2 遇到检修。", "cites": ["E1"]}],
                  "next": "仍需核对两批实际耗时。"}})
    r = state(desk, study)
    assert "partial" in prompts[1]["actions"]
    assert not r["delivery"]["missing"] and r["turns"][-1]["answer"]["move"]["action"] == "partial"


def test_only_the_individually_checked_portion_of_a_terminal_failure_is_available_for_review(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    item = {"result": "R2 遇到检修。", "cites": ["E1"]}
    wrong = {"result": "所以延误了 739 分钟。", "cites": ["E1"]}
    move = {"move": {"action": "answer", "findings": [wrong, item], "next": "不应采纳的建议。"}}
    prompts = play(db, receiver,
        {"plan": ["读日志"], **call("read", source="M2", start=2, count=1)}, move, move)
    r = state(desk, study)
    assert r["state"] == "invalid" and r["turns"][-1]["answer"] is None
    assert "draftFindings" not in r["turns"][1]
    assert "所以延误" not in str(r) and "不应采纳" not in str(r)
    assert "draftFindings" not in str(prompts)
    assert r["turns"][-1]["draftFindings"] == [item]


def test_repeating_a_finding_does_not_complete_a_report_or_return_copies_as_drafts(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    first = {"result": "R2 遇到检修。", "cites": ["E1", "E2"]}
    duplicate = {"result": " R2 遇到检修。 ", "cites": ["E2", "E1"]}
    missed = {"move": {"action": "answer", "findings": [first, duplicate], "next": ""}}
    prompts = play(db, receiver,
        {"plan": ["核对记录"], **call("read", source="M2", start=2, count=1)},
        call("read", source="M1", start=1, count=3), missed, missed)
    r = state(desk, study)
    assert r["state"] == "invalid" and r["turns"][2]["reason"] == "repeated finding"
    assert "第 1 项" in prompts[-1]["feedback"] and "第 2 项" in prompts[-1]["feedback"]
    assert r["turns"][-1]["answer"] is None
    assert not r["turns"][-1].get("draftFindings")


def test_repeated_finding_is_repairable_and_identical_text_with_different_sources_is_allowed(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order())
    a = {"result": "包含记录 R2。", "cites": ["E1"]}
    b = {"result": "包含记录 R2。", "cites": ["E2"]}
    def answer(items):
        return {"move": {"action": "answer", "findings": items, "next": ""}}
    play(db, receiver, {"plan": ["检查跨表编号"], **call("read", source="M2", start=2, count=1)},
        call("read", source="M1", start=1, count=3), answer([a, a]), answer([a, b]))
    r = state(desk, study)
    assert r["state"] == "answered" and r["turns"][2]["reason"] == "repeated finding"
    assert r["turns"][-1]["answer"]["move"]["findings"] == [a, b]


def test_line_labels_with_or_without_a_space_still_require_the_right_source_and_do_not_support_counts(
    desk, db, receiver,
):
    study = new_study(desk)
    submit(desk, study, start_order())
    def answer(result):
        return {"move": {"action": "answer", "findings": [{"result": result, "cites": ["E1"]}], "next": ""}}
    play(db, receiver, {"plan": ["核对记录"], **call("read", source="M2", start=2, count=1)},
        answer("- 行3：R2 遇到检修。"),
        answer("- 行2：R2 遇到检修，延迟运行2小时。"),
        answer("- 行2：R2 遇到检修。"))
    r = state(desk, study)
    assert r["turns"][1]["reason"] == "unknown location"
    assert r["turns"][2]["reason"] == "unsupported number" and r["turns"][2]["unverified"] == ["2"]
    assert r["state"] == "answered"


def test_revision_identifies_only_the_cited_query_and_shows_how_to_distinguish_sql_results(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, start_order(materials=[{"name": "馆藏.csv", "text": "批次,册数\nA,42\nB,37"}]))
    def answer(ref):
        return {"move": {"action": "answer", "findings": [{"result": "合计 79 册。", "cites": [ref]}], "next": ""}}
    prompts = play(db, receiver,
        {"plan": ["核对馆藏"], **call("sql", sources=["M1"], sql="SELECT sum(册数) AS 合计 FROM M1")},
        call("sql", sources=["M1"], sql="SELECT 批次, 册数 FROM M1"), answer("E2"), answer("E1"))
    r = state(desk, study)
    assert r["state"] == "answered" and r["turns"][2]["reason"] == "unsupported number"
    repair = prompts[3]
    assert "第 1 项" in repair["feedback"] and "引用 E2" in repair["feedback"]
    assert repair["evidenceIndex"]["E1"]["resultColumns"] == [["合计"]]
    assert repair["evidenceIndex"]["E2"]["resultColumns"] == [["批次", "册数"]]
    assert r["turns"][-1]["answer"]["move"]["cites"] == ["E1"]
