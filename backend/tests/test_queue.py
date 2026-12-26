"""M1-02 · TaskReady is a durable handoff between independent processes."""

import multiprocessing

import pytest
from sqlalchemy.exc import SQLAlchemyError

from spur.persistence import make_engine
from spur.tasks.queue import CoverageQueue

from .support import submit, upload_inputs


def compete(url, barrier, results):
    engine = make_engine(url)
    try:
        queue = CoverageQueue(engine)
        with engine.connect():
            barrier.wait(timeout=15)
        results.put(queue.claim())
    finally:
        engine.dispose()


def test_two_processes_compete_for_one_ready_event(client, db):
    task = submit(client, upload_inputs(client)).json()["taskId"]
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(2)
    results = ctx.Queue()
    workers = [
        ctx.Process(target=compete, args=(db.url.render_as_string(hide_password=False), barrier, results))
        for _ in range(2)
    ]
    for process in workers:
        process.start()
    for process in workers:
        process.join(timeout=25)
        assert process.exitcode == 0
    attempts = [results.get(timeout=2) for _ in workers]
    assert attempts.count(None) == 1
    winner = next(item for item in attempts if item)
    assert (winner.task_id, winner.generation) == (task, 1)
    assert CoverageQueue(db).claim() is None
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT state, revision, generation FROM task").one() == (
            "Active", 2, 1,
        )
        assert conn.exec_driver_sql("SELECT count(*) FROM event_consumption").scalar() == 1
        assert conn.exec_driver_sql("""
            SELECT task_id, generation, member_revision, lease_until > clock_timestamp()
            FROM attempt WHERE ended_at IS NULL
        """).one() == (task, 1, 1, True)


@pytest.mark.parametrize(("revoke", "reason"), [
    ("UPDATE project_member SET enabled=false WHERE principal_id='student'", "authorization"),
    ("UPDATE project_member SET can_analyze=false WHERE principal_id='student'", "authorization"),
    ("UPDATE artifact_grant SET can_analyze=false", "authorization"),
    ("UPDATE artifact_revision SET sha256=repeat('0',64) WHERE kind='expected'", "artifact_integrity"),
])
def test_recheck_prerequisites_before_claim(client, db, revoke, reason):
    submit(client, upload_inputs(client))
    with db.begin() as conn:
        conn.exec_driver_sql(revoke)
    assert CoverageQueue(db).claim() is None
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT state, waiting_for, generation FROM task").one() == (
            "Blocked", reason, 0,
        )
        assert conn.exec_driver_sql("SELECT count(*) FROM attempt").scalar() == 0
        assert conn.exec_driver_sql("SELECT count(*) FROM event_consumption").scalar() == 1


def test_only_current_holder_can_renew_a_live_lease(client, db):
    submit(client, upload_inputs(client))
    worker = CoverageQueue(db)
    attempt = worker.claim()
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE attempt SET lease_until=clock_timestamp()+interval '5 seconds'")
    assert not CoverageQueue(db).renew(attempt)
    assert worker.renew(attempt)
    with db.begin() as conn:
        assert conn.exec_driver_sql("""
            SELECT lease_until > clock_timestamp()+interval '55 seconds' FROM attempt
        """).scalar()
        conn.exec_driver_sql("UPDATE attempt SET lease_until=clock_timestamp()-interval '1 second'")
    assert not worker.renew(attempt)


def test_expiry_creates_one_new_ready_revision_and_replay_cannot_claim_it(client, db):
    task = submit(client, upload_inputs(client)).json()["taskId"]
    first = CoverageQueue(db)
    old = first.claim()
    second = CoverageQueue(db)
    assert second.recover() == 0
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE attempt SET lease_until=clock_timestamp()-interval '1 second'")
    assert second.recover() == 1
    assert first.recover() == 0
    with db.begin() as conn:
        assert conn.exec_driver_sql("SELECT state, revision FROM task").one() == ("Ready", 3)
        assert conn.exec_driver_sql("SELECT outcome FROM attempt").scalar() == "expired"
        assert conn.exec_driver_sql(
            "SELECT task_revision FROM outbox_event ORDER BY task_revision"
        ).scalars().all() == [1, 3]
        # Redeliver only r1 first. It must not start r3, even if its receipt is lost.
        conn.exec_driver_sql("DELETE FROM event_consumption")
    with db.begin() as conn:
        conn.exec_driver_sql("SELECT FROM outbox_event WHERE task_revision=3 FOR UPDATE")
        assert second.claim() is None
    current = second.claim()
    assert (current.task_id, current.generation) == (task, 2)
    assert not first.renew(old)
    assert second.renew(current)
    assert first.claim() is None
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM event_consumption").scalar() == 2
        assert conn.exec_driver_sql("SELECT count(*) FROM attempt WHERE ended_at IS NULL").scalar() == 1


@pytest.mark.parametrize("already_active", [False, True])
def test_restoration_requires_current_authorization(client, db, already_active):
    submit(client, upload_inputs(client))
    queue = CoverageQueue(db)
    if already_active:
        assert queue.claim() is not None
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE artifact_grant SET can_analyze=false WHERE project_id='R17'")
        conn.exec_driver_sql("UPDATE attempt SET lease_until=clock_timestamp()")
    if already_active:
        assert queue.recover() == 1
    assert queue.claim() is None
    assert queue.recover() == 0
    with db.begin() as conn:
        state = "Waiting" if already_active else "Blocked"
        assert conn.exec_driver_sql("SELECT state, waiting_for FROM task").one() == (state, "authorization")
        conn.exec_driver_sql("UPDATE artifact_grant SET can_analyze=true, revision=revision+1")
    assert queue.recover() == 1
    assert queue.recover() == 0
    assert queue.claim().generation == (2 if already_active else 1)


def test_task_url_tracks_claim_block_recovery_and_replayed_receipt(client, db):
    inputs = upload_inputs(client)
    receipt = submit(client, inputs).json()
    url = receipt["statusUrl"]
    original = client.get(url).json()
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE artifact_grant SET can_analyze=false")
    worker = CoverageQueue(db)
    assert worker.claim() is None
    assert client.get(url).json() == original | {
        "state": "Blocked", "waitingFor": ["authorization"], "revision": 2, "generation": 0,
    }
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE artifact_grant SET can_analyze=true")
    assert worker.recover() == 1
    assert client.get(url).json() == original | {"revision": 3, "generation": 0}
    assert worker.claim() is not None
    assert submit(client, inputs).json() == receipt
    assert client.get(url).json() == original | {"state": "Active", "revision": 4, "generation": 1}
    assert worker.claim() is None


def test_failed_attempt_insert_rolls_back_consumption_and_task(client, db):
    receipt = submit(client, upload_inputs(client)).json()
    queue = CoverageQueue(db)
    with db.begin() as conn:
        conn.exec_driver_sql("CREATE RULE omit_attempt AS ON INSERT TO attempt DO INSTEAD NOTHING")
    try:
        with pytest.raises(SQLAlchemyError):
            queue.claim()
    finally:
        with db.begin() as conn:
            conn.exec_driver_sql("DROP RULE omit_attempt ON attempt")
    assert client.get(receipt["statusUrl"]).json()["state"] == "Ready"
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM event_consumption").scalar() == 0
    assert queue.claim().generation == 1
