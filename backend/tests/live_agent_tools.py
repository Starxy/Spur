"""Opt-in container integration. The workbench calls a local model stand-in, then real Docker."""

import json

from .test_agent_loops import call, compare_order, delegate
from .test_chat_completions import chat_server
from .test_executor import receiver
from .test_inquiries import new_study, order, run_team, state, submit, team
from .test_research import desk, snapshot


def test_both_stop_decisions_share_one_budget_and_one_real_rule_execution(desk, db, chat_server):
    from spur.research.inquiries.worker import run_inquiry_once

    study = new_study(desk, "逐行检验库存是否低于最低数量。", "盘点")
    submit(desk, study, order(
        consent="team_goals_v3", modelBinding=snapshot(desk, study)["modelBinding"], calling="functions",
        materials=[{"name": "盘点.csv", "text": "序号,库存,最低\nS1,4,7\nS2,6,6\nS3,13,5"}],
        maxTurns=6, maxCalls=1, scopes={"lead": [], "data": ["test_rule"]}, deliverables=["table", "checked_rule"],
    ))
    check = {"checks": [{"id": "G1", "outcome": "A1", "reason": "有逐行输出和实际检验记录。", "cites": ["E1"]}]}
    script = [
        ("delegate", {"why": "需要实际运行。", "task": "核对每行库存。", "member": "小数"}),
        ("test_rule", {"why": "比较两列。", "sources": ["M1"], "key": "序号",
                       "code": "def transform(row): return int(row['库存']) < int(row['最低'])"}),
        ("report", {"finding": "已逐行比较库存和最低数量。", "limit": "限于本次盘点。", "cites": ["E1"]}),
        ("assess", check),
        ("answer", {"findings": [{"result": "逐行检验已完成，详见结果表。", "cites": ["E1"]}], "next": ""}),
        ("assess", check),
    ]
    for i, (action, args) in enumerate(script, 1):
        chat_server.reply["choices"][0].update(finish_reason="tool_calls", message={
            "role": "assistant", "content": None, "tool_calls": [{
                "type": "function", "id": f"fixture-{i}",
                "function": {"name": action, "arguments": json.dumps(args)},
            }],
        })
        assert run_inquiry_once(db)
        payload = json.loads(chat_server.posts[-1][2])
        menu = [t["function"]["name"] for t in payload["tools"]]
        assert action in menu
        if action == "assess":
            assert menu == ["assess"] and len(payload["messages"]) == 2
    run = state(desk, study)
    assert not run_inquiry_once(db)
    assert len(chat_server.posts) == sum(t["requests"] for t in run["turns"]) == run["maxTurns"] == 6
    assert run["state"] == "completed" and run["delivery"]["missing"] == []
    assert [t["answer"]["decision"]["result"] for t in run["turns"] if t.get("phase") == "review"] == [
        "handback", "completed",
    ]
    obs, = [t["observation"] for t in run["turns"] if t["observation"]]
    assert obs["facts"]["tested"] == 3 and [row["value"] for row in obs["rows"]] == [True, False, False]
    assert obs["outputs"]["逐条计算.csv"] and "private-example" not in str(run)


def test_an_analyst_executes_only_their_chosen_inputs_and_returns_a_figure(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, compare_order())
    code = """
import os, matplotlib.pyplot as plt
print(sorted(files), list(tables), os.getuid(), sorted(os.listdir("/sys/class/net")))
print("rows by file", len(pd.read_csv("M1")))
print("same selected input", open("files/M1", encoding="utf-8").read() == files["M1"])
assert not os.path.exists("files/M2")
print(tables['M1'].groupby('状态').size().to_dict())
save('按状态.csv', tables['M1'].groupby('状态').size().reset_index(name='n'))
plt.plot([3,2,1])
"""
    asks = iter([delegate(), call("python", sources=["M1"], code=code),
                 call("python", sources=["M2"], code="print(tables['M1'])"),
                 call("python", sources=["M2"], code="print(workspace['E1/按状态.csv'])")])
    team(receiver, lambda p: next(asks))
    run_team(db, 4)
    turns = state(desk, study)["turns"]
    obs = turns[1]["observation"]
    assert "['M1'] ['M1'] 65534 ['lo']" in obs["facts"]["stdout"], obs
    assert "'开': 3" in obs["facts"]["stdout"]
    assert "rows by file 5" in obs["facts"]["stdout"]
    assert "same selected input True" in obs["facts"]["stdout"]
    assert obs["image"].startswith("iVBOR")
    assert "KeyError" in turns[2]["observation"]["error"]
    assert "开,3" in turns[3]["observation"]["facts"]["stdout"]
    assert turns[3]["observation"]["workspaceInputs"] == ["E1/按状态.csv"]
    assert turns[-1]["actor"] == "data"


def test_background_python_runs_in_a_real_container_and_hands_off_a_downloadable_table(desk, db, receiver):
    from spur.research.inquiries.worker import run_analysis_once

    study = new_study(desk)
    submit(desk, study, compare_order())
    actions = iter([
        {"plan": ["样本分布"], "move": delegate()["move"] | {"member": "方差"}},
        call("analysis_job", sources=["M2"], code="save('样本.csv', tables['M2'].head(2)); print(len(tables['M2']))"),
    ])
    team(receiver, lambda _: next(actions))
    run_team(db, 2)
    assert state(desk, study)["turns"][-1]["job"]["state"] == "queued"
    assert run_analysis_once(db)
    result = state(desk, study)["turns"]
    assert result[1]["job"]["state"] == "done"
    assert "x3,开" in result[1]["observation"]["outputs"]["样本.csv"]
    assert result[1]["observation"]["facts"]["stdout"].strip() == "4"
    assert result[2]["actor"] == "stats"


def test_ordinary_workspace_files_create_new_versions_and_never_replace_the_original(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, compare_order())
    write = """
from pathlib import Path
Path("workspace/E1/摘要.txt").write_text("初稿", encoding="utf-8")
save("结果.csv", tables["M1"].head(1))
print(Path("workspace/结果.csv").read_text(encoding="utf-8"))
"""
    revise = """
from pathlib import Path
draft = Path("workspace/E2/摘要.txt")
assert draft.read_text(encoding="utf-8") == workspace["E2/摘要.txt"]
draft.write_text("复核", encoding="utf-8")
"""
    compare = """
from pathlib import Path
for version in ["E2", "E3"]:
    print(Path("workspace", version, "摘要.txt").read_text(encoding="utf-8"))
"""
    moves = iter([delegate(), call("read", source="M1", start=1, count=2),
                  *(call("python", sources=["M1"], code=code) for code in [write, revise, compare])])
    team(receiver, lambda _: next(moves))
    run_team(db, 5)
    turns = state(desk, study)["turns"]
    original, edited, latest = [s["observation"] for s in turns[2:5]]
    assert not original.get("error"), original
    assert original["outputs"]["摘要.txt"] == "初稿" and "结果.csv" in original["outputs"]
    assert edited["outputs"] == {"摘要.txt": "复核"}
    assert latest["facts"]["stdout"].strip() == "初稿\n复核"
    assert "outputs" not in latest


def test_first_analysis_can_write_to_its_own_version_and_use_workspace_relative_names(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, compare_order())
    code = """
tables['M1'].head(1).to_csv("workspace/E1/抽样.csv", index=False)
save("workspace/计数.txt", str(len(tables["M1"])))
save("E1/说明.txt", "抽样核对")
"""
    moves = iter([delegate(), call("python", sources=["M1"], code=code),
                  call("python", sources=["M2"], code="save('workspace/../其他.txt', '不可写')")])
    team(receiver, lambda _: next(moves))
    run_team(db, 3)
    first, second = [t["observation"] for t in state(desk, study)["turns"][1:3]]
    assert not first.get("error"), first.get("error")
    assert first["outputs"]["计数.txt"] == "5"
    assert first["outputs"]["说明.txt"] == "抽样核对"
    assert "抽样.csv" in first["outputs"]
    assert "简单文件名" in second["error"] and "outputs" not in second


def test_counterfactual_rule_separates_key_map_position_leak_and_content_in_real_containers(
    desk, db, receiver,
):
    study = new_study(desk)
    submit(desk, study, compare_order() | {"materials": [
        {"name": "书架.csv", "text": "馆藏号,位置\nB02,借出\nT78,归还\nP13,归还"},
    ]})
    rule = {"sources": ["M1"], "key": "馆藏号"}
    keyed = "def transform(row):\n    return row['馆藏号'][::-1] == '20B'"
    positional = "n = 0\ndef transform(row):\n    global n\n    n += 1\n    return n == 1"
    valid = "def transform(row):\n    return row['位置'] == '借出'"
    moves = iter([delegate(), *(call("test_rule", code=body, **rule) for body in (keyed, positional, valid))])
    team(receiver, lambda _: next(moves))
    run_team(db, 4)
    turns = state(desk, study)["turns"]
    by_id, by_order, content = [t["observation"] for t in turns[1:4]]
    for rejected, check in ((by_id, "renamed"), (by_order, "reordered")):
        assert rejected["facts"][check] > 0 and "error" in rejected
        assert rejected["provenance"]["kind"] == "error" and not rejected.get("outputs")
    assert content["facts"]["tested"] == 3
    assert content["facts"]["renamed"] == content["facts"]["reordered"] == 0
    assert content["provenance"]["kind"] == "tested"
    assert [r["value"] for r in content["rows"]] == [True, False, False]
    assert content["facts"]["distribution"][0]["groups"] == [
        {"value": "是", "count": 1}, {"value": "否", "count": 2}]
    assert "B02" in content["outputs"]["逐条计算.csv"]
    assert all(t["requests"] == 1 for t in turns[:4])
    assert turns[4]["status"] == "queued"


def test_a_symmetric_position_shortcut_cannot_pass_just_because_the_middle_row_stays_put(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, compare_order() | {"materials": [
        {"name": "书架.csv", "text": "馆藏号,位置\nB02,归还\nT78,借出\nP13,归还"},
    ]})
    code = "n = 0\ndef transform(row):\n    global n\n    n += 1\n    return n == 2"
    moves = iter([delegate(), call("test_rule", sources=["M1"], key="馆藏号", code=code)])
    team(receiver, lambda _: next(moves))
    run_team(db, 2)
    obs = state(desk, study)["turns"][1]["observation"]
    assert obs["facts"]["renamed"] == obs["facts"]["reordered"] == 0
    assert obs["facts"]["rotated"] == 2 and "distribution" not in obs["facts"]
    assert obs["facts"]["repeated"] == 0
    assert obs["error"] and not obs.get("outputs")


def test_observable_source_reads_are_distinguished_from_copied_data_and_explicit_figure_files(
    desk, db, receiver,
):
    study = new_study(desk)
    submit(desk, study, compare_order())
    copied = """rows=[{'id':'x1','状态':'开'}, {'id':'x2','状态':'关'}, {'id':'x3','状态':'开'}]
print(len(rows))
save('抄录.csv', pd.DataFrame(rows))
"""
    analyze = """import matplotlib.pyplot as plt
rows = tables.get('M1')
print(len(rows), len(files['M2']))
save('记录.csv', rows)
plt.plot([2,4,3])
plt.savefig('workspace/overview.png')
plt.close()
"""
    verify = """import io
from pathlib import Path
print(len(pd.read_csv("files/M2")),len(pd.read_csv(io.StringIO(workspace["E2/记录.csv"]))))
print(len(Path("M1").read_text(encoding="utf-8")))
"""
    moves = iter([delegate(), *(call("python", sources=["M1", "M2"], code=c) for c in (copied, analyze, verify))])
    team(receiver, lambda _: next(moves))
    run_team(db, 4)
    first, second, third = [s["observation"] for s in state(desk, study)["turns"][1:4]]
    assert first["facts"]["access"] == {"sources": [], "files": []}
    assert first["provenance"]["kind"] == "record_bound"
    assert second["facts"]["access"] == {"sources": ["M1", "M2"], "files": []}
    assert second["outputs"]["记录.csv"] and second["image"].startswith("iVBOR")
    assert second["provenance"]["kind"] == "exploratory"
    assert third["facts"]["access"] == {"sources": ["M1", "M2"], "files": ["E2/记录.csv"]}
    assert third["provenance"]["kind"] == "exploratory"
    assert third["provenance"]["parents"] == ["E2"]


def test_rule_using_a_fallback_for_an_absent_column_is_not_a_completed_check(desk, db, receiver):
    study = new_study(desk)
    submit(desk, study, compare_order() | {"materials": [
        {"name": "甲馆.csv", "text": "馆藏号,剩余\nB02,3\nT78,0"},
        {"name": "乙馆.csv", "text": "馆藏号,剩余,预约\nG3,2,1\nC6,0,1"},
    ], "deliverables": ["checked_rule"]})
    code = "def transform(row):\n    return int(row['剩余']) > int(row.get('预约', 0))"
    moves = iter([delegate(), call("test_rule", sources=["M1", "M2"], key="馆藏号", code=code)])
    team(receiver, lambda _: next(moves))
    run_team(db, 2)
    r = state(desk, study)
    obs = r["turns"][1]["observation"]
    assert obs["facts"]["tested"] == 4 and obs["facts"]["distinct"] == 2
    assert obs["facts"]["renamed"] == obs["facts"]["reordered"] == 0
    assert obs["provenance"]["kind"] == "inconclusive"
    assert "M1" in obs["facts"]["limit"] and "预约" in obs["facts"]["limit"]
    assert "M2" not in obs["facts"]["limit"] and obs["outputs"]["逐条计算.csv"]
    assert r["delivery"]["missing"] == ["checked_rule"]
