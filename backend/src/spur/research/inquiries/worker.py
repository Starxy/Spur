"""One durable claim per model request, with authority checks on both sides of the call."""

import json

from sqlalchemy import text
from sqlalchemy.orm import Session

from spur.acceptance import same_json
from spur.diagnosis.executor import default_executor
from spur.errors import Failure
from spur.model_access import OLLAMA_PROVIDER, binding
from spur.projects import member_for
from spur.research.inquiries import (
    CONSENT, MAX_TURNS, PROTOCOL, TEAM_PROTOCOL, agents, calling, goals, operations, service, sources, team,
)
from spur.research.inquiries.grounding import UnsupportedClaim


def lock(session, params):
    run = session.execute(text(f"""
        SELECT *, {service.MANDATE_MATCH} AS mandate_matches FROM inquiry
        WHERE project_id=:project AND id=:run AND state='running' FOR UPDATE
    """), params).mappings().one_or_none()
    if not run:
        return None, []
    sequence = service.turns(session, params)
    if not sequence or sequence[-1].operation_id != params["operation"]:
        return None, []
    return run, sequence


def verified(session, run, sequence):
    if not run.mandate_matches:
        raise Failure("task_conflict")
    order = run.mandate
    autonomous = order["protocol"] == TEAM_PROTOCOL
    if autonomous:
        team.check_order(order, sequence[-1])
    elif order["protocol"] != PROTOCOL or order["consent"] != CONSENT:
        raise Failure("task_conflict")
    identity = calling.active().binding() if autonomous else binding()
    if (order.get("provider", OLLAMA_PROVIDER) != identity["provider"] or order["model"] != identity["model"]
            or order["digest"] != identity["digest"] or order.get("calling", "structured") not in ("structured", "functions")):
        raise Failure("task_conflict")
    member = member_for(session, run.project_id, run.principal_id)
    docs = sources.load(session, member, run, analyze=True)
    # Replay pure tools only. The study cannot silently change the document,
    # the numbers, the assignee or the citations of a pending operation.
    actor = "lead"
    phase = "work"
    accepted = []
    for index, step in enumerate(sequence):
        if step.step != index + 1 or step.actor != actor or step.phase != phase:
            raise Failure("task_conflict")
        if step.status == "revise":
            continue
        if autonomous and step.status == "invalid" and actor != "lead":
            # Rejected conclusions are not history or evidence. Retain earlier observations.
            actor = "lead"
            phase = "work"
            continue
        accepted.append(step)
        if index == len(sequence) - 1:
            break
        if autonomous:
            answer, actor = team.decide(team.replay_content(step.answer), order, docs, accepted)
            phase = goals.next_phase(order, answer)
            # No second execution of code or external lookups during recovery.
            if step.receipt.get("recordHash") != team.fingerprint(
                step.operation_id, step.actor, answer, step.observation
            ):
                raise Failure("task_conflict")
            observation = step.observation
        else:
            answer, observation, actor = agents.validate(json.dumps(step.answer), order, docs, accepted)
        if step.status != "done" or not same_json(observation, step.observation) or not same_json(answer, step.answer):
            raise Failure("task_conflict")
    return docs, accepted


def record(session, params, status, *, receipt=None, answer=None, observation=None, reason=None, handback=False):
    session.execute(text("""
        UPDATE inquiry_turn SET status=:status, receipt=CAST(:receipt AS jsonb), reason=:reason,
            answer=CAST(:answer AS jsonb), observation=CAST(:observation AS jsonb), finished_at=clock_timestamp()
        WHERE operation_id=:operation AND status IN ('queued','running')
    """), {
        **params, "status": status, "reason": reason, "answer": json.dumps(answer) if answer else None,
        "observation": json.dumps(observation) if observation else None,
        "receipt": json.dumps(receipt) if receipt is not None else None,
    })
    if status not in ("done", "revise") and not handback:
        service.change_state(session, params, status)


def reserve(engine, params, ready):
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
                record(session, params, "unknown", receipt=turn.receipt)
            return None
        if turn.status != "queued":
            return None
        if not ready:
            record(session, params, "unavailable", receipt={"requests": 0})
            return None
        try:
            docs, accepted = verified(session, run, sequence)
            correction = sequence[-2].reason if len(sequence) > 1 and sequence[-2].status == "revise" else None
            if run.mandate["protocol"] == TEAM_PROTOCOL:
                rejected = [s for s in sequence if s.status == "invalid"]
                previous = (sequence[-2].receipt or {}) if correction else {}
                packet = team.packet(run.mandate, docs, accepted, correction, rejected,
                                     previous.get("unverified"), previous.get("duplicateOf"), previous.get("fieldErrors"))
            else:
                packet = agents.packet(run.mandate, docs, accepted, correction)
        except (Failure, ValueError):
            record(session, params, "withheld", receipt={"requests": 0})
            return None
        session.execute(text("""
            UPDATE inquiry_turn SET status='running', started_at=clock_timestamp()
            WHERE operation_id=:operation
        """), params)
        return packet


def complete(session, params, turn, native, answer, observation, actor, order):
    native["recordHash"] = team.fingerprint(turn.operation_id, turn.actor, answer, observation)
    record(session, params, "done", receipt=native, answer=answer, observation=observation)
    if actor:
        if goals.enabled(order) and turn.step >= order["maxTurns"]:
            service.change_state(session, params, "budget_limited")
            return
        service.enqueue(session, params, turn.step + 1, actor, goals.next_phase(order, answer))
    elif "decision" in answer:
        service.change_state(session, params, answer["decision"]["result"])
    else:
        state = "needs_input" if answer["move"]["action"] == "needs_input" else "answered"
        service.change_state(session, params, state)


def invalid(session, params, turn, native, order, reason, *, correctable=False):
    """Only a known, rejected reply can hand control back. Never replay an uncertain dispatch."""
    guided = goals.enabled(order)
    handback = (
        order["protocol"] == TEAM_PROTOCOL and (guided or correctable) and turn.actor != "lead"
        and native.get("requests") == 1 and order["maxTurns"] - turn.step >= (2 if guided else 1)
    )
    record(session, params, "invalid", receipt=native, reason=reason, handback=handback)
    if handback:
        service.enqueue(session, params, turn.step + 1, "lead")


def receive(engine, params, receipt, *, packet):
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
        truncated = (run.mandate["protocol"] == TEAM_PROTOCOL and receipt.outcome == "invalid"
                     and native.get("truncated") is True)
        if receipt.outcome != "completed" and not truncated:
            if receipt.outcome == "invalid" and goals.enabled(run.mandate):
                invalid(session, params, turn, native, run.mandate, "invalid response")
            else:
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
            if truncated:
                raise UnsupportedClaim("output limit")
            if run.mandate["protocol"] == TEAM_PROTOCOL:
                answer, actor = team.decide(receipt.content or "", run.mandate, docs, accepted)
                if goals.enabled(run.mandate):
                    team.check_offered_action(answer, packet)
                observation = None
            else:
                answer, observation, actor = agents.validate(receipt.content or "", run.mandate, docs, accepted)
        except UnsupportedClaim as exc:
            guided = goals.enabled(run.mandate)
            if guided and native.get("callIssue"):
                native["fieldErrors"] = [native["callIssue"]]
            elif exc.fields:
                native["fieldErrors"] = exc.fields
            if exc.duplicate:
                native["duplicateOf"] = exc.duplicate
            if exc.unverified and run.mandate["protocol"] == TEAM_PROTOCOL:
                native["unverified"] = exc.unverified
            # A known, completed reply can receive a bounded correction.
            # Keep a slot for the lead to conclude. Never repeat a tool or an uncertain request.
            limit = run.mandate.get("maxTurns", MAX_TURNS)
            correctable = len(sequence) == 1 or sequence[-2].status != "revise"
            if run.mandate["protocol"] == TEAM_PROTOCOL and not correctable:
                previous = sequence[-2]
                # A new field or unsupported value can change the feedback.
                # Repeating the same diagnostic would ask for the same repair again.
                changed = previous.reason != str(exc) or guided and any(
                    (previous.receipt or {}).get(key) != native.get(key)
                    for key in ("fieldErrors", "unverified", "duplicateOf")
                )
                correctable = (changed and previous.reason != "evidence gap"
                               and (len(sequence) <= 2 or sequence[-3].status != "revise"))
            reserved = goals.reserve_after(turn) if guided else int(turn.actor != "lead")
            if guided and correctable and goals.repair_stalled(run.mandate, sequence, accepted):
                correctable = False
                native["fieldErrors"] = [*native.get("fieldErrors", []),
                                         "连续修订和操作没有新增依据，已停止这次修订。"]
            if turn.step < limit - reserved and correctable:
                record(session, params, "revise", receipt=native, reason=str(exc))
                service.enqueue(session, params, turn.step + 1, turn.actor, turn.phase)
            elif guided and goals.can_reconsider(run.mandate, sequence, accepted, exc):
                # No draft is promoted to a proposal, history or evidence. The owner
                # can change approach, delegate or submit a supportable conclusion.
                record(session, params, "revise", receipt=native, reason="evidence gap")
                service.enqueue(session, params, turn.step + 1, "lead")
            else:
                # Only terminal, independently checked parts of a public final
                # response. Never retain rejected text or feed a draft back as evidence.
                if turn.actor == "lead" and exc.checked_findings:
                    native["draftFindings"] = exc.checked_findings
                invalid(session, params, turn, native, run.mandate, str(exc), correctable=True)
            return
        except (ValueError, RecursionError, Failure) as exc:
            reason = str(exc) if str(exc) in (
                "repeated query", "unknown evidence", "unknown column", "tool forbidden", "unknown material"
            ) else "invalid action"
            invalid(session, params, turn, native, run.mandate, reason)
            return
        if run.mandate["protocol"] != TEAM_PROTOCOL or answer["move"]["action"] != "call":
            complete(session, params, turn, native, answer, observation, actor, run.mandate)
            return
        # Save the model receipt before leaving the DB lock for a potentially slow tool.
        if turn.receipt is not None:
            return
        query = answer["move"]["query"]
        if query["tool"] == "analysis_job":
            native["job"] = {"state": "queued", "answer": answer,
                             "fingerprint": team.fingerprint(turn.operation_id, run.mandate, answer)}
        session.execute(text("UPDATE inquiry_turn SET receipt=CAST(:receipt AS jsonb) WHERE operation_id=:operation"),
                        {**params, "receipt": json.dumps(native)})
        if "job" in native:
            return
        mandate = run.mandate
    perform_tool(engine, params, turn, native, answer, actor, docs, accepted, mandate)


def perform_tool(engine, params, turn, native, answer, actor, docs, accepted, mandate):
    query = answer["move"]["query"]
    ref = team.next_reference(accepted)
    seen = team.evidence(accepted, personal=query["tool"] != "recall")

    def cancelled():
        with engine.connect() as conn:
            return not conn.scalar(text("""
                SELECT true FROM inquiry_turn WHERE operation_id=:operation AND status='running'
            """), params)

    limits = {"cancelled": cancelled} if query["tool"] == "analysis_job" else {}
    observation = operations.execute(query, docs, seen, ref, mandate["question"], **limits)
    with Session(engine) as session, session.begin():
        run, sequence = lock(session, params)
        if not run or sequence[-1].status != "running":
            return
        try:
            verified(session, run, sequence)
            if not same_json(run.mandate, mandate) or not same_json(sequence[-1].receipt, native):
                raise Failure("task_conflict")
        except (Failure, ValueError):
            record(session, params, "withheld", receipt=native)
            return
        complete(session, params, turn, native, answer, observation, actor, mandate)


def run_analysis_once(engine) -> bool:
    """Claim one already authorized job. The model call and the job share an operation ID."""
    with Session(engine) as session, session.begin():
        params = session.execute(text("""
            SELECT project_id AS project, inquiry_id AS run, operation_id AS operation
            FROM inquiry_turn WHERE status='running' AND receipt->'job'->>'state'='queued'
            ORDER BY created_at LIMIT 1
        """)).mappings().one_or_none()
        if not params:
            return False
        run, sequence = lock(session, params)
        if not run or sequence[-1].status != "running":
            return False
        turn = sequence[-1]
        native = turn.receipt or {}
        job = native.get("job", {})
        if job.get("state") != "queued":
            return False
        mandate = run.mandate
        try:
            docs, accepted = verified(session, run, sequence)
            if (mandate["protocol"] != TEAM_PROTOCOL or not job.get("answer") or
                    job.get("fingerprint") != team.fingerprint(turn.operation_id, mandate, job["answer"])):
                raise Failure("task_conflict")
            answer, actor = team.decide(json.dumps(job["answer"]), mandate, docs, accepted)
            if answer["move"].get("query", {}).get("tool") != "analysis_job":
                raise Failure("task_conflict")
        except (Failure, ValueError):
            record(session, params, "withheld", receipt={k: v for k, v in native.items() if k != "job"})
            return True
        job["state"] = "running"
        session.execute(text("""
            UPDATE inquiry_turn SET receipt=CAST(:receipt AS jsonb), started_at=clock_timestamp()
            WHERE operation_id=:operation
        """), {**params, "receipt": json.dumps(native)})
    perform_tool(engine, params, turn, native, answer, actor, docs, accepted, mandate)
    return True


def run_inquiry_once(engine) -> bool:
    with engine.connect() as conn:
        params = conn.execute(text("""
            SELECT t.project_id AS project, t.inquiry_id AS run, t.operation_id AS operation, t.status,
                   i.mandate->>'protocol' AS protocol
            FROM inquiry_turn t JOIN inquiry i ON i.project_id=t.project_id AND i.id=t.inquiry_id
            WHERE t.status='queued' OR (t.status='running' AND t.started_at < clock_timestamp() - interval '4 minutes'
                   AND t.receipt->'job'->>'state' IS DISTINCT FROM 'queued')
            ORDER BY t.created_at LIMIT 1
        """)).mappings().one_or_none()
    if not params:
        return False
    if params.protocol == TEAM_PROTOCOL:
        provider = calling.active()
        packet = reserve(engine, params, params.status == "queued" and provider.ready())
        if packet:
            receive(engine, params, provider.request(params.operation, packet), packet=packet)
    else:
        executor = default_executor()
        caps = executor.capabilities() if params.status == "queued" else None
        packet = reserve(engine, params, caps and caps.eligible)
        if packet:
            receive(engine, params, executor.discuss(params.operation, *packet, temperature=0), packet=packet)
    return True
