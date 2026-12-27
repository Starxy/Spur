"""One recorded operation per model request. Only a new, valid observation can queue the next."""

import json
from uuid import uuid4

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from spur.acceptance import same_json
from spur.diagnosis.executor import default_executor
from spur.model_access import OLLAMA_PROVIDER, binding, destination_matches
from spur.errors import Failure
from spur.materials import ArtifactStore
from spur.projects import member_for
from spur.research.boards import find
from spur.research.runs import Resume, Stop, agents
from spur.research.runs.rules import latest, summarize
from spur.research.runs.sources import check_view, records

KEY = "project_id=:project AND run_id=:run AND version=:version"


def turns(session, params):
    return session.execute(text(f"""
        SELECT * FROM run_turn WHERE {KEY} ORDER BY step
    """), params).mappings().all()


def history(session, params):
    rows = session.execute(text("""
        SELECT * FROM run_turn WHERE project_id=:project AND run_id=:run ORDER BY version, step
    """), params).mappings()
    for row in rows:
        if row.step == 1:
            mandate = row.mandate
        actor = mandate["roster"][row.actor]
        receipt = row.receipt or {}
        yield {
            "version": row.version, "step": row.step, "actor": row.actor, "name": actor["name"],
            "role": actor["role"], "avatar": actor["avatar"], "status": row.status,
            "tool": row.tool, "observation": row.observation, "answer": row.answer,
            "question": mandate["question"], "model": mandate["model"], "operationId": row.operation_id,
            "requests": receipt.get("requests"), "inputTokens": receipt.get("prompt_eval_count"),
            "outputTokens": receipt.get("eval_count"),
            "at": (row.finished_at or row.started_at or row.created_at).isoformat(),
        }


def enqueue(session, params, step, tool, observation, mandate=None):
    actor = "lead" if tool == "counts" else agents.TOOLS[tool][0]
    session.execute(text("""
        INSERT INTO run_turn (project_id, run_id, version, step, operation_id, mandate, actor, tool, observation)
        VALUES (:project,:run,:version,:step,:operation,CAST(:mandate AS jsonb),:actor,:tool,CAST(:data AS jsonb))
    """), {**params, "step": step, "operation": uuid4().hex, "actor": actor, "tool": tool,
           "data": json.dumps(observation), "mandate": json.dumps(mandate) if mandate else None})


def verified(session, member, run):
    """Recheck permissions and reproduce the counts before sharing them or accepting a response."""
    if not member.can_analyze:
        raise Failure("forbidden")
    pairs = list(records(session, member, run.study_id, run.id, analyze=True))
    checks = latest([check_view(c, t) for c, t in pairs])
    summary = summarize(checks, run.minimum)
    if not summary or summary["conflicts"]:
        raise Failure("task_conflict")
    authorities = {}
    for c in checks:
        _, authority = ArtifactStore(session, member).analysis_inputs(c["inputs"])
        authorities[c["taskId"]] = authority
    return checks, authorities


def change(session, member, params, board, run, cmd):
    if run.version != cmd.version:
        raise Failure("task_conflict")
    params = {**params, "version": run.version}
    previous = turns(session, params)
    if isinstance(cmd, Resume):
        if (run.state != "ready" or not previous or previous[-1].operation_id != cmd.operationId
                or previous[-1].status != "unavailable" or previous[-1].receipt != {"requests": 0}):
            raise Failure("task_conflict")
        basis(session, run, previous)
        session.execute(text("""
            UPDATE run_turn SET status='queued', finished_at=NULL, receipt=NULL WHERE operation_id=:operation
        """), {"operation": cmd.operationId})
        session.execute(text("""
            UPDATE study_run SET state='reviewing' WHERE project_id=:project AND id=:run
        """), params)
        return {"id": run.id}
    if isinstance(cmd, Stop):
        if not previous:
            raise Failure("task_conflict")
        if run.state == "reviewing":
            session.execute(text(f"""
                UPDATE run_turn SET status='stopped', finished_at=clock_timestamp(),
                    receipt=CASE WHEN status='queued' THEN jsonb_build_object('requests',0) END
                WHERE {KEY} AND status IN ('queued','running')
            """), params)
            finish(session, params)
        return {"id": run.id}
    if previous:
        original = previous[0].mandate
        if original["question"] != cmd.question or original["purpose"] != cmd.purpose:
            raise Failure("task_conflict")
        return {"id": run.id}
    if run.state != "ready":
        raise Failure("task_conflict")
    if not destination_matches(cmd.modelBinding) or (cmd.consent == "local_team_5" and cmd.modelBinding):
        raise Failure("task_conflict")
    checks, authorities = verified(session, member, run)
    if cmd.purpose == "prioritize" and all(c["result"]["parsed"] >= run.minimum for c in checks):
        raise Failure("task_conflict")
    mandate = {
        "question": cmd.question, "purpose": cmd.purpose, "consent": cmd.consent, "goal": run.question,
        **binding(), "authority": authorities,
        "roster": {a: find(board["agents"], a) for a in ("lead", "stats", "data", "review")},
    }
    session.execute(text("""
        UPDATE study_run SET state='reviewing' WHERE project_id=:project AND id=:run
    """), params)
    enqueue(session, params, 1, "counts", agents.observe("counts", checks, run.minimum), mandate)
    return {"id": run.id}


def finish(session, params):
    session.execute(text("""
        UPDATE study_run SET state='ready'
        WHERE project_id=:project AND id=:run AND version=:version AND state='reviewing'
    """), params)


def lock(session, params):
    return session.execute(text("""
        SELECT * FROM study_run WHERE project_id=:project AND id=:run AND version=:version
            AND state='reviewing' FOR UPDATE
    """), params).mappings().one_or_none()


def basis(session, run, sequence):
    first = sequence[0].mandate
    member = member_for(session, run.project_id, run.principal_id)
    checks, authority = verified(session, member, run)
    identity = binding()
    if (authority != first["authority"] or first["digest"] != identity["digest"] or first["model"] != identity["model"]
            or first.get("provider", OLLAMA_PROVIDER) != identity["provider"] or first["goal"] != run.question
            or first["consent"] not in ("local_team_5", "team_review_5")
            or (first["consent"] == "local_team_5" and identity["provider"] != OLLAMA_PROVIDER)):
        raise Failure("task_conflict")
    for turn in sequence:
        if not same_json(turn.observation, agents.observe(turn.tool, checks, run.minimum)):
            raise Failure("task_conflict")
    return checks


def record(session, params, status, *, receipt=None, answer=None):
    session.execute(text("""
        UPDATE run_turn SET status=:status, receipt=CAST(:receipt AS jsonb),
            answer=CAST(:answer AS jsonb), finished_at=clock_timestamp()
        WHERE operation_id=:operation AND status IN ('queued','running')
    """), {**params, "status": status, "answer": json.dumps(answer) if answer else None,
           "receipt": json.dumps(receipt) if receipt is not None else None})
    if not answer or answer["action"] == "finish":
        finish(session, params)


def reserve(engine, params, caps):
    with Session(engine) as session, session.begin():
        run = lock(session, params)
        if not run:
            return None
        sequence = turns(session, params)
        turn = sequence[-1]
        if turn.operation_id != params["operation"]:
            return None
        if turn.status == "running":
            # A crashed worker may have sent a request. Never redeliver it based on time alone.
            expired = session.scalar(text("""
                SELECT started_at < clock_timestamp() - interval '4 minutes'
                FROM run_turn WHERE operation_id=:operation
            """), params)
            if expired:
                record(session, params, "unknown")
            return None
        if turn.status != "queued":
            return None
        if not caps or not caps.eligible:
            record(session, params, "unavailable", receipt={"requests": 0})
            return None
        try:
            basis(session, run, sequence)
            packet = agents.packet(sequence)
        except (Failure, ValueError):
            record(session, params, "withheld", receipt={"requests": 0})
            return None
        session.execute(text("""
            UPDATE run_turn SET status='running', started_at=clock_timestamp() WHERE operation_id=:operation
        """), params)
        return packet


def receive(engine, params, receipt, schema):
    with Session(engine) as session, session.begin():
        run = lock(session, params)
        native = receipt.native | {"requests": receipt.requests}
        if not run:
            # Stop affects future work. A late receipt only accounts for the past call.
            session.execute(text("""
                UPDATE run_turn SET receipt=CAST(:receipt AS jsonb)
                WHERE operation_id=:operation AND status IN ('stopped','unknown') AND receipt IS NULL
            """), {**params, "receipt": json.dumps(native)})
            return
        sequence = turns(session, params)
        turn = sequence[-1]
        if turn.operation_id != params["operation"] or turn.status != "running":
            return
        if receipt.operation_id != turn.operation_id:
            record(session, params, "unknown")
            return
        if receipt.outcome != "completed":
            record(session, params, receipt.outcome, receipt=native)
            return
        try:
            if receipt.requests != 1:
                raise ValueError("invalid request count")
            answer = agents.validate(receipt.content or "", schema, sequence)
        except (ValueError, RecursionError, Failure):
            record(session, params, "invalid", receipt=native)
            return
        try:
            checks = basis(session, run, sequence)
        except Failure:
            record(session, params, "withheld", receipt=native)
            return
        record(session, params, "done", receipt=native, answer=answer)
        if answer["action"] != "finish":
            tool = "counts" if answer["action"] == "report" else answer["action"]
            enqueue(session, params, turn.step + 1, tool, agents.observe(tool, checks, run.minimum))


def run_review_once(engine: Engine) -> bool:
    with engine.connect() as conn:
        params = conn.execute(text("""
            SELECT project_id AS project, run_id AS run, version, operation_id AS operation, status
            FROM run_turn WHERE status='queued'
               OR (status='running' AND started_at < clock_timestamp() - interval '4 minutes')
            ORDER BY created_at LIMIT 1
        """)).mappings().one_or_none()
    if not params:
        return False
    executor = default_executor()
    caps = executor.capabilities() if params.status == "queued" else None
    packet = reserve(engine, params, caps)
    if packet:
        messages, schema = packet
        receipt = executor.discuss(params.operation, messages, schema)
        receive(engine, params, receipt, schema)
    return True
