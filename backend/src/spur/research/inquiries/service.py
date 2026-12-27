"""Start, inspect or stop an inquiry without initiating model calls on the web process."""

import json
import re
from uuid import uuid4

from sqlalchemy import text

from spur.model_access import binding, destination_matches, public_destination
from spur.errors import Failure
from spur.research import skills
from spur.research.boards import key, read_board
from spur.research.inquiries import (
    GOAL_CONSENT, MAX_TURNS, PROTOCOL, TEAM_PROTOCOL, Resume, Start, TeamStart, calling, delivery, goals, graph, provenance, sandbox, sources, tables,
)
from spur.research.inquiries.grounding import bound_conflicts, causal_wording, cited_rows, code_checks, source_check, value_checks
from spur.research.toolbox import NETWORK, selection

SCOPE = "project_id=:project AND principal_id=:principal AND study_id=:study"
ORDER = "project_id=:project AND inquiry_id=:run"
MANDATE_MATCH = "mandate_sha256 = sha256(convert_to(mandate::text, 'UTF8'))"


def lookup(session, params, *, write=False):
    run = session.execute(text(f"""
        SELECT *, {MANDATE_MATCH} AS mandate_matches FROM inquiry WHERE {SCOPE} AND id=:run
    """ + (" FOR UPDATE" if write else " FOR SHARE")), params).mappings().one_or_none()
    if not run:
        raise Failure("not_found")
    return run


def turns(session, params):
    return session.execute(text(f"""
        SELECT * FROM inquiry_turn WHERE {ORDER} ORDER BY step
    """), params).mappings().all()


def enqueue(session, params, step, actor, phase="work"):
    session.execute(text("""
        INSERT INTO inquiry_turn (project_id, inquiry_id, step, operation_id, actor, phase)
        VALUES (:project,:run,:step,:operation,:actor,:phase)
    """), {**params, "step": step, "operation": uuid4().hex, "actor": actor, "phase": phase})


def change_state(session, params, state):
    session.execute(text("""
        UPDATE inquiry SET state=:state WHERE project_id=:project AND id=:run
    """), {**params, "state": state})


def team_scope(roster, cmd):
    if not cmd.scopes.keys() <= roster.keys():
        raise Failure("invalid_request")
    scopes = {}
    for identifier, agent in roster.items():
        allowed = selection(agent)
        requested = cmd.scopes.get(identifier, allowed)
        if not set(requested) <= set(allowed):
            raise Failure("invalid_request")
        scopes[identifier] = [name for name in requested if cmd.online or name not in NETWORK]
    if not cmd.materials and not any("literature" in names for names in scopes.values()):
        raise Failure("invalid_request")
    return scopes


def start(session, member, params, board, revision, cmd):
    if not member.can_register:
        raise Failure("forbidden")
    existing = session.execute(text(f"""
        SELECT *, {MANDATE_MATCH} AS mandate_matches FROM inquiry WHERE {SCOPE} AND id=:run FOR SHARE
    """), params).mappings().one_or_none()
    if existing:
        if not existing.mandate_matches:
            raise Failure("task_conflict")
        if existing.request_digest != cmd.digest:
            raise Failure("idempotency_conflict")
        sources.load(session, member, existing, analyze=True)
        return
    if revision != cmd.revision or session.scalar(text(f"""
        SELECT true FROM inquiry WHERE {SCOPE} AND state IN ('running','unavailable')
    """), params):
        raise Failure("task_conflict")
    roster = {a["id"]: a for a in board["agents"]}
    if not destination_matches(cmd.modelBinding) or (cmd.modelBinding and not isinstance(cmd, TeamStart)):
        raise Failure("task_conflict")
    options = {}
    if isinstance(cmd, TeamStart):
        scopes = team_scope(roster, cmd)
        options = {
            "protocol": TEAM_PROTOCOL, "question": cmd.focus or board["goal"], "goal": board["goal"],
            "maxTurns": cmd.maxTurns, "maxCalls": cmd.maxCalls, "online": cmd.online, "scopes": scopes,
            "skillVersions": skills.versions() if any("read_skill" in scope for scope in scopes.values()) else {},
            "calling": cmd.calling, "deliverables": cmd.deliverables, "resultContract": "findings/v1",
            **calling.active().binding(),
        }
        if cmd.consent == GOAL_CONSENT:
            options["criteria"] = goals.clauses(options["question"])
            options["maxIdle"] = cmd.maxIdle
        if any({"python", "analysis_job", "test_rule"}.intersection(names) for names in scopes.values()):
            options["analysisImage"] = sandbox.IMAGE
    elif any(a.get("tools") is not None for a in roster.values()):
        # A legacy start must never bypass a saved tool restriction.
        raise Failure("invalid_request")
    parent = lookup(session, params | {"run": cmd.parent}) if cmd.parent else None
    if parent:
        if not parent.mandate_matches:
            raise Failure("task_conflict")
        sources.load(session, member, parent, analyze=True)
    materials, authority = sources.register(session, member, cmd, parent)
    mandate = {
        "protocol": PROTOCOL, "consent": cmd.consent, "title": board["title"], "question": board["goal"],
        "roster": roster, "sources": materials, "authority": authority,
        "revision": revision, **binding(), **options,
    }
    if cmd.modelBinding:
        mandate["modelUrl"] = public_destination()["modelUrl"]
    created = session.scalar(text("""
        INSERT INTO inquiry (project_id, principal_id, study_id, id, parent_id, request_digest, mandate, mandate_sha256)
        SELECT :project, :principal, :study, :run, :parent, :digest, payload, sha256(convert_to(payload::text, 'UTF8'))
        FROM (SELECT CAST(:mandate AS jsonb) AS payload) AS bound_order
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
        if (not run.mandate_matches or run.state != "unavailable" or last.status != "unavailable"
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
                receipt=CASE WHEN status <> 'running' THEN jsonb_build_object('requests',0) ELSE receipt END
            WHERE {ORDER} AND status IN ('queued','running','unavailable')
        """), params)
        change_state(session, params, "stopped")
    return {"id": cmd.id}


def describe(turn, roster):
    actor = roster[turn.actor]
    receipt = turn.receipt or {}
    trace = {k: v for k in ("requestSha256", "responseSha256", "recordHash")
             if isinstance(v := receipt.get(k), str) and re.fullmatch("[0-9a-f]{64}", v)}
    job = None
    if task := receipt.get("job"):
        state = task["state"] if turn.status == "running" else turn.status
        if turn.status == "done" and (turn.observation or {}).get("error"):
            state = "failed"
        job = {"state": state, "code": task["answer"]["move"]["query"]["code"]}
    return {
        "step": turn.step, "actor": turn.actor, "name": actor["name"], "role": actor["role"],
        **({"phase": "review"} if turn.phase == "review" else {}),
        "avatar": actor["avatar"], "operationId": turn.operation_id, "status": turn.status,
        "answer": turn.answer, "observation": turn.observation, "reason": turn.reason,
        **({"job": job} if job else {}),
        **({"trace": trace} if trace else {}),
        **({"functionCall": receipt["functionCall"]} if receipt.get("functionCall") else {}),
        "requests": receipt.get("requests"), "inputTokens": receipt.get("prompt_eval_count"),
        **({"unverified": receipt["unverified"]} if receipt.get("unverified") else {}),
        **({"fieldErrors": receipt["fieldErrors"]} if receipt.get("fieldErrors") else {}),
        **({"draftFindings": receipt["draftFindings"]} if turn.status == "invalid" and receipt.get("draftFindings") else {}),
        **({"duplicateOf": receipt["duplicateOf"]} if receipt.get("duplicateOf") else {}),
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
    docs = sources.load(session, member, run, analyze=False)
    order = run.mandate
    result["current"] = {
        "id": run.id, "state": run.state, "at": run.created_at.isoformat(), "parent": run.parent_id,
        "question": order["question"], "title": order["title"], "revision": order["revision"],
        "sources": order["sources"], "protocol": order["protocol"], "model": order["model"],
        "maxTurns": order.get("maxTurns", MAX_TURNS),
        "turns": [describe(t, order["roster"]) for t in turns(session, params)],
    }
    if order["protocol"] == TEAM_PROTOCOL:
        result["current"]["modelDigest"] = order["digest"]
        if "modelUrl" in order:
            result["current"]["modelUrl"] = order["modelUrl"]
        if goals.enabled(order):
            steps = result["current"]["turns"]
            goal = goals.objective(order, (s["answer"] for s in steps))
            if run.state != "running":
                goal["status"] = run.state
            elif steps[-1].get("phase") == "review":
                goal["status"] = "reviewing"
            result["current"]["objective"] = goal
        if "resultContract" in order:
            result["current"]["resultContract"] = order["resultContract"]
        if "analysisImage" in order:
            result["current"]["analysisImage"] = order["analysisImage"]
        if "calling" in order:
            result["current"].update(calling=order["calling"], provider=order["provider"],
                                     skillVersions=order.get("skillVersions", {}))
        observations = {}
        for step in result["current"]["turns"]:
            if obs := step["observation"]:
                observations[obs["id"]] = obs
                if flags := code_checks([obs], docs):
                    step["codeChecks"] = flags
            move = (step["answer"] or {}).get("move", {})
            if "cites" in move:
                cited = [observations[k] for k in move["cites"] if k in observations]
                if cited and all(o.get("originalQuery", o["query"])["tool"] == "inspect" for o in cited):
                    step["profileOnly"] = True
                if kinds := {o["id"]: o["provenance"]["kind"] for o in cited if o.get("provenance")}:
                    step["evidenceKinds"] = kinds
                if counts := tables.distributions(cited):
                    step["distributions"] = counts
                claim = move.get("summary", move.get("finding", ""))
                if causal_wording(claim):
                    step["causalityReview"] = True
                step["references"] = cited_rows(claim, cited, docs)
                if checks := value_checks(claim, cited):
                    step["valueChecks"] = checks
                if warnings := bound_conflicts(claim, cited):
                    step["reviewFlags"] = warnings
                if checks := graph.attribute_checks(cited):
                    step["attributeChecks"] = checks
                if flags := code_checks(cited, docs):
                    step["codeChecks"] = flags
                if checked := source_check(step["references"], docs):
                    step["sourceCheck"] = checked
        if "calling" in order:
            result["current"]["coverage"] = provenance.coverage(docs, observations)
        if "deliverables" in order:
            answers = (t["answer"] for t in result["current"]["turns"])
            result["current"]["delivery"] = delivery.status(order, answers, observations)
            if goals.enabled(order):
                result["current"]["objective"]["missing"] = result["current"]["delivery"]["missing"]
        result["current"].update(
            scopes=order["scopes"], online=order["online"], goal=order["goal"], maxCalls=order.get("maxCalls", 5),
            members=[{k: a[k] for k in ("id", "name", "avatar", "role")} for a in order["roster"].values()],
        )
    return result


def original(session, member, study, run_id, source):
    run = lookup(session, {**key(member, study), "run": run_id})
    docs = sources.load(session, member, run, analyze=False)
    if source not in docs:
        raise Failure("not_found")
    meta = next(m for m in run.mandate["sources"] if m["id"] == source)
    return {"rev": meta["rev"], "text": docs[source].text}
