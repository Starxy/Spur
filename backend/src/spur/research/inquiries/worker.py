"""One durable claim per model request, with authority checks on both sides of the call."""

import json

from sqlalchemy import text
from sqlalchemy.orm import Session

from spur.acceptance import same_json
from spur.diagnosis.executor import DIGEST, MODEL, OllamaExecutor
from spur.errors import Failure
from spur.projects import member_for
from spur.research.inquiries import CONSENT, MAX_TURNS, PROTOCOL, agents, service, sources
from spur.research.inquiries.grounding import UnsupportedClaim


def lock(session, params):
    run = session.execute(text("""
        SELECT * FROM inquiry WHERE project_id=:project AND id=:run AND state='running' FOR UPDATE
    """), params).mappings().one_or_none()
    if not run:
        return None, []
    sequence = service.turns(session, params)
    if not sequence or sequence[-1].operation_id != params["operation"]:
        return None, []
    return run, sequence


def verified(session, run, sequence):
    order = run.mandate
    if (order["protocol"] != PROTOCOL or order["consent"] != CONSENT
            or order["model"] != MODEL or order["digest"] != DIGEST):
        raise Failure("task_conflict")
    member = member_for(session, run.project_id, run.principal_id)
    docs = sources.load(session, member, run, analyze=True)
    # Replay pure tools only. The study cannot silently change the document,
    # the numbers, the assignee or the citations of a pending operation.
    actor = "lead"
    accepted = []
    for index, step in enumerate(sequence):
        if step.step != index + 1 or step.actor != actor:
            raise Failure("task_conflict")
        if step.status == "revise":
            continue
        accepted.append(step)
        if index == len(sequence) - 1:
            break
        answer, observation, actor = agents.validate(json.dumps(step.answer), order, docs, accepted)
        if step.status != "done" or not same_json(observation, step.observation) or not same_json(answer, step.answer):
            raise Failure("task_conflict")
    return docs, accepted


def record(session, params, status, *, receipt=None, answer=None, observation=None, reason=None):
    session.execute(text("""
        UPDATE inquiry_turn SET status=:status, receipt=CAST(:receipt AS jsonb), reason=:reason,
            answer=CAST(:answer AS jsonb), observation=CAST(:observation AS jsonb), finished_at=clock_timestamp()
        WHERE operation_id=:operation AND status IN ('queued','running')
    """), {
        **params, "status": status, "reason": reason, "answer": json.dumps(answer) if answer else None,
        "observation": json.dumps(observation) if observation else None,
        "receipt": json.dumps(receipt) if receipt is not None else None,
    })
    if status not in ("done", "revise"):
        service.change_state(session, params, status)


def reserve(engine, params, caps):
    with Session(engine) as session, session.begin():
        run, sequence = lock(session, params)
        if not run:
            return None
        turn = sequence[-1]
        if turn.status == "running":
            # A missing receipt is not permission to repeat a possibly sent request.
            if session.scalar(text("""
                SELECT started_at < clock_timestamp() - interval '4 minutes'
                FROM inquiry_turn WHERE operation_id=:operation
            """), params):
                record(session, params, "unknown")
            return None
        if turn.status != "queued":
            return None
        if not caps or not caps.eligible:
            record(session, params, "unavailable", receipt={"requests": 0})
            return None
        try:
            docs, accepted = verified(session, run, sequence)
            correction = sequence[-2].reason if len(sequence) > 1 and sequence[-2].status == "revise" else None
            packet = agents.packet(run.mandate, docs, accepted, correction)
        except (Failure, ValueError):
            record(session, params, "withheld", receipt={"requests": 0})
            return None
        session.execute(text("""
            UPDATE inquiry_turn SET status='running', started_at=clock_timestamp()
            WHERE operation_id=:operation
        """), params)
        return packet


def receive(engine, params, receipt):
    with Session(engine) as session, session.begin():
        run, sequence = lock(session, params)
        native = receipt.native | {"requests": receipt.requests}
        if not run:
            if receipt.operation_id == params["operation"]:
                session.execute(text("""
                    UPDATE inquiry_turn SET receipt=CAST(:receipt AS jsonb)
                    WHERE operation_id=:operation AND status IN ('stopped','unknown') AND receipt IS NULL
                """), {**params, "receipt": json.dumps(native)})
            return
        turn = sequence[-1]
        if turn.status != "running":
            return
        if receipt.operation_id != turn.operation_id:
            record(session, params, "unknown")
            return
        if receipt.outcome != "completed":
            record(session, params, receipt.outcome, receipt=native)
            return
        try:
            docs, accepted = verified(session, run, sequence)
        except (Failure, ValueError):
            record(session, params, "withheld", receipt=native)
            return
        try:
            if receipt.requests != 1:
                raise ValueError("request count")
            answer, observation, actor = agents.validate(receipt.content or "", run.mandate, docs, accepted)
        except UnsupportedClaim as exc:
            # A known, completed reply can receive one explicit correction.
            # Keep a slot for the lead to conclude. Never repeat a tool or an uncertain request.
            if turn.step < MAX_TURNS - (turn.actor != "lead") and sequence[-2].status != "revise":
                record(session, params, "revise", receipt=native, reason=str(exc))
                service.enqueue(session, params, turn.step + 1, turn.actor)
            else:
                record(session, params, "invalid", receipt=native, reason=str(exc))
            return
        except (ValueError, RecursionError, Failure) as exc:
            reason = str(exc) if str(exc) in ("repeated query", "unknown evidence", "unknown column") else "invalid action"
            record(session, params, "invalid", receipt=native, reason=reason)
            return
        record(session, params, "done", receipt=native, answer=answer, observation=observation)
        if actor:
            service.enqueue(session, params, turn.step + 1, actor)
        else:
            state = "answered" if answer["move"]["action"] == "answer" else "needs_input"
            service.change_state(session, params, state)


def run_inquiry_once(engine) -> bool:
    with engine.connect() as conn:
        params = conn.execute(text("""
            SELECT project_id AS project, inquiry_id AS run, operation_id AS operation, status
            FROM inquiry_turn WHERE status='queued'
               OR (status='running' AND started_at < clock_timestamp() - interval '4 minutes')
            ORDER BY created_at LIMIT 1
        """)).mappings().one_or_none()
    if not params:
        return False
    executor = OllamaExecutor()
    caps = executor.capabilities() if params.status == "queued" else None
    packet = reserve(engine, params, caps)
    if packet:
        receipt = executor.discuss(params.operation, *packet, temperature=0)
        receive(engine, params, receipt)
    return True
