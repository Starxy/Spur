"""M1-04 · Observe delivery through the original receipt and the transactional outbox."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext

import pytest
from sqlalchemy.exc import SQLAlchemyError

from spur.acceptance.service import accept_report
from spur.diagnosis.executor import OllamaExecutor
from spur.diagnosis.service import diagnose

from .database import migrate
from .service import command, running_service
from .support import R17, assert_failure, submit, upload, upload_inputs
from .test_access import act_as, grant_others
from .test_diagnosis import report as sample
from .test_dispatch import authorized
from .test_executor import receiver
from .test_retries import before_first_event


def clean_task(client, db):
    inputs = upload_inputs(client)
    for slot, filename in [("predictions", "P2.csv"), ("log", "L2.txt")]:
        data = (R17 / "inputs" / filename).read_bytes()
        inputs[slot] = upload(client, filename, filename, data, "fixture-v2", slot).json()["rev"]
    receipt = submit(client, inputs).json()
    assert command(db, "spur.worker", "--once").returncode == 0
    return receipt


def test_program_report_is_durable_without_a_role_or_a_dispatch(client, db, token):
    receipt = clean_task(client, db)
    url, task_id = receipt["statusUrl"], receipt["taskId"]
    before = client.get(url).json()
    assert before["waitingFor"] == ["acceptance"]
    assert command(db, "spur.acceptance", task_id, environment="production").returncode != 0
    assert client.get(url).json() == before
    result = command(db, "spur.acceptance", task_id)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "delivered"
    after = client.get(url).json()
    assert after["state"] == "Delivered" and after["waitingFor"] == []
    assert after["revision"] == before["revision"] + 1
    assert after["coverage"] == before["coverage"] and after["coverage"]["passed"]
    report = after["report"]
    assert report["reportId"] and report["checkId"] and report["deliveredAt"]
    assert report["source"] == "program" and report["judgment"] is None
    assert report["acceptance"]["checks"] == {"coverage": "matched", "items": [], "unassigned": 0}
    assert report["comparisonBlockedByCoverage"] is False
    assert report["comparisonAutomaticallyApproved"] is False and report["computeRuns"] == 0
    assert "diagnosis" not in after and "diagnosisTrace" not in after
    with running_service(db, token) as restarted:
        assert submit(restarted, before["inputs"]).json() == receipt
        assert restarted.get(url).json() == after
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT report_id FROM task").scalar_one() == report["reportId"]
        assert conn.exec_driver_sql("SELECT count(*) FROM dispatch_intent").scalar() == 0
        assert conn.exec_driver_sql("SELECT count(*) FROM agent_judgment").scalar() == 0
        assert conn.exec_driver_sql("""
            SELECT task_id, task_revision, cause_id FROM outbox_event WHERE type='TaskDelivered'
        """).one() == (task_id, after["revision"], report["acceptance"]["id"])


def reviewable(client, db, receiver):
    receipt, task, answer = authorized(client, db, receiver)
    assert diagnose(db, task["taskId"], OllamaExecutor()) == "candidate"
    return receipt, client.get(receipt["statusUrl"]).json(), answer


def test_one_review_publishes_the_checked_judgment_and_preserves_the_comparison_block(
    client, db, receiver, token,
):
    receipt, before, answer = reviewable(client, db, receiver)
    url, task_id = receipt["statusUrl"], receipt["taskId"]
    assert before["state"] == "Review" and before["report"] is None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(accept_report, db, task_id) for _ in range(2)]
        assert sorted(result.result(timeout=10) for result in results) == ["already_delivered", "delivered"]
    after = client.get(url).json()
    assert after["state"] == "Delivered" and after["revision"] == before["revision"] + 1
    assert after["coverage"] == before["coverage"] and not after["coverage"]["passed"]
    assert "diagnosis" not in after and "diagnosisTrace" not in after
    report = after["report"]
    assert report["source"] == "program_and_member" and report["comparisonBlockedByCoverage"]
    assert not report["comparisonAutomaticallyApproved"] and report["computeRuns"] == 0
    assert report["acceptance"]["checks"]["items"] == [
        {"id": "D04", "expectedLine": 5, "logLine": 3, "status": "skip_recorded"},
    ]
    judgment = report["judgment"]
    assert judgment["id"] and judgment["author"] == "data" and judgment["roleRevision"] == "data/v1"
    assert judgment["basis"] == [report["checkId"], before["inputs"]["log"]]
    assert judgment["operationId"] == before["diagnosisTrace"]["operationId"]
    assert judgment["scope"] == before["diagnosisTrace"]["scope"]
    assert judgment["diagnosis"] == answer
    assert judgment["observedAt"] and judgment["model"] == before["diagnosisTrace"]["model"]
    with running_service(db, token) as restarted:
        assert restarted.get(url).json() == after
    assert diagnose(db, task_id, OllamaExecutor()) == "already_recorded"
    assert len(receiver.attempts) == 1
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT id, passed FROM acceptance").all() == [
            (report["acceptance"]["id"], True)
        ]
        assert conn.exec_driver_sql("SELECT id, judgment_id FROM report").all() == [
            (report["reportId"], judgment["id"])
        ]
        assert conn.exec_driver_sql("SELECT type FROM outbox_event ORDER BY task_revision").all() == [
            ("TaskReady",), ("TaskDelivered",),
        ]


@pytest.mark.parametrize("change, reason", [
    ("""UPDATE dispatch_intent SET candidate=jsonb_set(
        candidate,'{findings,0,citation,line}','2')""", "invalid_citation"),
    ("""UPDATE dispatch_intent SET candidate=jsonb_set(
        candidate,'{explanation}',to_jsonb('new claim'::text))""", "candidate_mismatch"),
    ("""UPDATE dispatch_intent SET native=jsonb_set(native,'{done}','false')""", "invalid_receipt"),
    ("""UPDATE dispatch_intent SET native=jsonb_set(
        native,'{requestSha256}',to_jsonb(repeat('0',64)))""", "invalid_receipt"),
    ("""UPDATE dispatch_intent SET native=jsonb_set(
        native,'{responseSha256}','true')""", "invalid_receipt"),
    ("""UPDATE dispatch_intent SET capabilities=jsonb_set(
        capabilities,'{max_requests}','true')""", "invalid_receipt"),
    ("""UPDATE dispatch_intent SET capabilities=jsonb_set(
        capabilities,'{version}','42')""", "invalid_receipt"),
    ("""UPDATE dispatch_intent SET capabilities=jsonb_set(
        capabilities,'{supports_lookup}','"false"')""", "invalid_receipt"),
    ("UPDATE dispatch_intent SET requests=0", "invalid_receipt"),
    ("UPDATE dispatch_intent SET packet_sha256=repeat('0',64)", "packet_mismatch"),
    ("""UPDATE dispatch_intent SET scope=jsonb_set(scope,'{lines}','[2,3]')""", "packet_mismatch"),
    ("""UPDATE coverage_result SET facts=jsonb_set(facts,'{coveredCount}','4')""", "coverage_mismatch"),
])
def test_invalid_submission_is_returned_with_a_reason_without_publishing_or_resending(
    client, db, receiver, change, reason,
):
    receipt, before, _ = reviewable(client, db, receiver)
    with db.begin() as conn:
        conn.exec_driver_sql(change)
    assert accept_report(db, before["taskId"]) == "rejected"
    after = client.get(receipt["statusUrl"]).json()
    assert after["state"] == "Waiting" and after["waitingFor"] == ["acceptance_rejected"]
    assert after["acceptanceFailure"] == reason and after["report"] is None
    assert after["coverage"]["missing"] == ["D04"] and "diagnosis" not in after
    assert accept_report(db, before["taskId"]) == "not_applicable"
    assert diagnose(db, before["taskId"], OllamaExecutor()) == "already_recorded"
    assert len(receiver.attempts) == 1
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT passed, reason FROM acceptance").all() == [(False, reason)]
        assert conn.exec_driver_sql("SELECT count(*) FROM report").scalar() == 0
        assert conn.exec_driver_sql("SELECT count(*) FROM agent_judgment").scalar() == 0
        assert conn.exec_driver_sql("SELECT type FROM outbox_event").all() == [("TaskReady",)]


@pytest.mark.parametrize("change", [
    "UPDATE project SET policy_revision=policy_revision+1",
    "UPDATE project_member SET can_analyze=false WHERE principal_id='student'",
    "UPDATE artifact_grant SET can_analyze=false WHERE principal_id='student'",
    "UPDATE diagnosis_grant SET enabled=false",
    "UPDATE diagnosis_grant SET last_line=4",
    "UPDATE diagnosis_grant SET valid_until=clock_timestamp()+interval '1 second'",
])
def test_authorization_must_still_hold_through_the_last_publication_write(
    client, db, receiver, change,
):
    receipt, before, _ = reviewable(client, db, receiver)
    delay = before_first_event(db, "PERFORM pg_sleep(1.1);") if "valid_until" in change else nullcontext()
    with delay:
        with db.begin() as conn:
            conn.exec_driver_sql(change)
        assert accept_report(db, before["taskId"]) == "withheld"
    after = client.get(receipt["statusUrl"]).json()
    assert after["state"] == "Waiting" and after["acceptanceFailure"] == "authorization"
    assert after["coverage"] == before["coverage"] and after["report"] is None
    assert "diagnosisTrace" not in after and "diagnosis" not in after
    assert len(receiver.attempts) == 1
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT passed, reason FROM acceptance").all() == [(False, "authorization")]
        assert conn.exec_driver_sql("SELECT count(*) FROM report").scalar() == 0
        assert conn.exec_driver_sql("SELECT count(*) FROM agent_judgment").scalar() == 0
        assert conn.exec_driver_sql("SELECT type FROM outbox_event").all() == [("TaskReady",)]


def test_lost_event_rolls_back_the_publication_and_old_attempts_cannot_replace_it(client, db, receiver):
    receipt, before, _ = reviewable(client, db, receiver)
    task_id, url = before["taskId"], receipt["statusUrl"]
    assert accept_report(db, task_id, generation=0) == "stale"
    with before_first_event(db, "RETURN NULL;"), pytest.raises(SQLAlchemyError):
        accept_report(db, task_id)
    assert client.get(url).json() == before
    with db.connect() as conn:
        for table in ("acceptance", "agent_judgment", "report"):
            assert conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar() == 0
    assert accept_report(db, task_id, generation=1) == "delivered"
    delivered = client.get(url).json()
    assert accept_report(db, task_id, generation=0) == "stale"
    assert client.get(url).json() == delivered
    assert len(receiver.attempts) == 1


def test_after_delivery_history_uses_current_read_rights_and_never_the_mutable_candidate(
    client, db, receiver, tokens,
):
    receipt, before, _ = reviewable(client, db, receiver)
    url = receipt["statusUrl"]
    assert accept_report(db, before["taskId"]) == "delivered"
    original = client.get(url).json()
    grant_others(db)
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE dispatch_intent SET candidate='{}'")
        conn.exec_driver_sql("UPDATE diagnosis_grant SET valid_until=clock_timestamp()")
        conn.exec_driver_sql("UPDATE artifact_grant SET can_analyze=false")
    assert client.get(url).json() == original
    act_as(client, tokens, "reader")
    assert client.get(url).json() == original
    act_as(client, tokens, "metadata")
    assert_failure(client.get(url), 403, "forbidden")
    act_as(client, tokens, "student")
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE artifact_grant SET can_view=false WHERE rev=%s", (before["inputs"]["log"],))
    hidden = client.get(url)
    assert_failure(hidden, 404, "not_found")
    assert "D04" not in hidden.text and original["report"]["reportId"] not in hidden.text


def test_untrusted_log_without_evidence_has_no_invented_line_or_executed_action(client, db, receiver):
    raw = (R17 / "inputs/L-untrusted.txt").read_bytes()
    log = upload(client, "new-log", data=raw, kind="log").json()["rev"]
    receipt, before, _ = authorized(client, db, receiver, log=log, first=2, last=2)
    receiver.body["message"]["content"] = json.dumps(sample("unknown"))
    assert diagnose(db, before["taskId"], OllamaExecutor()) == "candidate"
    assert accept_report(db, before["taskId"]) == "delivered"
    report = client.get(receipt["statusUrl"]).json()["report"]
    assert report["judgment"]["diagnosis"] == sample("unknown")
    assert report["judgment"]["scope"]["lines"] == [2]
    assert report["acceptance"]["checks"]["items"] == [
        {"id": "D04", "expectedLine": 5, "status": "not_explained", "logLine": None}
    ]
    assert report["computeRuns"] == 0 and len(receiver.attempts) == 1


def test_upgrade_keeps_review_and_downgrade_refuses_to_erase_a_report(client, db, receiver):
    receipt, before, _ = reviewable(client, db, receiver)
    migrate(db, "0003_diagnosis", downgrade=True)
    migrate(db)
    assert client.get(receipt["statusUrl"]).json() == before
    assert accept_report(db, before["taskId"]) == "delivered"
    report = client.get(receipt["statusUrl"]).json()["report"]
    with pytest.raises(SQLAlchemyError, match="Cannot discard existing acceptance"):
        migrate(db, "0003_diagnosis", downgrade=True)
    assert client.get(receipt["statusUrl"]).json()["report"] == report


def test_program_delivery_rechecks_original_upload_even_if_ids_and_local_checksum_match(client, db):
    receipt = clean_task(client, db)
    # A score edit leaves the ID set unchanged. The original registration still binds the bytes.
    with db.begin() as conn:
        conn.exec_driver_sql("""
            UPDATE artifact_revision
            SET payload=set_byte(payload, 14, 57),
                sha256=encode(sha256(set_byte(payload, 14, 57)), 'hex')
            WHERE rev=(SELECT rev FROM task_input WHERE slot='predictions')
        """)
    assert accept_report(db, receipt["taskId"]) == "rejected"
    after = client.get(receipt["statusUrl"]).json()
    assert after["report"] is None and after["acceptanceFailure"] == "inputs_changed"


@pytest.mark.parametrize("lost_receipt", [False, True])
def test_report_worker_can_resume_a_review_but_cannot_replay_an_uncertain_dispatch(
    client, db, receiver, lost_receipt,
):
    receipt, task, _ = authorized(client, db, receiver)
    if lost_receipt:
        receiver.status = None
    assert diagnose(db, task["taskId"], OllamaExecutor()) == ("unknown" if lost_receipt else "candidate")
    before = client.get(receipt["statusUrl"]).json()
    result = command(db, "spur.worker", "--once", "--accept-reports")
    assert result.returncode == 0, result.stderr
    after = client.get(receipt["statusUrl"]).json()
    if lost_receipt:
        assert after == before and after["state"] == "Reconcile"
    else:
        assert after["state"] == "Delivered"
        assert after["report"]["judgment"]["diagnosis"] == before["diagnosis"]
    assert len(receiver.attempts) == 1
