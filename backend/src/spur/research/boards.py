"""Small editable boards. Lock the owner's revision and apply one intentional change."""

import json
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from spur.errors import Failure
from spur.projects import Member
from spur.research import (
    Adopt, Archive, Card, EditGoal, MoveCard, NewStudy, SaveAgent, SaveCard,
    example_board, legacy_board, new_board,
)
from spur.research.scikg import SCIKG, scikg_board
from spur.tasks import get_task, recent_tasks

VESSEL = "vessel"
EXAMPLES = {SCIKG: scikg_board, VESSEL: example_board, "R17": legacy_board}


def key(member: Member, study: str) -> dict:
    return {**member.scope, "study": study}


def find(rows, identifier):
    for row in rows:
        if row["id"] == identifier:
            return row
    raise Failure("invalid_request")


def insert(session: Session, params: dict, board: dict) -> bool:
    return bool(session.scalar(text("""
        INSERT INTO research_space(project_id, principal_id, id, board)
        VALUES (:project, :principal, :study, CAST(:board AS jsonb))
        ON CONFLICT DO NOTHING RETURNING true
    """), {**params, "board": json.dumps(board)}))


def ensure_example(session: Session, params: dict):
    # Examples are virtual until the first explicit write. Reads never seed data.
    if example := EXAMPLES.get(params["study"]):
        insert(session, params, example())


def read_board(session: Session, params: dict, *, write=False) -> tuple[dict, int]:
    if write:
        ensure_example(session, params)
    result = session.execute(text("""
        SELECT board, revision FROM research_space
        WHERE project_id=:project AND principal_id=:principal AND id=:study
    """ + (" FOR UPDATE" if write else " FOR SHARE")), params).one_or_none()
    if result:
        return result.board, result.revision
    if example := EXAMPLES.get(params["study"]):
        return example(), 1
    raise Failure("not_found")


def studies(session: Session, member: Member):
    rows = session.execute(text("""
        SELECT id, board->>'title' AS title FROM research_space
        WHERE project_id=:project AND principal_id=:principal ORDER BY created_at, id
    """), member.scope)
    names = {study: create()["title"] for study, create in EXAMPLES.items()}
    names.update({row.id: row.title for row in rows})
    return [{"id": i, "title": name} for i, name in names.items()]


def evidence(session: Session, member: Member, study: str, task_id: str, *, analyze=False) -> dict:
    task = get_task(session, member, task_id, for_analysis=analyze, study=study)
    if not task["report"]:
        raise Failure("task_conflict")
    return task


def reports(session: Session, member: Member, study: str, linked: set[str]):
    # Keep older sources addressable when their cards or discussions are visible.
    recent = recent_tasks(session, member, study=study, delivered_only=True)["tasks"]
    ids = [item["taskId"] for item in recent]
    for task_id in [*ids, *sorted(linked.difference(ids))]:
        try:
            task = evidence(session, member, study, task_id)
        except Failure:
            continue
        facts, report = task["coverage"], task["report"]
        yield {
            "taskId": task["taskId"], "question": task["question"], "reportId": report["reportId"],
            "covered": facts["coveredCount"], "expected": facts["expectedCount"],
            "missing": len(facts["missing"]), "passed": facts["passed"],
            "source": report["source"], "at": report["deliveredAt"],
            "inputs": task["inputs"], "judgmentId": report["judgment"]["id"] if report["judgment"] else None,
        }


def check_owner(board: dict, owner: str):
    if owner != "human":
        find(board["agents"], owner)


def message_ref(session: Session, member: Member, params: dict, message_id: str):
    row = session.execute(text("""
        SELECT body, task_id, adopted FROM research_message
        WHERE project_id=:project AND principal_id=:principal AND study_id=:study AND id=:msg
        FOR UPDATE
    """), {**params, "msg": message_id}).one_or_none()
    if not row:
        raise Failure("not_found")
    if row.task_id:
        evidence(session, member, params["study"], row.task_id)
    return row


def adopt(session: Session, member: Member, params: dict, board: dict, cmd: Adopt):
    message = message_ref(session, member, params, cmd.message)
    msg = {**params, "msg": cmd.message}
    plan = session.scalar(text("""
        SELECT answer->'tasks' FROM research_answer
        WHERE project_id=:project AND principal_id=:principal AND study_id=:study
          AND message_id=:msg AND agent_id='lead' AND status='done'
    """), msg)
    if (
        not plan or message.body["mode"] != "plan" or max(cmd.indices) >= len(plan)
        or len(set(cmd.indices)) != len(cmd.indices) or set(cmd.indices).intersection(message.adopted)
    ):
        raise Failure("task_conflict")
    for i in reversed(cmd.indices):
        item = plan[i]
        check_owner(board, item["owner"])
        card = Card(id=uuid4().hex, **item, stage="todo", kind="研究任务", source=cmd.message, sourceAgent="lead",
                    taskId=message.task_id)
        board["cards"].insert(0, card.model_dump())
    session.execute(text("""
        UPDATE research_message SET adopted=CAST(:adopted AS jsonb)
        WHERE project_id=:project AND principal_id=:principal AND study_id=:study AND id=:msg
    """), {**msg, "adopted": json.dumps(message.adopted + cmd.indices)})


def edit(session: Session, member: Member, study: str, cmd, *, run_id: str | None = None):
    params = key(member, study)
    if isinstance(cmd, NewStudy):
        if study in EXAMPLES or not insert(session, params, new_board(cmd.title, cmd.goal)):
            raise Failure("task_conflict")
        return {"id": study, "revision": 1}
    board, revision = read_board(session, params, write=True)
    if cmd.revision != revision:
        raise Failure("task_conflict")
    cards, agents = board["cards"], board["agents"]
    if isinstance(cmd, EditGoal):
        board.update(title=cmd.title, goal=cmd.goal)
    elif isinstance(cmd, SaveAgent):
        # Older clients editing a name must not reset an explicit restriction.
        item = cmd.agent.model_dump(exclude_unset=True)
        if item["id"] in {"human", "team"} or any(
            a["name"].casefold() == item["name"].casefold() and a["id"] != item["id"] for a in agents
        ):
            raise Failure("invalid_request")
        original = next((a for a in agents if a["id"] == item["id"]), None)
        if original:
            original.update(item)
        elif len(agents) < 30:
            agents.append(item)
        else:
            raise Failure("too_large")
    elif isinstance(cmd, SaveCard):
        item = cmd.card.model_dump(mode="json")
        check_owner(board, item["owner"])
        if item["taskId"]:
            evidence(session, member, study, item["taskId"])
        if item["source"]:
            msg = message_ref(session, member, params, item["source"])
            if msg.task_id and msg.task_id != item["taskId"]:
                raise Failure("forbidden")
        if item["sourceAgent"] and (not item["source"] or not session.scalar(text("""
            SELECT true FROM research_answer WHERE project_id=:project AND principal_id=:principal
              AND study_id=:study AND message_id=:msg AND agent_id=:agent AND status='done'
        """), {**params, "msg": item["source"], "agent": item["sourceAgent"]})):
            raise Failure("task_conflict")
        previous = next((c for c in cards if c["id"] == item["id"]), None)
        if previous:
            if previous.get("taskId"):
                evidence(session, member, study, previous["taskId"])
            if any(previous.get(k) != item[k] for k in ("source", "sourceAgent", "runId")):
                raise Failure("task_conflict")
            if previous.get("runId") and previous["taskId"] != item["taskId"]:
                raise Failure("task_conflict")
            previous.update(item)
        else:
            if item["runId"] != run_id:
                raise Failure("task_conflict")
            cards.insert(0, item)
    elif isinstance(cmd, (MoveCard, Archive)):
        item = find(cards, cmd.id)
        if item.get("taskId"):
            evidence(session, member, study, item["taskId"])
        if isinstance(cmd, Archive):
            item["archived"] = cmd.type == "archive"
        else:
            cards.remove(item)
            item["stage"] = cmd.stage
            if cmd.before:
                before = find(cards, cmd.before)
                if before["stage"] != cmd.stage:
                    raise Failure("task_conflict")
                cards.insert(cards.index(before), item)
            else:
                cards.append(item)
    elif isinstance(cmd, Adopt):
        adopt(session, member, params, board, cmd)
    if len(cards) > 500:
        raise Failure("too_large")
    session.execute(text("""
        UPDATE research_space SET board=CAST(:board AS jsonb), revision=revision+1
        WHERE project_id=:project AND principal_id=:principal AND id=:study
    """), {**params, "board": json.dumps(board)})
    return {"id": study, "revision": revision + 1}
