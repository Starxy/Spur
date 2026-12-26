"""Explicit local model check. Never collected by the offline suite."""

import json
import time
from uuid import uuid4

from .test_research import ROOT, edit, open_desk, snapshot


def test_live_research_plan(db, monkeypatch, tmp_path):
    """Turn a small synthetic study into an actionable plan, then consult the assigned role."""
    monkeypatch.setenv("SPUR_ENV", "development")
    study = uuid4().hex
    with open_desk(db, tmp_path) as desk:
        def ask(**body):
            key = uuid4().hex
            url = f"{ROOT}/{study}/messages"
            message = {"id": key, "revision": snapshot(desk, study)["revision"], **body}
            assert desk.post(url, json=message).status_code == 202
            deadline = time.monotonic() + 150
            while time.monotonic() < deadline:
                turn = snapshot(desk, study)["messages"][-1]
                answer, = turn["answers"]
                if answer["status"] not in ("queued", "running"):
                    break
                time.sleep(0.5)
            print(json.dumps(answer, ensure_ascii=False))
            assert turn["id"] == key and answer["status"] == "done"
            assert answer["requests"] == 1 and answer["text"].strip()
            assert desk.post(url, json=message).status_code == 202
            assert snapshot(desk, study)["messages"][-1] == turn
            return key, answer

        edit(desk, {"type": "create", "title": "合成研究 · 批次差异",
                    "goal": "两批模拟观测的误差不同，如何区分样本选择和测量流程的影响？"}, study)
        key, plan = ask(agents=["lead"], mode="plan", text="请给两名团队成员分配研究设计和统计复核任务。")
        assert 1 <= len(plan["tasks"]) <= 4 and not snapshot(desk, study)["cards"]
        choices = [i for i, task in enumerate(plan["tasks"]) if task["owner"] != "human"]
        assert choices
        edit(desk, {"type": "adopt", "revision": 1, "message": key, "indices": choices[:1]}, study)
        card, = snapshot(desk, study)["cards"]
        assert card["source"] == key and card["owner"] == plan["tasks"][choices[0]]["owner"]
        _, answer = ask(agents=[card["owner"]], cardId=card["id"], text="请说明这一步的依据和交付要求。")
        assert answer["agentId"] == card["owner"]
    with open_desk(db, tmp_path) as desk:
        loaded = snapshot(desk, study)
        assert loaded["cards"] == [card] and loaded["messages"][-1]["answers"] == [answer]
