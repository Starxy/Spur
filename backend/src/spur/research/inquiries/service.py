"""Start, inspect or stop an inquiry without initiating model calls on the web process."""

import json
from uuid import uuid4

from sqlalchemy import text

from spur.diagnosis.executor import DIGEST, MODEL
from spur.errors import Failure
from spur.research.boards import key, read_board
from spur.research.inquiries import MAX_TURNS, PROTOCOL, Resume, Start, sources

SCOPE = "project_id=:project AND principal_id=:principal AND study_id=:study"
ORDER = "project_id=:project AND inquiry_id=:run"


def lookup(session, params, *, write=False):
    run = session.execute(text(f"""
        SELECT * FROM inquiry WHERE {SCOPE} AND id=:run
    """ + (" FOR UPDATE" if write else " FOR SHARE")), params).mappings().one_or_none()
    if not run:
        raise Failure("not_found")
    return run


def turns(session, params):
    return session.execute(text(f"""
        SELECT * FROM inquiry_turn WHERE {ORDER} ORDER BY step
    """), params).mappings().all()


def enqueue(session, params, step, actor):
    session.execute(text("""
        INSERT INTO inquiry_turn (project_id, inquiry_id, step, operation_id, actor)
        VALUES (:project,:run,:step,:operation,:actor)
    """), {**params, "step": step, "operation": uuid4().hex, "actor": actor})


def change_state(session, params, state):
    session.execute(text("""
        UPDATE inquiry SET state=:state WHERE project_id=:project AND id=:run
    """), {**params, "state": state})


def start(session, member, params, board, revision, cmd):
    if not member.can_register:
        raise Failure("forbidden")
    existing = session.execute(text(f"""
        SELECT * FROM inquiry WHERE {SCOPE} AND id=:run FOR SHARE
    """), params).mappings().one_or_none()
    if existing:
        if existing.request_digest != cmd.digest:
            raise Failure("idempotency_conflict")
        sources.load(session, member, existing, analyze=True)
        return
    if revision != cmd.revision or session.scalar(text(f"""
        SELECT true FROM inquiry WHERE {SCOPE} AND state IN ('running','unavailable')
    """), params):
        raise Failure("task_conflict")
    parent = lookup(session, params | {"run": cmd.parent}) if cmd.parent else None
    if parent:
        sources.load(session, member, parent, analyze=True)
    materials, authority = sources.register(session, member, cmd, parent)
    mandate = {
        "protocol": PROTOCOL, "consent": cmd.consent, "title": board["title"], "question": board["goal"],
        "roster": {a["id"]: a for a in board["agents"]}, "sources": materials, "authority": authority,
        "revision": revision, "model": MODEL, "digest": DIGEST,
    }
    created = session.scalar(text("""
        INSERT INTO inquiry (project_id, principal_id, study_id, id, parent_id, request_digest, mandate)
        VALUES (:project, :principal, :study, :run, :parent, :digest, CAST(:mandate AS jsonb))
        ON CONFLICT DO NOTHING RETURNING true
    """), {**params, "parent": cmd.parent, "digest": cmd.digest, "mandate": json.dumps(mandate)})
    if not created:
        raise Failure("task_conflict")
    for index, material in enumerate(materials, 1):
        session.execute(text("""
            INSERT INTO inquiry_source (project_id, inquiry_id, position, rev)
            VALUES (:project,:run,:position,:rev)
        """), {**params, "position": index, "rev": material["rev"]})
    enqueue(session, params, 1, "lead")


def execute(session, member, study, cmd):
    params = {**key(member, study), "run": cmd.id}
    if isinstance(cmd, Start):
        board, revision = read_board(session, params, write=True)
        start(session, member, params, board, revision, cmd)
        return {"id": cmd.id}
    run = lookup(session, params, write=True)
    if isinstance(cmd, Resume):
        last = turns(session, params)[-1]
        if (run.state != "unavailable" or last.status != "unavailable"
                or last.operation_id != cmd.operationId or last.receipt != {"requests": 0}):
            raise Failure("task_conflict")
        sources.load(session, member, run, analyze=True)
        session.execute(text("""
            UPDATE inquiry_turn SET status='queued', receipt=NULL, finished_at=NULL, reason=NULL
            WHERE operation_id=:operation
        """), {"operation": cmd.operationId})
        change_state(session, params, "running")
    elif run.state in ("running", "unavailable"):
        session.execute(text(f"""
            UPDATE inquiry_turn SET status='stopped', finished_at=clock_timestamp(),
                receipt=CASE WHEN status <> 'running' THEN jsonb_build_object('requests',0) END
            WHERE {ORDER} AND status IN ('queued','running','unavailable')
        """), params)
        change_state(session, params, "stopped")
    return {"id": cmd.id}


def describe(turn, roster):
    actor = roster[turn.actor]
    receipt = turn.receipt or {}
    return {
        "step": turn.step, "actor": turn.actor, "name": actor["name"], "role": actor["role"],
        "avatar": actor["avatar"], "operationId": turn.operation_id, "status": turn.status,
        "answer": turn.answer, "observation": turn.observation, "reason": turn.reason,
        "requests": receipt.get("requests"), "inputTokens": receipt.get("prompt_eval_count"),
        "outputTokens": receipt.get("eval_count"),
        "at": (turn.finished_at or turn.started_at or turn.created_at).isoformat(),
    }


def read(session, member, study, run_id):
    params = key(member, study)
    read_board(session, params)
    history = session.execute(text(f"""
        SELECT id, state, created_at FROM inquiry WHERE {SCOPE} ORDER BY created_at DESC, id DESC LIMIT 20
    """), params).all()
    result = {
        "current": None,
        "history": [{"id": h.id, "state": h.state, "at": h.created_at.isoformat()} for h in history],
    }
    if not run_id and not history:
        return result
    params["run"] = run_id or history[0].id
    run = lookup(session, params)
    sources.load(session, member, run, analyze=False)
    order = run.mandate
    result["current"] = {
        "id": run.id, "state": run.state, "at": run.created_at.isoformat(), "parent": run.parent_id,
        "question": order["question"], "title": order["title"], "revision": order["revision"],
        "sources": order["sources"], "protocol": order["protocol"], "model": order["model"],
        "maxTurns": MAX_TURNS, "turns": [describe(t, order["roster"]) for t in turns(session, params)],
    }
    return result


def original(session, member, study, run_id, source):
    run = lookup(session, {**key(member, study), "run": run_id})
    docs = sources.load(session, member, run, analyze=False)
    if source not in docs:
        raise Failure("not_found")
    meta = next(m for m in run.mandate["sources"] if m["id"] == source)
    return {"rev": meta["rev"], "text": docs[source].text}
