"""M1-02 · Observe C1 and recovery through the original HTTP receipt."""

import json

import pytest
from sqlalchemy.exc import SQLAlchemyError

from spur.coverage import check_coverage
from spur.tasks.queue import CoverageQueue
from spur.worker import run_once

from .service import command, running_service
from .support import R17, assert_failure, example, submit, upload, upload_inputs


def test_worker_reopens_exact_revisions_and_persists_c1(client, db, token):
    inputs = upload_inputs(client)
    receipt = submit(client, inputs).json()
    newer = upload(
        client, "newer", "P1.csv", (R17 / "inputs/P2.csv").read_bytes(),
        kind="predictions", source="fixture-P1",
    )
    assert newer.status_code == 201
    worker = command(db, "spur.worker", "--once")
    assert worker.returncode == 0, worker.stderr
    facts = json.loads((R17 / "reports/C1.json").read_text(encoding="utf-8"))
    facts.update(expected=inputs["expected"], predictions=inputs["predictions"])
    expected = example("ready") | {
        "taskId": receipt["taskId"], "inputs": inputs, "revision": 3, "generation": 1,
        "state": "Waiting", "waitingFor": ["diagnosis"], "coverage": facts,
    }
    with running_service(db, token) as restarted:
        assert submit(restarted, inputs).json() == receipt
        assert restarted.get(receipt["statusUrl"]).json() == expected
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT outcome FROM attempt").one() == ("checked",)
        assert conn.exec_driver_sql("SELECT count(*) FROM coverage_result").scalar() == 1


def compute(attempt):
    data = attempt.sources
    return check_coverage(data.expected_rev, data.expected, data.predictions_rev, data.predictions)


@pytest.mark.parametrize(("change", "reason"), [
    ("UPDATE artifact_grant SET can_analyze=false", "authorization"),
    ("UPDATE project_member SET can_analyze=false", "authorization"),
    ("UPDATE artifact_revision SET sha256=repeat('0',64)", "artifact_integrity"),
])
def test_revoked_or_corrupt_after_claim_cannot_publish(client, db, change, reason):
    submit(client, upload_inputs(client))
    queue = CoverageQueue(db)
    attempt = queue.claim()
    facts = compute(attempt)
    with db.begin() as conn:
        conn.exec_driver_sql(change)
    assert not queue.finish(attempt, facts)
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT state, waiting_for FROM task").one() == ("Waiting", reason)
        assert conn.exec_driver_sql("SELECT count(*) FROM coverage_result").scalar() == 0
        assert conn.exec_driver_sql("SELECT outcome FROM attempt").scalar() == "blocked"


def test_bad_input_closes_only_that_task_and_a_new_version_can_pass(client, db):
    inputs = upload_inputs(client)
    invalid = upload(client, "dup", data=(R17 / "inputs/E-dup.csv").read_bytes()).json()["rev"]
    bad = submit(client, inputs | {"expected": invalid}).json()
    queue = CoverageQueue(db)
    assert run_once(queue)
    closed = client.get(bad["statusUrl"]).json()
    assert closed["state"] == "Closed" and closed["waitingFor"] == []
    assert closed["inputError"] == {
        "slot": "expected", "rev": invalid, "line": 4, "code": "duplicate_id", "firstLine": 3,
    }
    assert "coverage" not in closed and closed["report"] is None
    p2 = upload(
        client, "p2", "P2.csv", (R17 / "inputs/P2.csv").read_bytes(), kind="predictions",
    ).json()["rev"]
    valid = submit(client, inputs | {"predictions": p2}, key="new").json()
    assert run_once(queue)
    complete = client.get(valid["statusUrl"]).json()
    assert complete["coverage"]["passed"]
    assert complete["waitingFor"] == ["acceptance"] and complete["report"] is None
    assert not run_once(queue)
    assert client.get(bad["statusUrl"]).json() == closed


def test_only_new_generation_can_finish_after_lost_worker(client, db):
    receipt = submit(client, upload_inputs(client)).json()
    first, second = CoverageQueue(db), CoverageQueue(db)
    old = first.claim()
    facts = compute(old)
    assert not second.finish(old, facts)
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE attempt SET lease_until=clock_timestamp()")
    assert not first.finish(old, facts)
    assert second.recover() == 1
    new = second.claim()
    assert not first.finish(old, facts)
    assert second.finish(new, compute(new))
    assert not first.finish(old, facts)
    assert not run_once(first)
    task = client.get(receipt["statusUrl"]).json()
    assert (task["revision"], task["generation"], task["coverage"]) == (5, 2, facts)
    with db.begin() as conn:
        assert conn.exec_driver_sql("SELECT generation FROM coverage_result").one() == (2,)
        conn.exec_driver_sql("UPDATE artifact_grant SET can_view=false")
    assert_failure(client.get(receipt["statusUrl"]), 404, "not_found")


def test_interrupted_c1_commit_leaves_no_partial_result(client, db):
    receipt = submit(client, upload_inputs(client)).json()
    queue = CoverageQueue(db)
    attempt = queue.claim()
    facts = compute(attempt)
    with db.begin() as conn:
        conn.exec_driver_sql("CREATE RULE omit_c1 AS ON INSERT TO coverage_result DO INSTEAD NOTHING")
    try:
        with pytest.raises(SQLAlchemyError):
            queue.finish(attempt, facts)
    finally:
        with db.begin() as conn:
            conn.exec_driver_sql("DROP RULE omit_c1 ON coverage_result")
    active = client.get(receipt["statusUrl"]).json()
    assert active["state"] == "Active" and "coverage" not in active
    assert queue.finish(attempt, facts)
    assert client.get(receipt["statusUrl"]).json()["coverage"] == facts
