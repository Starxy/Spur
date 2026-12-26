"""A03–A06 · A key represents a single intent within a caller's scope."""

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import httpx
import pytest

from .service import running_service
from .support import BASE, R17, assert_failure, assert_one_task, example, submit, upload, upload_inputs


def test_a03_upload_replay_ignores_filename_but_checks_bytes_and_intent(client, db):
    first = upload(client)
    assert first.status_code == 201
    same = upload(client, name="renamed.csv")
    assert same.status_code == 201
    assert same.json() == first.json()

    original = (R17 / "inputs/E1.csv").read_bytes()
    changed = upload(client, data=original[:-1] + b"!")
    conflict = assert_failure(changed, 409, "idempotency_conflict")
    assert conflict == example("conflict") | {"requestId": conflict["requestId"]}

    fresh = upload(client, key="upload-e2")
    assert fresh.status_code == 201
    assert fresh.json()["rev"] != first.json()["rev"]
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM request_receipt").scalar() == 2
        assert conn.exec_driver_sql("SELECT count(*) FROM artifact_revision").scalar() == 2
        assert conn.exec_driver_sql("SELECT count(*) FROM artifact_grant").scalar() == 2


@contextmanager
def before_first_event(db, action):
    # Sequence increments survive rollback. Only the first writer is interrupted.
    with db.begin() as conn:
        conn.exec_driver_sql("CREATE SEQUENCE event_attempt")
        conn.exec_driver_sql(f"""
            CREATE FUNCTION interrupt_event() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF nextval('event_attempt') = 1 THEN
                    {action}
                END IF;
                RETURN NEW;
            END $$;
        """)
        conn.exec_driver_sql("""
            CREATE TRIGGER pause_first_event BEFORE INSERT ON outbox_event
            FOR EACH ROW EXECUTE FUNCTION interrupt_event()
        """)
    try:
        yield
    finally:
        with db.begin() as conn:
            conn.exec_driver_sql("DROP TRIGGER pause_first_event ON outbox_event")
            conn.exec_driver_sql("DROP FUNCTION interrupt_event()")
            conn.exec_driver_sql("DROP SEQUENCE event_attempt")


def waiting_pid(conn, blocker, lock_type):
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        pid = conn.exec_driver_sql(
            """SELECT pid FROM pg_locks WHERE NOT granted AND locktype = %s
               AND %s = ANY(pg_blocking_pids(pid))""",
            (lock_type, blocker),
        ).scalar()
        if pid:
            return pid
        time.sleep(0.02)
    pytest.fail(f"Second connection never waited on {lock_type}")


@pytest.mark.parametrize("outcome", ["commit", "rollback", "conflict"])
def test_a04_concurrent_key_waits_for_committed_outcome(client, db, token, outcome):
    inputs = upload_inputs(client)
    action = "PERFORM pg_advisory_xact_lock(1704);"
    if outcome == "rollback":
        action += " RAISE EXCEPTION 'rollback first writer';"
    changes = {"question": "另一个问题"} if outcome == "conflict" else {}
    with (
        running_service(db, token) as independent,
        before_first_event(db, action),
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        with db.begin() as control:
            control.exec_driver_sql("SELECT pg_advisory_xact_lock(1704)")
            pid = control.exec_driver_sql("SELECT pg_backend_pid()").scalar()
            first = pool.submit(submit, client, inputs)
            original = waiting_pid(control, pid, "advisory")
            second = pool.submit(submit, independent, inputs, **changes)
            waiter = waiting_pid(control, original, "transactionid")
            assert len({pid, original, waiter}) == 3
        response = first.result()
        other = second.result()
    if outcome == "conflict":
        assert response.status_code == 202
        assert_failure(other, 409, "idempotency_conflict")
        assert_one_task(db, response.json()["taskId"])
        return
    assert other.status_code == 202
    if outcome == "rollback":
        assert_failure(response, 503, "unavailable")
    else:
        assert response.status_code == 202
        assert response.json() == other.json()
    assert_one_task(db, other.json()["taskId"])


def test_a10_pending_revocation_wins_before_intake(client, db):
    inputs = upload_inputs(client)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with db.begin() as change:
            change.exec_driver_sql("UPDATE project SET policy_revision=2 WHERE id='R17'")
            change.exec_driver_sql("UPDATE artifact_grant SET can_analyze=false, revision=2")
            pid = change.exec_driver_sql("SELECT pg_backend_pid()").scalar_one()
            pending = pool.submit(submit, client, inputs)
            waiting_pid(change, pid, "transactionid")
        assert_failure(pending.result(), 403, "forbidden")
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM request_receipt").scalar() == 3
        assert conn.exec_driver_sql("SELECT count(*) FROM outbox_event").scalar() == 0


def test_a05_fixed_vectors_and_different_requests(client, db):
    inputs = upload_inputs(client)
    # The second published vector uses fixture aliases, not server-issued IDs.
    aliases = example("create")["inputs"]
    with db.begin() as conn:
        for slot, alias in aliases.items():
            conn.exec_driver_sql(
                """INSERT INTO artifact_revision
                   SELECT project_id, %s, kind, source, size_bytes, sha256, payload,
                          registered_by, created_at FROM artifact_revision WHERE rev=%s""",
                (alias, inputs[slot]),
            )
            conn.exec_driver_sql(
                "INSERT INTO artifact_grant VALUES ('R17',%s,'student',true,true,true,1)",
                (alias,),
            )
    first = submit(client, aliases)
    assert first.status_code == 202
    with db.connect() as conn:
        digests = dict(conn.exec_driver_sql(
            "SELECT request_key, request_digest FROM request_receipt"
        ).all())
        for vector in example("request-digests"):
            assert digests[vector["requestKey"]] == vector["sha256"]

    body = example("create")
    reordered = client.post(
        BASE + "/analyses",
        headers={"Idempotency-Key": "check-b-001"},
        json={
            "inputs": dict(reversed(aliases.items())),
            "question": body["question"],
            "kind": body["kind"],
        },
    )
    assert reordered.status_code == 202
    assert reordered.json() == first.json()
    assert_failure(
        submit(client, aliases, question=body["question"] + " "), 409, "idempotency_conflict"
    )
    p2 = upload(
        client, "upload-p2", "P2.csv", (R17 / "inputs/P2.csv").read_bytes(),
        source="fixture-P2", kind="predictions",
    )
    assert p2.status_code == 201
    changed = aliases | {"predictions": p2.json()["rev"]}
    assert_failure(submit(client, changed), 409, "idempotency_conflict")
    assert_one_task(db, first.json()["taskId"])


def test_a05_key_scope_includes_project_principal_and_operation(client, db, tokens):
    inputs = upload_inputs(client)
    accepted = submit(client, inputs, key="upload-e1")
    assert accepted.status_code == 202
    other = client.post(
        "/api/v1/projects/R18/artifacts",
        headers={"Idempotency-Key": "upload-e1"},
        data={"kind": "expected", "source": "fixture-E1"},
        files={"file": ("E1.csv", (R17 / "inputs/E1.csv").read_bytes())},
    )
    assert other.status_code == 201
    client.headers["Authorization"] = f"Bearer {tokens['peer']}"
    peer = upload(client)
    assert peer.status_code == 201
    assert len({inputs["expected"], other.json()["rev"], peer.json()["rev"]}) == 3
    with db.connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT count(*) FROM request_receipt WHERE request_key='upload-e1'"
        ).scalar() == 4


def test_a06_interruption_before_event_rolls_back_every_write(client, db):
    inputs = upload_inputs(client)
    with before_first_event(db, "RAISE EXCEPTION 'event not persisted';"):
        assert_failure(submit(client, inputs), 503, "unavailable")
        with db.connect() as conn:
            assert conn.exec_driver_sql("SELECT count(*) FROM request_receipt").scalar() == 3
            for table in ("task", "task_input", "outbox_event"):
                assert conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar() == 0
        retried = submit(client, inputs)
    assert retried.status_code == 202
    assert_one_task(db, retried.json()["taskId"])


def test_a06_response_lost_after_commit_replays_original(client, application, token, db):
    inputs = upload_inputs(client)
    committed = []

    async def drop_response(scope, receive, send):
        async def break_connection(message):
            assert message["type"] == "http.response.start" and message["status"] == 202
            with db.connect() as conn:
                committed.append(conn.exec_driver_sql("SELECT id FROM task").scalar_one())
            raise BrokenPipeError("connection closed before delivery")

        await application(scope, receive, break_connection)

    async def send_once():
        transport = httpx.ASGITransport(app=drop_response)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as sender:
            with pytest.raises(BrokenPipeError):
                await sender.post(
                    BASE + "/analyses",
                    headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "check-b-001"},
                    json=example("create") | {"inputs": inputs},
                )

    asyncio.run(send_once())
    retried = submit(client, inputs)
    assert retried.status_code == 202
    assert [retried.json()["taskId"]] == committed
    assert_one_task(db, committed[0])


def test_a06_deadlock_retries_entire_transaction_once(client, db):
    inputs = upload_inputs(client)
    with before_first_event(db, "RAISE EXCEPTION 'deadlock' USING ERRCODE='40P01';"):
        accepted = submit(client, inputs)
    assert accepted.status_code == 202
    assert_one_task(db, accepted.json()["taskId"])


def test_a06_suppressed_event_cannot_commit_a_ready_receipt(client, db):
    inputs = upload_inputs(client)
    with before_first_event(db, "RETURN NULL;"):
        assert_failure(submit(client, inputs), 503, "unavailable")
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM task").scalar() == 0
        assert conn.exec_driver_sql("SELECT count(*) FROM request_receipt").scalar() == 3
    accepted = submit(client, inputs)
    assert accepted.status_code == 202
    assert_one_task(db, accepted.json()["taskId"])


def test_a06_suppressed_grant_cannot_commit_an_unreadable_upload(client, db):
    with db.begin() as conn:
        conn.exec_driver_sql(
            "CREATE RULE omit_grant AS ON INSERT TO artifact_grant DO INSTEAD NOTHING"
        )
    try:
        assert_failure(upload(client), 503, "unavailable")
        with db.connect() as conn:
            assert conn.exec_driver_sql("SELECT count(*) FROM artifact_revision").scalar() == 0
            assert conn.exec_driver_sql("SELECT count(*) FROM request_receipt").scalar() == 0
    finally:
        with db.begin() as conn:
            conn.exec_driver_sql("DROP RULE omit_grant ON artifact_grant")
    result = upload(client)
    assert result.status_code == 201
    assert client.get(f"{BASE}/artifacts/{result.json()['rev']}/content").status_code == 200
