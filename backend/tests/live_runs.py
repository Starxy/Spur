"""Explicit local-model rehearsal. No real inputs and no model calls in the default suite."""

import json
import time

from .service import command
from .support import BASE
from .test_research import desk, snapshot
from .test_runs import act, current, replacement, review, trial, work


def test_live_study_handoff(db, desk):
    act(desk, trial())
    work(db, 3)
    pending = current(desk)
    missing = pending["checks"][-1]
    assert missing["result"]["missing"] == ["Q48"]
    desk.headers["X-Spur-Study"] = "scikg"
    url = BASE + "/tasks/" + missing["taskId"]
    approval = {
        "revision": missing["revision"], "generation": missing["generation"],
        "first": 3, "last": 3, "logRev": missing["inputs"]["log"], "consent": "one_local_request",
    }
    response = desk.post(url + "/diagnosis", json=approval)
    assert response.status_code == 202, response.text
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        task = desk.get(url).json()
        if task["state"] == "Review" or task.get("diagnosisTrace", {}).get("status") in (
            "unknown", "invalid", "rejected", "withheld",
        ):
            break
        time.sleep(.4)
    assert task["state"] == "Review", task
    work(db)
    original = desk.get(url).json()
    judgment = original["report"]["judgment"]
    assert judgment["scope"]["lines"] == [3]
    print(json.dumps(judgment, ensure_ascii=False), flush=True)
    preview = replacement(pending)
    change = act(desk, preview)
    act(desk, preview | {"action": "confirm", "digest": change["digest"]})
    work(db)
    ready = current(desk)
    assert ready["summary"]["below"] == [2]
    act(desk, review(ready) | {"purpose": "prioritize"})
    for _ in range(5):
        process = command(db, "spur.worker", "--once", "--team-reviews", timeout=165)
        assert process.returncode == 0, process.stderr
        result = current(desk)
        done = [t for t in result["turns"] if t["status"] not in ("queued", "running")]
        if done:
            print(json.dumps(done[-1], ensure_ascii=False), flush=True)
        if result["state"] != "reviewing":
            break
    assert 3 <= len(result["turns"]) <= 5
    assert all(t["status"] == "done" and t["requests"] == 1 for t in result["turns"])
    assert result["turns"][-1]["answer"]["action"] == "finish"
    assert result["turns"][-1]["answer"]["focusId"] in {"Q06", "Q17", "Q29", "Q35", "Q45"}
    act(desk, {"action": "decide", "choice": "follow_up", "id": ready["id"], "version": 2})
    saved = current(desk)
    assert saved["state"] == "closed" and saved["decision"]["cardId"]
    assert len(snapshot(desk, "scikg")["reports"]) == 4
    assert desk.get(url).json() == original
    print(json.dumps(saved["decision"], ensure_ascii=False))
