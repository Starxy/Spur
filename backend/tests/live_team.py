"""Optional live study. Supply only the researcher's question and synthetic sources."""

import json

from spur.research.inquiries.worker import run_analysis_once

from .database import ROOT
from .test_inquiries import new_study, order, run_team, state, submit
from .test_research import desk, snapshot

EXAMPLE = ROOT.parent / "docs/examples/scikg"
TITLE = "分子调控网络构建"
QUESTION = (
    "现在适合批量建网吗？课题有两套独立的材料，编号之间没有对应关系。"
    "开发题 Q 的三份导出中，score 为 1 表示主答案可解析，0 表示不能解析。"
    "每组至少 44 道可解析的要求满足吗？主要比较分步组与示例组，哪些题的解析状态不同？"
    "原文窗口 W 独立用于判断方向和路径。哪些有对照的观察支持候选关系，能否连成路径？"
    "请保留出处、适用条件和证据不足的地方。"
)


def materials():
    files = [
        ("直接组.csv", "inputs/direct.csv"), ("示例组.csv", "inputs/examples.csv"),
        ("分步组.csv", "inputs/complete.csv"), ("开发题.csv", "development/items.csv"),
        ("原文窗口.txt", "inputs/evidence.txt"),
    ]
    return [{"name": name, "text": (EXAMPLE / path).read_text(encoding="utf-8")} for name, path in files]


def test_open_research_question_on_fresh_board(db, desk):
    study = new_study(desk, QUESTION, TITLE)
    assert not snapshot(desk, study)["cards"]
    body = order(consent="team_tools_v2", maxTurns=30, materials=materials())
    submit(desk, study, body)
    for _ in range(body["maxTurns"]):
        run_team(db, 1)
        result = state(desk, study)
        if result["turns"][-1].get("job", {}).get("state") == "queued":
            assert run_analysis_once(db)
            result = state(desk, study)
        done = [t for t in result["turns"] if t["status"] not in ("queued", "running")]
        if done:
            step = done[-1]
            print(json.dumps({k: step[k] for k in ("step", "actor", "status", "reason", "answer",
                                                   "requests", "operationId", "inputTokens", "outputTokens")} |
                             {"observation": {k: v for k, v in (step["observation"] or {}).items() if k != "image"}},
                             ensure_ascii=False), flush=True)
        if result["state"] != "running":
            break
    assert result["state"] in ("answered", "needs_input"), result["state"]
    assert any(t["observation"] and t["actor"] != "lead" for t in done)
    assert len(set(t["operationId"] for t in done)) == len(done)
    assert all(t["requests"] == 1 for t in done)
