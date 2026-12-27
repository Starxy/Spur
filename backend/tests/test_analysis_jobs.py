"""Slow analysis is queued after the model receipt. It never needs a second inference."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from sqlalchemy import text

from spur.research.inquiries import sandbox, worker

from .test_agent_loops import call, conclude, delegate, report, start_order
from .test_executor import receiver
from .test_inquiries import new_study, run_team, state, submit, team
from .test_research import desk


def queued(desk, db, receiver):
    study = new_study(desk)
    body = start_order()
    submit(desk, study, body)
    answers = iter([
        {"plan": ["用时分布"], "move": delegate()["move"] | {"member": "方差"}},
        call("analysis_job", sources=["M1"], code="print(27)"),
        {"move": report("E1")["move"] | {"finding": "读数为 27。"}},
        {"move": conclude("E1")["move"] | {"summary": "读数为 27。"}},
    ])
    team(receiver, lambda _: next(answers))
    run_team(db, 2)
    step = state(desk, study)["turns"][-1]
    assert step["status"] == "running" and step["job"]["state"] == "queued"
    assert step["job"]["code"] == "print(27)" and step["requests"] == 1
    assert not worker.run_inquiry_once(db)
    return study, body, step


def test_one_analysis_claim_survives_reload_and_advances_the_same_member(desk, db, receiver, monkeypatch):
    study, body, step = queued(desk, db, receiver)
    jobs = []

    def compute(payload, *, seconds, cancelled):
        assert not cancelled() and seconds > 25
        jobs.append(json.loads(payload))
        return b'{"stdout":"27", "outputs":{"answer.txt":"27"}}'

    monkeypatch.setattr(sandbox, "run_container", compute)
    submit(desk, study, body)
    assert state(desk, study)["turns"][-1] == step
    with ThreadPoolExecutor(max_workers=2) as pool:
        processed = list(pool.map(worker.run_analysis_once, [db, db]))
    assert sum(processed) == len(jobs) == 1
    assert not worker.run_analysis_once(db)
    assert list(jobs[0]["files"]) == ["M1"]
    run = state(desk, study)
    assert run["turns"][1]["job"]["state"] == "done"
    assert run["turns"][1]["observation"]["outputs"] == {"answer.txt": "27"}
    assert run["turns"][2]["actor"] == "stats"
    run_team(db, 2)
    assert state(desk, study)["state"] == "answered"
    assert len(jobs) == 1


def test_cancellation_stops_the_container_and_will_not_publish_late_files(desk, db, receiver, monkeypatch):
    study, body, step = queued(desk, db, receiver)
    started, resume = Event(), Event()

    def compute(payload, *, seconds, cancelled):
        started.set()
        assert resume.wait(8)
        assert cancelled()
        return b'{"stdout":"27"}'

    monkeypatch.setattr(sandbox, "run_container", compute)
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(worker.run_analysis_once, db)
        try:
            assert started.wait(6)
            assert state(desk, study)["turns"][-1]["job"]["state"] == "running"
            submit(desk, study, {"action": "stop", "id": body["id"]})
        finally:
            resume.set()
        assert running.result()
    stopped = state(desk, study)["turns"][-1]
    assert stopped["job"]["state"] == "stopped"
    assert stopped["requests"] == 1 and stopped["operationId"] == step["operationId"]
    assert stopped["observation"] is None and not worker.run_analysis_once(db)


def test_an_altered_queued_job_is_withheld_before_execution(desk, db, receiver, monkeypatch):
    study, _, step = queued(desk, db, receiver)
    monkeypatch.setattr(sandbox, "run_container", lambda *_args, **_kwargs: 1 / 0)
    with db.begin() as conn:
        conn.execute(text("""
            UPDATE inquiry_turn
            SET receipt=jsonb_set(receipt, '{job,answer,move,query,code}', '"print(100)"')
            WHERE operation_id=:op
        """), {"op": step["operationId"]})
    assert worker.run_analysis_once(db)
    assert state(desk, study)["state"] == "withheld"
    assert not worker.run_analysis_once(db)
