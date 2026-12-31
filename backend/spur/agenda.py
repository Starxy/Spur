"""Project tasks, discussion topics and the commissions attached to a task."""

import json

from pydantic import Field, model_validator

from .db import Problem, encode, now, one, rows, write_scope
from .models import Id, Revision


class Question(Revision):
    id: Id
    version: int = Field(ge=0, le=2147483647)
    title: str = Field(min_length=1, max_length=140, pattern=r"^[^\x00-\x1f]+$")
    owner_id: Id | None = None
    prompt: str = Field(default="", max_length=4000, pattern=r"^[^\x00]*$")
    resolution: str = Field(default="", max_length=1500, pattern=r"^[^\x00]*$")
    blocker: str = Field(default="", max_length=500, pattern=r"^[^\x00]*$")

    @model_validator(mode="after")
    def consistent(self):
        if self.blocker and self.resolution:
            raise ValueError("记录完成情况前，请先清除这项任务的阻碍。")
        return self


class Topic(Revision):
    id: Id
    title: str = Field(min_length=1, max_length=100, pattern=r"^[^\x00-\x1f]+$")


def topic(db, key, topic_id):
    return one(
        db,
        """SELECT t.*,q.title AS task_title,q.resolution FROM task_topics t
        JOIN project_questions q ON t.task_id=q.id WHERE q.room_id=? AND t.id=?""",
        (key, topic_id),
    )


def create_topic(db, task, topic_id, title):
    existing = db.execute(
        "SELECT * FROM task_topics WHERE id=? OR (task_id=? AND title=?)",
        (topic_id, task, title),
    ).fetchone()
    if existing:
        if (existing["id"], existing["task_id"], existing["title"]) == (topic_id, task, title):
            return dict(existing)
        raise Problem("讨论已存在，请换个名称。")
    db.execute(
        "INSERT INTO task_topics(id,task_id,title,created_at) VALUES (?,?,?,?)",
        (topic_id, task, title, now()),
    )
    return one(db, "SELECT * FROM task_topics WHERE id=?", (topic_id,))


def add_topic(target, key, task, form: Topic):
    from . import rooms, service

    with write_scope(target) as db:
        group = rooms.room(db, key)
        service.check_revision(group, form.revision)
        rooms.active(group)
        if get(db, key, task)["resolution"]:
            raise Problem("请先重新打开已完成的任务。")
        return create_topic(db, task, form.id, form.title)


def check_idle(db, group, question):
    from .rooms import terminal

    for row in db.execute(
        """SELECT p.id FROM question_work w JOIN room_posts p ON p.id=w.root_id
           WHERE w.question_id=? AND p.room_id=? AND p.epoch=?""",
        (question, group["id"], group["epoch"]),
    ):
        if not terminal(db, row[0]):
            raise Problem("这项任务已有委托。请在原委托中补充要求或结束委托。")


def save(target, key, form: Question):
    from . import rooms, service

    with write_scope(target) as db:
        group = rooms.room(db, key)
        service.check_revision(group, form.revision)
        if group["kind"] != "project" or group["stage"] == "archived":
            raise Problem("请在未归档的课题里安排任务。")
        if form.owner_id and not any(
            m["member_id"] == form.owner_id and not m["disabled"] for m in rooms.roster(db, key)
        ):
            raise Problem("请从当前课题中选择执行成员。")
        before = db.execute("SELECT * FROM project_questions WHERE id=?", (form.id,)).fetchone()
        fields = form.model_dump(exclude={"id", "version", "revision"})
        if (
            before
            and before["room_id"] == key
            and before["version"] == form.version + 1
            and all(before[k] == v for k, v in fields.items())
        ):
            return dict(before)
        if (before and (before["room_id"] != key or before["version"] != form.version)) or (
            not before and form.version
        ):
            raise Problem("课题任务已变化，请刷新后再编辑。")
        values = {**fields, "key": key, "id": form.id, "now": now()}
        if before:
            check_idle(db, group, form.id)
            if form.resolution:
                for (topic_id,) in db.execute("SELECT id FROM task_topics WHERE task_id=?", (form.id,)):
                    rooms.stop_discussion(db, group, topic_id, "任务已完成")
            db.execute(
                "INSERT INTO question_revisions VALUES (?,?,?)",
                (form.id, form.version, encode(dict(before))),
            )
            db.execute(
                """UPDATE project_questions SET title=:title,owner_id=:owner_id,
                   prompt=:prompt,resolution=:resolution,blocker=:blocker,version=version+1,updated_at=:now
                   WHERE id=:id AND room_id=:key""",
                values,
            )
        else:
            db.execute(
                """INSERT INTO project_questions VALUES
                   (:id,:key,1,:title,:owner_id,:prompt,:resolution,:now,:now,:blocker)""",
                values,
            )
            create_topic(db, form.id, form.id, "任务讨论")
        return get(db, key, form.id)


def get(db, room_id, question_id):
    return one(db, "SELECT * FROM project_questions WHERE room_id=? AND id=?", (room_id, question_id))


def history(db, room_id, question_id):
    current = get(db, room_id, question_id)
    records = db.execute(
        "SELECT snapshot_json FROM question_revisions WHERE question_id=? ORDER BY version DESC",
        (question_id,),
    )
    return [current, *(json.loads(r[0]) for r in records)]


def for_work(db, root):
    row = db.execute("SELECT question_id FROM question_work WHERE root_id=?", (root,)).fetchone()
    return row[0] if row else None


def same_assignment(db, form):
    # A continuation derives its task from the source report. goals.duplicate
    # already checks its original signed request.
    if form.continuation:
        return True
    row = db.execute(
        "SELECT question_id,question_version FROM question_work WHERE root_id=?", (form.id,)
    ).fetchone()
    ref = form.project_question
    return (tuple(row) if row else None) == ((ref.id, ref.version) if ref else None)


def link(db, group, form):
    # Continuations follow the issued report, even when the reviewer changes.
    if form.project_question:
        q = get(db, group["id"], form.project_question.id)
        if q["version"] != form.project_question.version:
            raise Problem("课题任务已更新，请重新查看分工。")
        if q["owner_id"] and form.recipients != [q["owner_id"]]:
            raise Problem("接收人与计划不符，请先调整分工。")
    elif form.continuation:
        old = one(db, "SELECT root_id FROM room_posts WHERE id=?", (form.continuation.source_report_id,))
        if not (ref := for_work(db, old["root_id"])):
            return
        q = get(db, group["id"], ref)
    else:
        return
    if q["resolution"]:
        raise Problem("这项任务已有结论。请先重新打开任务。")
    check_idle(db, group, q["id"])
    db.execute("INSERT INTO question_work VALUES (?,?,?)", (form.id, q["id"], q["version"]))
    db.execute("UPDATE room_posts SET task_title=? WHERE id=?", (q["title"], form.id))


def detail(db, key, posts):
    items = rows(db, "SELECT * FROM project_questions WHERE room_id=? ORDER BY rowid", (key,))
    for ref in db.execute(
        """SELECT w.* FROM question_work w JOIN project_questions q ON q.id=w.question_id
           WHERE q.room_id=?""",
        (key,),
    ):
        posts[ref["root_id"]]["project_question"] = {
            "id": ref["question_id"],
            "version": ref["question_version"],
        }
    return items
