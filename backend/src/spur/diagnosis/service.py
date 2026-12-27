"""One explicit diagnostic on an already checked synthetic R17 task."""

import json
from uuid import uuid4

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from spur.diagnosis import MAX_PACKET_BYTES, TaskPacket, validate_candidate
from spur.diagnosis.evidence import Evidence, lock_task, read_evidence
from spur.diagnosis.executor import ROLE, Capabilities, Receipt, TaskExecutor
from spur.model_access import CHAT_PROVIDER, OLLAMA_PROVIDER, grant_executor

REOPENABLE = {
    "diagnosis", "diagnosis_authorization", "diagnosis_inputs", "diagnosis_executor",
    "diagnosis_fragment", "diagnosis_context", "invalid_log_line_ending",
}


def _key(task_id: str) -> dict:
    return {"project": "R17", "task": task_id}


def _waiting(task) -> bool:
    return bool(
        task and task.requested_by == "student" and task.state == "Waiting"
        and task.waiting_for in REOPENABLE and not task.facts["passed"]
        and task.generation == task.coverage_generation
    )


def grant_demo(
    engine: Engine, task_id: str, log_rev: str, *, first: int, last: int,
    revision: int | None = None, generation: int | None = None,
) -> bool:
    """Seed only the synthetic student's own explicit, version-bound read permission."""
    key = _key(task_id)
    with Session(engine) as session, session.begin():
        evidence = read_evidence(session, key, "student")
        task = lock_task(session, key)
        if (
            not _waiting(task) or not evidence.matches(session, task) or not 1 <= first <= last
            or (revision is not None and task.revision != revision)
            or (generation is not None and task.generation != generation)
            or evidence.authority["log"]["rev"] != log_rev
            or any(evidence.authority[s]["owner"] != "student" for s in evidence.originals)
        ):
            return False
        if evidence.grant:
            # A user may retry an unchanged scope after a failed preflight. Never renew it.
            return bool(
                revision is not None and generation is not None and evidence.authorized()
                and (evidence.grant.first_line, evidence.grant.last_line) == (first, last)
                and not _intent(session, key)
            )
        return bool(session.scalar(text("""
            INSERT INTO diagnosis_grant (
                project_id, task_id, granted_by, agent_id, role_revision, executor,
                authority, first_line, last_line, valid_until
            ) VALUES (
                :project, :task, 'student', 'data', :role, :executor, CAST(:authority AS jsonb),
                :first, :last, clock_timestamp() + interval '1 hour'
            ) ON CONFLICT DO NOTHING RETURNING true
        """), {
            **key, "role": ROLE, "executor": grant_executor(), "authority": json.dumps(evidence.authority),
            "first": first, "last": last,
        }))


def _transition(session: Session, key: dict, state: str, reason: str | None):
    session.execute(text("""
        UPDATE task SET state=:state, waiting_for=:reason, revision=revision+1
        WHERE project_id=:project AND id=:task RETURNING id
    """), {**key, "state": state, "reason": reason}).scalar_one()


def _intent(session: Session, key: dict):
    return session.execute(text("""
        SELECT * FROM dispatch_intent
        WHERE project_id=:project AND task_id=:task FOR UPDATE
    """), key).mappings().one_or_none()


def _prepare(engine: Engine, key: dict, caps: Capabilities | None) -> tuple[str, str | None]:
    with Session(engine) as session, session.begin():
        evidence = read_evidence(session, key, "student")
        task = lock_task(session, key)
        intent = _intent(session, key)
        if intent:
            if intent.status == "pending" and caps and caps.eligible:
                return "pending", intent.operation_id
            return "already_recorded", None
        if not _waiting(task):
            return "not_applicable", None
        try:
            if not evidence.matches(session, task):
                raise ValueError(evidence.error or "diagnosis_inputs")
            packet = evidence.packet(task.facts)
            if len(packet.content().encode()) > MAX_PACKET_BYTES:
                raise ValueError("diagnosis_context")
            if not packet.has_evidence:
                raise ValueError("diagnosis_fragment")
            if not caps or not caps.eligible:
                raise ValueError("diagnosis_executor")
        except ValueError as exc:
            reason = str(exc)
            if task.waiting_for != reason:
                _transition(session, key, "Waiting", reason)
            return reason, None
        operation_id = uuid4().hex
        session.execute(text("""
            INSERT INTO dispatch_intent (
                project_id, task_id, generation, task_revision, operation_id, agent_id,
                role_revision, schema_revision, capabilities, authority, packet_sha256,
                scope, status, send_before
            ) VALUES (
                :project, :task, :generation, :revision, :operation, 'data',
                :role, 'diagnosis/v1', CAST(:caps AS jsonb), CAST(:authority AS jsonb), :digest,
                CAST(:scope AS jsonb), 'pending', clock_timestamp() + interval '60 seconds'
            ) RETURNING operation_id
        """), {
            **key, "generation": task.generation, "revision": task.revision,
            "operation": operation_id, "role": ROLE, "caps": json.dumps(caps.snapshot()),
            "authority": json.dumps(evidence.binding()), "digest": packet.digest,
            "scope": json.dumps(packet.scope),
        }).scalar_one()
        return "pending", operation_id


def _bound(evidence: Evidence, task, intent, revision: int) -> bool:
    return (
        evidence.authorized() and evidence.binding() == intent.authority
        and task.requested_by == intent.authority["principal"] and task.revision == revision
        and task.generation == intent.generation == task.coverage_generation
        and intent.role_revision == ROLE and intent.agent_id == "data"
    )


def _reserve_send(engine: Engine, key: dict, operation: str, caps: Capabilities) -> TaskPacket | None:
    # The commit is the irreversible boundary. A lost response must never requeue C1.
    with Session(engine) as session, session.begin():
        evidence = read_evidence(session, key, "student")
        task = lock_task(session, key)
        intent = _intent(session, key)
        if not intent or intent.operation_id != operation or intent.status != "pending":
            return None
        packet = None
        if (
            _waiting(task) and evidence.matches(session, task)
            and _bound(evidence, task, intent, intent.task_revision)
            and caps.eligible and caps.snapshot() == intent.capabilities
        ):
            try:
                packet = evidence.packet(task.facts)
            except ValueError:
                pass  # A changed basis cannot use the pending operation.
        # The grant row is locked, but time may have advanced during lock waits and parsing.
        sent = packet and packet.digest == intent.packet_sha256 and session.scalar(text("""
            UPDATE dispatch_intent SET status='in_flight', sent_at=clock_timestamp()
            WHERE operation_id=:operation AND status='pending'
              AND send_before > clock_timestamp() AND :expires > clock_timestamp()
            RETURNING true
        """), {"operation": operation, "expires": evidence.grant.valid_until})
        if not sent:
            session.execute(text("""
                UPDATE dispatch_intent SET status='withheld', reason='authorization_or_basis', requests=0
                WHERE operation_id=:operation
            """), {"operation": operation})
            if _waiting(task) and task.revision == intent.task_revision and task.generation == intent.generation:
                _transition(session, key, "Waiting", "diagnosis_withheld")
            return None
        _transition(session, key, "Reconcile", "diagnosis_receipt")
        return packet


def _observe(engine: Engine, key: dict, operation: str, receipt: Receipt) -> str:
    with Session(engine) as session, session.begin():
        evidence = read_evidence(session, key, "student")
        task = lock_task(session, key)
        intent = _intent(session, key)
        if not intent or intent.operation_id != operation or intent.status != "in_flight":
            return "already_recorded"
        current = (
            task and task.state == "Reconcile" and task.revision == intent.task_revision + 1
            and task.generation == intent.generation
        )
        if receipt.operation_id != operation:
            receipt = Receipt(operation, "unknown", None, {})
        status, reason, candidate = receipt.outcome, None, None
        if status == "completed":
            if (
                not current or not evidence.matches(session, task)
                or not _bound(evidence, task, intent, intent.task_revision + 1)
            ):
                status, reason = "withheld", "authorization_or_basis"
            else:
                try:
                    packet = evidence.packet(task.facts)
                    if packet.digest != intent.packet_sha256 or receipt.requests != 1:
                        raise ValueError("packet_or_request_count")
                except ValueError as exc:
                    status, reason = "withheld", str(exc)
                else:
                    try:
                        candidate = validate_candidate(packet, receipt.content or "")
                        status = "candidate"
                    except ValueError as exc:
                        status, reason = "invalid", str(exc)
        status = session.execute(text("""
            WITH decision AS (
                SELECT :has_candidate AND :expires <= clock_timestamp() AS expired
            )
            UPDATE dispatch_intent SET
                status=CASE WHEN expired THEN 'withheld' ELSE :status END,
                reason=CASE WHEN expired THEN 'authorization_expired' ELSE :reason END,
                candidate=CASE WHEN expired THEN NULL ELSE CAST(:candidate AS jsonb) END,
                candidate_sha256=CASE WHEN expired THEN NULL ELSE
                    sha256(convert_to(CAST(:candidate AS jsonb)::text, 'UTF8')) END,
                requests=:requests, native=CAST(:native AS jsonb),
                observed_at=clock_timestamp()
            FROM decision WHERE operation_id=:operation RETURNING status
        """), {
            "operation": operation, "status": status, "reason": reason, "requests": receipt.requests,
            "native": json.dumps(receipt.native), "candidate": json.dumps(candidate) if candidate else None,
            "has_candidate": candidate is not None,
            "expires": evidence.grant.valid_until if evidence.grant else None,
        }).scalar_one()
        if current:
            if status == "candidate":
                _transition(session, key, "Review", None)
            elif status == "unknown":
                _transition(session, key, "Reconcile", "diagnosis_receipt")
            else:
                _transition(session, key, "Waiting", "diagnosis_" + status)
        return status


def diagnose(engine: Engine, task_id: str, executor: TaskExecutor) -> str:
    key = _key(task_id)
    # Even the metadata probes are unnecessary on replay or clean coverage.
    with engine.connect() as conn:
        probe = conn.scalar(text("""
            SELECT true FROM diagnosis_grant g
            LEFT JOIN dispatch_intent i ON i.project_id=g.project_id AND i.task_id=g.task_id
            WHERE g.project_id=:project AND g.task_id=:task AND g.enabled
                AND g.valid_until > clock_timestamp() AND (i.status IS NULL OR i.status='pending')
        """), key)
    caps = executor.capabilities() if probe else None
    status, operation = _prepare(engine, key, caps)
    if operation is None:
        return status
    packet = _reserve_send(engine, key, operation, caps)
    if packet is None:
        return "not_sent"
    receipt = executor.dispatch(operation, packet)
    return _observe(engine, key, operation, receipt)


def read_diagnosis(session: Session, key: dict, task, principal: str) -> dict:
    if principal != task.requested_by:
        return {}
    intent = session.execute(text("""
        SELECT * FROM dispatch_intent
        WHERE project_id=:project AND task_id=:task AND generation=:generation
    """), {**key, "generation": task.generation}).mappings().one_or_none()
    if not intent or intent.status == "pending":
        return {}
    evidence = read_evidence(session, key, principal)
    provider = intent.capabilities["executor"]
    if provider not in (CHAT_PROVIDER, OLLAMA_PROVIDER):
        return {}
    recorded = provider + ":" + intent.capabilities["digest"] if provider == CHAT_PROVIDER else provider
    if not evidence.authorized(for_executor=recorded) or evidence.binding() != intent.authority:
        return {}
    native = intent.native or {}
    trace = {
        "operationId": intent.operation_id, "generation": intent.generation,
        "agent": intent.agent_id, "roleRevision": intent.role_revision, "schema": intent.schema_revision,
        "executor": intent.capabilities["executor"], "model": intent.capabilities["model"],
        "status": intent.status, "reason": intent.reason, "requests": intent.requests,
        "scope": intent.scope, "usage": {
            "inputTokens": native.get("prompt_eval_count"), "outputTokens": native.get("eval_count"),
            "cost": None,
        },
    }
    result = {"diagnosisTrace": trace}
    if task.state == "Review" and intent.status == "candidate":
        result["diagnosis"] = intent.candidate
    return result
