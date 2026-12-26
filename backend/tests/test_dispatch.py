"""M1-03 · A task-specific grant, durable dispatch boundary and an unaccepted candidate."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from sqlalchemy import event

from spur.diagnosis.executor import OllamaExecutor
from spur.diagnosis.service import diagnose, grant_demo
from spur.tasks.queue import CoverageQueue
from spur.worker import run_once

from .support import R17, assert_failure, assert_one_task, submit, upload, upload_inputs
from .live_r17 import verify_round
from .test_diagnosis import report
from .test_executor import receiver


def checked(client, db, **replacements):
    refs = upload_inputs(client) | replacements
    receipt = submit(client, refs, question="PRIVATE-QUESTION").json()
    assert run_once(CoverageQueue(db))
    task = client.get(receipt["statusUrl"]).json()
    return receipt, task


def authorized(client, db, receiver, *, first=3, last=3, **replacements):
    receipt, task = checked(client, db, **replacements)
    rev = task["inputs"]["log"]
    assert grant_demo(db, task["taskId"], rev, first=first, last=last)
    answer = report("diagnosis")
    answer["findings"][0]["citation"]["rev"] = rev
    receiver.body["message"]["content"] = json.dumps(answer)
    return receipt, task, answer


def test_task_returns_bound_candidate_and_trace_but_never_delivers(client, db, receiver):
    receipt, task, answer = authorized(client, db, receiver)
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "candidate"
    after = client.get(receipt["statusUrl"]).json()
    assert after["state"] == "Review" and after["waitingFor"] == []
    assert after["coverage"] == task["coverage"] and after["report"] is None
    assert after["diagnosis"] == answer
    trace = after["diagnosisTrace"]
    assert trace["status"] == "candidate" and trace["requests"] == 1
    assert trace["schema"] == "diagnosis/v1" and trace["roleRevision"] == "data/v1"
    assert trace["agent"] == "data" and trace["generation"] == task["generation"]
    assert trace["scope"]["lines"] == [3] and trace["scope"]["missingTotal"] == 1
    assert trace["usage"] == {"inputTokens": 82, "outputTokens": 34, "cost": None}
    assert trace["operationId"]
    assert [path for path, _ in receiver.attempts] == ["/api/chat"]
    sent = json.dumps(receiver.attempts)
    assert "PRIVATE-QUESTION" not in sent and "fixture-" not in sent and "D03 written" not in sent
    assert_one_task(db, task["taskId"])
    with db.connect() as conn:
        row = conn.exec_driver_sql("SELECT * FROM dispatch_intent").mappings().one()
        assert row.operation_id == trace["operationId"]
        assert row.created_at <= row.sent_at <= row.observed_at
        assert row.native["done"] and row.native["done_reason"] == "stop"
        assert row.native["responseSha256"] and row.packet_sha256
        assert row.authority["log"]["rev"] == task["inputs"]["log"]
        assert conn.exec_driver_sql("SELECT type FROM outbox_event").all() == [("TaskReady",)]
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "already_recorded"
    assert not run_once(CoverageQueue(db))
    assert client.get(receipt["statusUrl"]).json() == after and len(receiver.attempts) == 1


def test_transport_audit_matches_local_receivers_count(client, db, receiver, tmp_path):
    receipt, task, _ = authorized(client, db, receiver)
    verify_round(client, db, receipt, task, tmp_path)
    assert len(receiver.attempts) == 1


@pytest.mark.parametrize("sql", [
    "UPDATE diagnosis_grant SET enabled=false",
    "UPDATE diagnosis_grant SET valid_until=clock_timestamp()",
    "UPDATE diagnosis_grant SET role_revision='other'",
    "UPDATE diagnosis_grant SET executor='other'",
    "UPDATE artifact_grant SET can_analyze=false",
    "UPDATE project_member SET can_analyze=false WHERE principal_id='student'",
    "UPDATE project SET policy_revision=policy_revision+1",
])
def test_current_grants_and_executor_are_required(client, db, receiver, sql):
    receipt, task, _ = authorized(client, db, receiver)
    with db.begin() as conn:
        conn.exec_driver_sql(sql)
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "diagnosis_authorization"
    assert receiver.attempts == []
    after = client.get(receipt["statusUrl"]).json()
    assert after["coverage"] == task["coverage"] and "diagnosis" not in after
    assert after["waitingFor"] == ["diagnosis_authorization"]
    assert not run_once(CoverageQueue(db))


def test_preexisting_coverage_is_never_reclaimed_and_grants_are_explicit(client, db, receiver):
    receipt, task = checked(client, db)
    key = task["taskId"]
    assert diagnose(db, key, OllamaExecutor()) == "diagnosis_authorization"
    assert not grant_demo(db, key, "new-log", first=1, last=3)
    assert grant_demo(db, key, task["inputs"]["log"], first=1, last=3)
    assert not grant_demo(db, key, task["inputs"]["log"], first=1, last=4)
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE task SET waiting_for='authorization'")
    assert CoverageQueue(db).recover() == 0
    assert not run_once(CoverageQueue(db))
    assert client.get(receipt["statusUrl"]).json()["coverage"] == task["coverage"]
    assert_one_task(db, key)
    assert receiver.attempts == []


def test_no_diagnostic_for_complete_c1(client, db, receiver):
    rev = upload(client, "p2", "P2.csv", (R17 / "inputs/P2.csv").read_bytes(), kind="predictions").json()["rev"]
    receipt, task = checked(client, db, predictions=rev)
    assert not grant_demo(db, task["taskId"], task["inputs"]["log"], first=1, last=4)
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "not_applicable"
    assert receiver.attempts == []
    assert client.get(receipt["statusUrl"]).json() == task


@pytest.mark.parametrize("missing", [True, False])
def test_no_verified_executor_no_request(client, db, receiver, missing):
    receipt, task, _ = authorized(client, db, receiver)
    api = OllamaExecutor()
    capabilities = api.capabilities()
    api.capabilities = lambda: None if missing else replace(capabilities, max_requests=2, tools=("shell",))
    assert diagnose(db, task["taskId"], api) == "diagnosis_executor"
    assert receiver.attempts == []
    after = client.get(receipt["statusUrl"]).json()
    assert after["waitingFor"] == ["diagnosis_executor"] and after["coverage"] == task["coverage"]


def test_concurrent_senders_and_restarts_make_one_http_request(client, db, receiver):
    receipt, task, answer = authorized(client, db, receiver)
    with ThreadPoolExecutor(max_workers=2) as pool:
        calls = [pool.submit(diagnose, db, task["taskId"], OllamaExecutor()) for _ in range(2)]
        results = [call.result(timeout=10) for call in calls]
    assert results.count("candidate") == 1
    assert len(receiver.attempts) == 1
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT status, requests FROM dispatch_intent").all() == [
            ("candidate", 1)
        ]
    assert client.get(receipt["statusUrl"]).json()["diagnosis"] == answer


@pytest.mark.parametrize(("mode", "outcome", "state"), [
    ("disconnect", "unknown", "Reconcile"), ("tool", "invalid", "Waiting"),
    ("missing_answer", "invalid", "Waiting"), ("wrong_line", "invalid", "Waiting"),
    ("missed_skip", "invalid", "Waiting"), ("refusal", "rejected", "Waiting"),
    ("wrong_operation", "unknown", "Reconcile"),
])
def test_inconclusive_or_invalid_never_retries_or_loses_c1(client, db, receiver, mode, outcome, state):
    receipt, task, answer = authorized(client, db, receiver)
    api = OllamaExecutor()
    if mode == "disconnect":
        receiver.status = None
    elif mode == "tool":
        receiver.body["message"]["tool_calls"] = [{"name": "upload"}]
    elif mode == "missing_answer":
        receiver.body["message"]["content"] = ""
    elif mode == "wrong_line":
        answer["findings"][0]["citation"]["line"] = 2
        receiver.body["message"]["content"] = json.dumps(answer)
    elif mode == "missed_skip":
        receiver.body["message"]["content"] = json.dumps(report("unknown"))
    elif mode == "refusal":
        receiver.status = 429
    else:
        dispatch = api.dispatch
        api.dispatch = lambda op, packet: replace(dispatch(op, packet), operation_id="another")
    assert diagnose(db, task["taskId"], api) == outcome
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "already_recorded"
    assert not run_once(CoverageQueue(db))
    after = client.get(receipt["statusUrl"]).json()
    assert after["coverage"] == task["coverage"] and after["report"] is None
    assert after["state"] == state and "diagnosis" not in after
    assert after["diagnosisTrace"]["status"] == outcome
    assert after["diagnosisTrace"]["usage"]["cost"] is None
    assert len(receiver.attempts) == 1
    assert_one_task(db, task["taskId"])


def test_untrusted_log_is_material_without_tools_or_actions(client, db, receiver):
    raw = (R17 / "inputs/L-untrusted.txt").read_bytes()
    revision = upload(client, "alt", "log", raw, kind="log").json()["rev"]
    receipt, task, _ = authorized(client, db, receiver, first=2, last=2, log=revision)
    receiver.body["message"]["content"] = json.dumps(report("unknown"))
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "candidate"
    after = client.get(receipt["statusUrl"]).json()
    assert after["diagnosis"] == report("unknown") and after["report"] is None
    (path, body), = receiver.attempts
    assert path == "/api/chat" and "tools" not in body
    assert raw.decode().splitlines()[1] in body["messages"][1]["content"]
    assert_one_task(db, task["taskId"])


def test_no_usable_line_blocks_without_sending_any_prefix(client, db, receiver):
    raw = ("D04 skipped: " + "😺" * 500 + "\nB finished").encode()
    revision = upload(client, "alt", "log", raw, kind="log").json()["rev"]
    receipt, task, _ = authorized(client, db, receiver, first=1, last=1, log=revision)
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "diagnosis_fragment"
    after = client.get(receipt["statusUrl"]).json()
    assert after["waitingFor"] == ["diagnosis_fragment"] and "diagnosis" not in after
    assert receiver.attempts == []


def test_revoked_during_dispatch_is_not_visible_or_accepted(client, db, receiver):
    receipt, task, _ = authorized(client, db, receiver)

    class RevokingExecutor(OllamaExecutor):
        def dispatch(self, operation_id, packet):
            with db.begin() as conn:
                assert conn.exec_driver_sql("SELECT status FROM dispatch_intent").scalar() == "in_flight"
                conn.exec_driver_sql("UPDATE diagnosis_grant SET enabled=false")
            return super().dispatch(operation_id, packet)

    assert diagnose(db, task["taskId"], RevokingExecutor()) == "withheld"
    after = client.get(receipt["statusUrl"]).json()
    assert "diagnosis" not in after and "diagnosisTrace" not in after
    assert after["coverage"] == task["coverage"] and after["waitingFor"] == ["diagnosis_withheld"]
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT status, candidate, requests FROM dispatch_intent").one() == (
            "withheld", None, 1,
        )
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "already_recorded"
    assert len(receiver.attempts) == 1


def test_unobserved_send_stays_in_reconcile_after_restart(client, db, receiver):
    receipt, task, _ = authorized(client, db, receiver)

    class Crash(OllamaExecutor):
        def dispatch(self, operation_id, packet):
            super().dispatch(operation_id, packet)
            raise RuntimeError("lost_process")

    with pytest.raises(RuntimeError, match="lost_process"):
        diagnose(db, task["taskId"], Crash())
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "already_recorded"
    assert not run_once(CoverageQueue(db))
    after = client.get(receipt["statusUrl"]).json()
    assert after["state"] == "Reconcile" and after["waitingFor"] == ["diagnosis_receipt"]
    assert after["diagnosisTrace"]["requests"] is None
    assert after["diagnosisTrace"]["usage"] == {"inputTokens": None, "outputTokens": None, "cost": None}
    assert after["coverage"] == task["coverage"] and after["report"] is None
    assert len(receiver.attempts) == 1


def test_revocation_committed_with_intent_prevents_transport(client, db, receiver):
    receipt, task, _ = authorized(client, db, receiver)
    with db.begin() as conn:
        conn.exec_driver_sql("""
            CREATE RULE withdraw AS ON INSERT TO dispatch_intent DO ALSO
            UPDATE diagnosis_grant SET enabled=false WHERE task_id=NEW.task_id
        """)
    try:
        assert diagnose(db, task["taskId"], OllamaExecutor()) == "not_sent"
    finally:
        with db.begin() as conn:
            conn.exec_driver_sql("DROP RULE withdraw ON dispatch_intent")
    assert receiver.attempts == []
    assert client.get(receipt["statusUrl"]).json()["waitingFor"] == ["diagnosis_withheld"]
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT status, sent_at, requests FROM dispatch_intent").one() == (
            "withheld", None, 0,
        )


def test_truncation_is_traceable_and_only_supplied_line_can_be_cited(client, db, receiver):
    raw = ("D04 skipped: " + "😺" * 500 + "\r\n\r\nD04 skipped: input missing\nprivate").encode()
    revision = upload(client, "alt", "log", raw, kind="log").json()["rev"]
    receipt, task, answer = authorized(client, db, receiver, first=1, last=3, log=revision)
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "candidate"
    after = client.get(receipt["statusUrl"]).json()
    assert after["diagnosis"] == answer
    scope = after["diagnosisTrace"]["scope"]
    assert scope["lines"] == [2, 3] and scope["truncated"]
    assert scope["omitted"] == {"overlongLines": [1], "lineBudget": 0, "count": 1}
    (_, body), = receiver.attempts
    message = body["messages"][1]["content"]
    assert "😺" not in message and "private" not in message
    assert json.loads(message)["log"]["omitted"] == scope["omitted"]


@pytest.mark.parametrize(("phase", "expected_posts"), [("send", 0), ("observe", 1)])
def test_grant_expiring_during_lock_wait_cannot_authorize_a_write(
    client, db, receiver, phase, expected_posts,
):
    receipt, task, _ = authorized(client, db, receiver)
    api = OllamaExecutor()
    assert api.capabilities().eligible
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE diagnosis_grant SET valid_until=clock_timestamp()+interval '1 second'")
    locks = []

    def delay_lock(conn, cursor, statement, params, context, many):
        if "FOR UPDATE OF t FOR SHARE OF c" in statement:
            locks.append(True)
            if len(locks) == (2 if phase == "send" else 3):
                # The authorization read succeeded, then the task lock took us past expiry.
                cursor.execute("SELECT pg_sleep(1.05)")

    event.listen(db, "before_cursor_execute", delay_lock)
    try:
        result = diagnose(db, task["taskId"], api)
    finally:
        event.remove(db, "before_cursor_execute", delay_lock)
    assert len(receiver.attempts) == expected_posts
    assert result == ("not_sent" if phase == "send" else "withheld")
    assert client.get(receipt["statusUrl"]).json()["waitingFor"] == ["diagnosis_withheld"]
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT status, requests, candidate FROM dispatch_intent").one() == (
            "withheld", expected_posts, None,
        )


@pytest.mark.parametrize("field", ["scanned", "missing"])
def test_changed_c1_is_never_sent_even_with_a_current_grant(client, db, receiver, field):
    receipt, task, _ = authorized(client, db, receiver)
    facts = task["coverage"]
    if field == "scanned":
        facts[field]["unrelated"] = "PRIVATE-MARKER"
    else:
        facts[field] = ["PRIVATE-MARKER"]
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE coverage_result SET facts=%s::jsonb", (json.dumps(facts),))
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "diagnosis_inputs"
    assert not receiver.attempts
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM dispatch_intent").scalar() == 0


@pytest.mark.parametrize(("slot", "data"), [
    ("expected", b"id\nVISIBLE\n"), ("predictions", b"id,score\nVISIBLE,1"),
    ("log", b"other log"),
])
def test_swapping_a_visible_slot_cannot_expose_hidden_results(client, db, receiver, slot, data):
    receipt, task, _ = authorized(client, db, receiver)
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "candidate"
    original = task["inputs"][slot]
    other = upload(client, "other", "new", data, "fixture-other", slot).json()["rev"]
    assert client.get(receipt["statusUrl"]).json()["coverage"]["missing"] == ["D04"]
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE task_input SET rev=%s WHERE slot=%s", (other, slot))
        conn.exec_driver_sql("""
            UPDATE artifact_grant SET can_view=false, can_read=false, can_analyze=false
            WHERE rev=%s
        """, (original,))
    for response in (
        client.get(receipt["statusUrl"]),
        submit(client, task["inputs"], question=task["question"]),
        submit(client, task["inputs"] | {slot: other}, question=task["question"]),
    ):
        assert_failure(response, 404, "not_found")
        assert original not in response.text and "D04" not in response.text
    assert_one_task(db, task["taskId"])
    assert len(receiver.attempts) == 1
