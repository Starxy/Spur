"""Accept only the current checked attempt. Keep all publication writes atomic."""

import json
import re
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from spur.acceptance import Review, Submission, assess, same_json
from spur.diagnosis.evidence import Evidence, lock_task, read_evidence
from spur.diagnosis.executor import ROLE, Capabilities
from spur.errors import Failure
from spur.persistence.receipts import matches_registrations


def _digest(facts: dict) -> str:
    return sha256(json.dumps(facts, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _record(session: Session, key: dict, task, review: Review) -> str:
    return session.execute(text("""
        INSERT INTO acceptance (
            project_id, id, task_id, generation, task_revision, checker, rule_revision,
            checks, passed, reason
        ) VALUES (
            :project, :id, :task, :generation, :revision, 'acceptance/v1', :rule,
            CAST(:checks AS jsonb), :passed, :reason
        ) RETURNING id
    """), {
        **key, "id": uuid4().hex, "rule": task.rule_revision,
        "checks": json.dumps(review.checks), "passed": review.passed, "reason": review.reason,
    }).scalar_one()


def _record_judgment(session: Session, key: dict, intent) -> str:
    # The role supplies only the diagnosis. Its origin and scope come from the platform.
    return session.execute(text("""
        INSERT INTO agent_judgment (
            project_id, id, task_id, generation, operation_id, agent_id, role_revision,
            executor, model, observed_at, scope, diagnosis
        ) VALUES (
            :project, :id, :task, :generation, :operation, :agent, :role, :executor, :model,
            :observed, CAST(:scope AS jsonb), CAST(:answer AS jsonb)
        ) RETURNING id
    """), {
        **key, "id": uuid4().hex, "operation": intent.operation_id, "agent": intent.agent_id,
        "role": intent.role_revision, "executor": intent.capabilities["executor"],
        "model": intent.capabilities["model"], "observed": intent.observed_at,
        "scope": json.dumps(intent.scope), "answer": json.dumps(intent.candidate),
    }).scalar_one()


def _publish(session: Session, key: dict, task, evidence: Evidence, acceptance: str, intent):
    judgment = _record_judgment(session, key, intent) if intent else None
    authority = evidence.binding() if intent else evidence.authority
    report = session.execute(text("""
        INSERT INTO report (
            project_id, id, task_id, generation, check_id, acceptance_id,
            judgment_id, authority, coverage_sha256
        ) VALUES (
            :project, :id, :task, :generation, :check, :acceptance,
            :judgment, CAST(:authority AS jsonb), :digest
        ) RETURNING id
    """), {
        **key, "id": uuid4().hex, "check": task.check_id, "acceptance": acceptance,
        "judgment": judgment, "authority": json.dumps(authority), "digest": _digest(task.facts),
    }).scalar_one()
    revision = session.execute(text("""
        UPDATE task SET state='Delivered', waiting_for=NULL, report_id=:report, revision=revision+1
        WHERE project_id=:project AND id=:task AND generation=:generation AND revision=:revision
          AND report_id IS NULL
        RETURNING revision
    """), {**key, "report": report}).scalar_one()
    session.execute(text("""
        INSERT INTO outbox_event (project_id, event_id, type, task_id, task_revision, cause_id)
        VALUES (:project, :event, 'TaskDelivered', :task, :delivered_revision, :cause)
        RETURNING event_id
    """), {
        **key, "event": uuid4().hex, "delivered_revision": revision, "cause": acceptance,
    }).scalar_one()


def _valid_origin(intent) -> bool:
    caps, native = intent.capabilities, intent.native
    if not isinstance(caps, dict) or not isinstance(native, dict):
        return False
    for key in ("requestSha256", "responseSha256"):
        value = native.get(key)
        if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
            return False
    try:
        capabilities = Capabilities(**(caps | {"tools": tuple(caps["tools"])}))
    except (KeyError, TypeError):
        return False
    return bool(
        capabilities.eligible and same_json(capabilities.snapshot(), caps)
        and intent.status == "candidate" and intent.requests == 1 and not intent.reason
        and intent.agent_id == "data" and intent.role_revision == ROLE
        and intent.schema_revision == "diagnosis/v1"
        and intent.sent_at and intent.observed_at
        and intent.created_at <= intent.sent_at <= intent.observed_at
        and type(native.get("httpStatus")) is int and native["httpStatus"] == 200
        and native.get("model") == capabilities.model
        and native.get("done") is True and native.get("done_reason") == "stop"
        and isinstance(native.get("created_at"), str) and native["created_at"]
    )


def _review(task, evidence: Evidence, intent) -> Review:
    submission = None
    if task.state == "Review":
        if not intent or not _valid_origin(intent):
            return Review("invalid_receipt")
        if not evidence.authorized() or not same_json(evidence.binding(), intent.authority):
            return Review("authorization")
        submission = Submission(
            evidence.grant.first_line, evidence.grant.last_line,
            intent.packet_sha256, intent.scope, intent.candidate, intent.native["requestSha256"],
        )
    elif intent:
        return Review("unexpected_candidate")
    refs = {slot: evidence.authority[slot]["rev"] for slot in evidence.originals}
    review = assess(task.rule_revision, refs, evidence.originals, task.facts, submission)
    if review.passed and intent and not intent.candidate_matches:
        return Review("candidate_mismatch")
    return review


def _reject(session: Session, key: dict, task, review: Review) -> str:
    _record(session, key, task, review)
    session.execute(text("""
        UPDATE task SET state='Waiting', waiting_for='acceptance_rejected', revision=revision+1
        WHERE project_id=:project AND id=:task AND revision=:revision AND generation=:generation
        RETURNING id
    """), key).scalar_one()
    return "withheld" if review.reason == "authorization" else "rejected"


def accept_report(
    engine: Engine, task_id: str, *, generation: int | None = None, project: str = "R17",
) -> str:
    key = {"project": project, "task": task_id}
    with Session(engine) as session, session.begin():
        principal = session.scalar(text("""
            SELECT requested_by FROM task WHERE project_id=:project AND id=:task
        """), key)
        if not principal:
            return "not_applicable"
        evidence = read_evidence(session, key, principal)
        task = lock_task(session, key)
        if not task:
            return "not_applicable"
        if generation is not None and generation != task.generation:
            return "stale"
        if task.state == "Delivered":
            return "already_delivered"
        if task.state != "Review" and not (task.state == "Waiting" and task.waiting_for == "acceptance"):
            return "not_applicable"
        key.update(generation=task.generation, revision=task.revision)
        checked = session.scalar(text("""
            SELECT true FROM attempt WHERE project_id=:project AND task_id=:task
              AND generation=:generation AND outcome='checked' FOR SHARE
        """), key)
        if not checked or task.coverage_generation != task.generation or task.requested_by != principal:
            return "stale"
        if not evidence.matches(session, task) or not matches_registrations(session, project, task_id):
            reason = "authorization" if evidence.error == "diagnosis_authorization" else "inputs_changed"
            return _reject(session, key, task, Review(reason))
        intent = session.execute(text("""
            SELECT *, candidate_sha256=sha256(convert_to(candidate::text, 'UTF8')) AS candidate_matches
            FROM dispatch_intent WHERE project_id=:project AND task_id=:task FOR SHARE
        """), key).mappings().one_or_none()
        if intent and (intent.generation != task.generation or intent.task_revision + 2 != task.revision):
            return "stale"
        review = _review(task, evidence, intent)
        if not review.passed:
            return _reject(session, key, task, review)
        # Row locks protect revocation but cannot stop the grant's clock. Roll back even
        # the outbox insert if a lock wait or a slow write took us past its expiry.
        with session.begin_nested() as publication:
            acceptance = _record(session, key, task, review)
            _publish(session, key, task, evidence, acceptance, intent)
            expired = intent is not None and session.scalar(text("SELECT clock_timestamp() >= :expires"), {
                "expires": evidence.grant.valid_until,
            })
            if expired:
                publication.rollback()
        if expired:
            return _reject(session, key, task, Review("authorization"))
        return "delivered"


def accept_next(engine: Engine, project: str = "R17") -> bool:
    """Resume at most one ready report. Recheck eligibility under the task lock."""
    with engine.connect() as conn:
        candidates = conn.execute(text("""
            SELECT t.id, t.generation FROM task t
            JOIN project p ON p.id=t.project_id AND p.enabled AND p.synthetic
            WHERE t.project_id=:project AND (
                t.state='Review' OR (t.state='Waiting' AND t.waiting_for='acceptance')
            ) ORDER BY t.created_at, t.id
        """), {"project": project}).all()
    for task in candidates:
        result = accept_report(engine, task.id, project=project, generation=task.generation)
        if result in ("delivered", "rejected", "withheld"):
            return True
    return False


def read_report(session: Session, key: dict, task, coverage: dict, digests: dict) -> dict:
    """Read the accepted snapshot, never a candidate or a newly computed report."""
    row = session.execute(text("""
        SELECT r.*, a.checker, a.checks, a.rule_revision,
               j.agent_id, j.role_revision, j.operation_id, j.observed_at,
               j.executor, j.model, j.scope, j.diagnosis
        FROM report r JOIN acceptance a ON a.project_id=r.project_id AND a.id=r.acceptance_id
        LEFT JOIN agent_judgment j ON j.project_id=r.project_id AND j.id=r.judgment_id
        WHERE r.project_id=:project AND r.task_id=:task AND r.generation=:generation
          AND r.id=:report AND a.passed
    """), {**key, "generation": task.generation, "report": task.report_id}).mappings().one_or_none()
    if (
        not row or row.coverage_sha256 != _digest(coverage)
        or any(row.authority[slot]["sha256"] != digest for slot, digest in digests.items())
    ):
        raise Failure("unavailable", reason="report_integrity")
    judgment = None
    if row.judgment_id:
        judgment = {
            "id": row.judgment_id, "author": row.agent_id, "roleRevision": row.role_revision,
            "operationId": row.operation_id, "observedAt": row.observed_at.isoformat(),
            "executor": row.executor, "model": row.model, "scope": row.scope,
            "basis": [row.check_id, row.authority["log"]["rev"]], "diagnosis": row.diagnosis,
        }
    return {
        "reportId": row.id, "checkId": row.check_id,
        "source": "program_and_member" if judgment else "program",
        "deliveredAt": row.delivered_at.isoformat(),
        "acceptance": {
            "id": row.acceptance_id, "checker": row.checker,
            "ruleRevision": row.rule_revision, "checks": row.checks,
        },
        "judgment": judgment,
        "comparisonBlockedByCoverage": not coverage["passed"],
        "comparisonAutomaticallyApproved": False, "computeRuns": 0,
    }
