"""Receive one order and reuse the existing artifacts, queue and accepted reports."""

import json
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from spur.coverage import InvalidCSV, check_coverage
from spur.errors import Failure
from spur.materials import ArtifactStore, Upload
from spur.projects import Member
from spur.research import Card, SaveCard
from spur.research.boards import edit, find, key, read_board
from spur.research.runs import Confirm, Decide, End, Export, Preview, Resume, Review, Start, Stop, review
from spur.research.runs.rules import compare, latest, summarize
from spur.research.runs.sources import check_view, records
from spur.tasks import Analysis, Inputs, accept

SCOPE = "project_id=:project AND principal_id=:principal AND study_id=:study"


def read(session: Session, member: Member, study: str, run_id: str | None):
    params = key(member, study)
    read_board(session, params)
    history = session.execute(text(f"""
        SELECT id, created_at FROM study_run WHERE {SCOPE} ORDER BY created_at DESC, id DESC LIMIT 20
    """), params).all()
    result = {"current": None, "history": [{"id": h.id, "at": h.created_at.isoformat()} for h in history]}
    if not run_id and not history:
        return result
    run = session.execute(text(f"""
        SELECT * FROM study_run WHERE {SCOPE} AND id=:run FOR SHARE
    """), {**params, "run": run_id or history[0].id}).mappings().one_or_none()
    if not run:
        raise Failure("not_found")
    result["current"] = {
        "id": run.id, "question": run.question, "minimum": run.minimum, "expected": run.expected,
        "protocol": run.protocol, "version": run.version, "state": run.state, "decision": run.decision,
        "at": run.created_at.isoformat(),
        "checks": [check_view(row, task) for row, task in records(session, member, study, run.id)],
        "turns": list(review.history(session, {**params, "run": run.id})),
    }
    active = result["current"]
    active["summary"] = summarize(active["checks"], run.minimum)
    active["followUp"] = follow_up(run, active["checks"])
    return result


def register(store: ArtifactStore, kind: str, source: str, content: str):
    upload = Upload(kind=kind, source=source, data=content.encode())
    # The entire order, including the registration receipts, commits or rolls back together.
    return store.register(upload.intent(uuid4().hex), upload)["rev"]


def submit_check(session: Session, member: Member, params: dict, name: str, position: int,
                 expected: str, data: Export, version=1, change=None):
    store = ArtifactStore(session, member)
    inputs = Inputs(
        expected=expected,
        predictions=register(store, "predictions", name + " · 短答导出", data.predictions),
        log=register(store, "log", name + " · 导出日志", data.log),
    )
    question = f"{name}的题号齐了吗？" if version == 1 else f"换成第 {version} 版后，{name}的题号齐了吗？"
    analysis = Analysis(kind="coverage_diagnosis", question=question, inputs=inputs)
    task = accept(session, member, analysis.intent(uuid4().hex), analysis, params["run"], study=params["study"])
    session.execute(text("""
        INSERT INTO run_check (project_id, run_id, position, name, version, task_id, change)
        VALUES (:project, :run, :position, :name, :version, :task, CAST(:change AS jsonb))
    """), {**params, "position": position, "name": name, "task": task["taskId"],
           "version": version, "change": json.dumps(change) if change else None})


def start(session: Session, member: Member, params: dict, cmd: Start):
    if not member.can_register:
        raise Failure("forbidden")
    old = session.scalar(text(f"SELECT request_digest FROM study_run WHERE {SCOPE} AND id=:run"), params)
    if old:
        if old != cmd.digest:
            raise Failure("idempotency_conflict")
        list(records(session, member, params["study"], cmd.id, analyze=True))
        return {"id": cmd.id}
    if session.scalar(text(f"""
        SELECT true FROM study_run WHERE project_id=:project
          AND (id=:run OR (principal_id=:principal AND study_id=:study AND state <> 'closed')) LIMIT 1
    """), params):
        raise Failure("task_conflict")
    try:
        manifest = check_coverage("", cmd.expected.encode(), "", b"id,score\n")
    except InvalidCSV:
        raise Failure("invalid_request") from None
    count = manifest["expectedCount"]
    if (not cmd.minimum <= count <= 200 or len({g.name.strip() for g in cmd.groups}) != len(cmd.groups)
            or any(len(item) > 64 for item in manifest["missing"])):
        raise Failure("invalid_request")
    session.execute(text("""
        INSERT INTO study_run (project_id, principal_id, study_id, id, request_digest, protocol,
                               question, minimum, expected)
        VALUES (:project, :principal, :study, :run, :digest, :protocol, :question, :minimum, :expected)
    """), {**params, "digest": cmd.digest, "protocol": cmd.protocol, "question": cmd.question,
           "minimum": cmd.minimum, "expected": count})
    expected = register(ArtifactStore(session, member), "expected", "短答题号清单", cmd.expected)
    for i, group in enumerate(cmd.groups):
        submit_check(session, member, params, group.name, i, expected, group)
    return {"id": cmd.id}


def replace(session: Session, member: Member, params: dict, run, checks, cmd: Preview):
    if not member.can_register:
        raise Failure("forbidden")
    confirmed = isinstance(cmd, Confirm)
    if confirmed:
        if cmd.digest != cmd.fingerprint:
            raise Failure("task_conflict")
        if any(c["change"] and c["change"]["digest"] == cmd.digest for c in checks):
            return {"id": cmd.id}
    base = next((c for c in latest(checks) if c["taskId"] == cmd.taskId), None)
    if not base or run.version != cmd.version or run.state not in ("needs_input", "ready"):
        raise Failure("task_conflict")
    files, _ = ArtifactStore(session, member).analysis_inputs(base["inputs"])
    change = compare(base["result"], files, cmd)
    if not confirmed:
        return change
    submit_check(session, member, params, base["name"], base["position"],
                 base["inputs"]["expected"], cmd, run.version + 1, change)
    session.execute(text("""
        UPDATE study_run SET version=version+1, state='checking' WHERE project_id=:project AND id=:run
    """), params)
    return {"id": cmd.id}


def follow_up(run, checks):
    summary = summarize(checks, run.minimum)
    if run.state != "ready" or not summary or not summary["below"] or summary["conflicts"]:
        return None
    group = min(latest(checks), key=lambda c: c["result"]["parsed"])
    missing = [row["id"] for row in group["result"]["failed"]]
    selected = "、".join(missing[:40]) + (" 等" if len(missing) > 40 else "")
    return {
        "title": f"回查{group['name']}的 {len(missing)} 道原答",
        "detail": f"{selected} 有记录，但没能读出主答案。\n"
                  "找回这些题的原答，逐条区分原答缺失、格式不符和解析程序漏读。保留原答与行号。",
        "owner": "data", "kind": "原答回查", "taskId": group["taskId"],
    }


def decide(session, member, params, run, checks, cmd, board, revision):
    if cmd.version != run.version:
        raise Failure("task_conflict")
    if run.decision and run.decision["choice"] == cmd.choice:
        return {"id": run.id}
    if run.state not in ("needs_input", "ready"):
        raise Failure("task_conflict")
    card_id = None
    assignment = None
    if cmd.choice == "follow_up":
        task = follow_up(run, checks)
        if not task:
            raise Failure("task_conflict")
        card_id = uuid4().hex
        card = Card(id=card_id, **task, stage="todo", runId=run.id)
        assignment = {"owner": card.owner, "name": find(board["agents"], card.owner)["name"], "title": card.title}
        edit(session, member, params["study"], SaveCard(type="card", revision=revision, card=card), run_id=run.id)
    decision = {
        "by": member.principal, "choice": cmd.choice, "cardId": card_id, "assignment": assignment,
        "at": session.scalar(text("SELECT clock_timestamp()")).isoformat(),
        "version": run.version, "tasks": [c["taskId"] for c in latest(checks)],
        "summary": summarize(checks, run.minimum),
    }
    session.execute(text("""
        UPDATE study_run SET decision=CAST(:decision AS jsonb), state='closed'
        WHERE project_id=:project AND id=:run
    """), {**params, "decision": json.dumps(decision)})
    return {"id": run.id}


def execute(session: Session, member: Member, study: str, cmd):
    params = {**key(member, study), "run": cmd.id}
    board, revision = read_board(session, params, write=cmd.action != "preview")
    if isinstance(cmd, Start):
        return start(session, member, params, cmd)
    run = session.execute(text(f"""
        SELECT * FROM study_run WHERE {SCOPE} AND id=:run FOR UPDATE
    """), params).mappings().one_or_none()
    if not run:
        raise Failure("not_found")
    if isinstance(cmd, End):
        if run.version != cmd.version:
            raise Failure("task_conflict")
        if run.state == "closed":
            if run.decision["choice"] != "end":
                raise Failure("task_conflict")
            return {"id": run.id}
        if run.state == "reviewing":
            review.change(session, member, params, board, run, Stop(action="stop", id=cmd.id, version=cmd.version))
        session.execute(text("""
            UPDATE study_run SET state='closed', decision=jsonb_build_object(
                'choice','end','by',principal_id,'version',version,'at',clock_timestamp()
            ) WHERE project_id=:project AND id=:run
        """), params)
        return {"id": run.id}
    if isinstance(cmd, (Review, Stop, Resume)):
        return review.change(session, member, params, board, run, cmd)
    checks = [check_view(c, t) for c, t in records(session, member, study, run.id, analyze=True)]
    if isinstance(cmd, Decide):
        return decide(session, member, params, run, checks, cmd, board, revision)
    return replace(session, member, params, run, checks, cmd)
