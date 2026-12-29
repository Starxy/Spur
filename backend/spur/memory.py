"""Local, versioned knowledge selected by the researcher, never by a model."""

from typing import Literal

from pydantic import Field, model_validator

from . import agenda
from .db import Problem, now, one, rows, transaction, write_scope
from .models import Id, Input, Positive

CURRENT = "NOT EXISTS (SELECT 1 FROM memories newer WHERE newer.id=m.id AND newer.version>m.version)"
SCOPE = ("room_id", "question_id", "root_id", "source_post")


class Scope(Input):
    room_id: Id | None = None
    question_id: Id | None = None
    root_id: Id | None = None

    @model_validator(mode="after")
    def validate_scope(self):
        if (self.root_id and self.question_id) or (
            not self.room_id and (self.root_id or self.question_id)
        ):
            raise ValueError("请在当前课题内选择一个问题或一项委托。")
        return self


class Search(Scope):
    local_only: bool = False
    query: str = Field(default="", max_length=100, pattern=r"^[^\x00]+$|^$")
    view: Literal["all", "available", "retired"] = "all"
    offset: int = Field(default=0, ge=0, le=1_000_000)


class Note(Scope):
    id: Id
    version: int = Field(ge=0, le=2147483647)
    room_revision: Positive | None = None
    source_post: Id | None = None
    body: str = Field(min_length=1, max_length=600, pattern=r"^[^\x00]+$")
    retired: bool = False


def project(db, key):
    return one(db, "SELECT * FROM rooms WHERE id=? AND kind='project'", (key,))


def task(db, key, root):
    return one(
        db,
        """SELECT * FROM room_posts WHERE id=? AND root_id=id AND room_id=?
           AND kind IN ('brief','assign_task')""",
        (root, key),
    )


def scope(record):
    if record["question_id"] or record["root_id"]:
        return "question"
    return "project" if record["room_id"] else "team"


def display(record, group):
    return {
        **record,
        "retired": bool(record["retired"]),
        "scope": scope(record),
        "outdated": bool(record["room_id"] and record["epoch"] != group["epoch"]),
    }


def save(target, form: Note):
    from . import service

    with write_scope(target) as db:
        group = project(db, form.room_id) if form.room_id else None
        if group:
            service.check_revision(group, form.room_revision)
            if group["stage"] == "archived":
                raise Problem("请先恢复课题。")
        elif form.source_post or form.room_revision:
            raise Problem("团队约定请单独撰写，不能关联课题原文。")
        if form.question_id:
            agenda.get(db, form.room_id, form.question_id)
        if form.root_id:
            task(db, form.room_id, form.root_id)
        if form.source_post:
            source = one(
                db,
                "SELECT root_id FROM room_posts WHERE id=? AND room_id=?",
                (form.source_post, form.room_id),
            )
            if (form.root_id and source["root_id"] != form.root_id) or (
                form.question_id and agenda.for_work(db, source["root_id"]) != form.question_id
            ):
                raise Problem("来源不属于这个研究问题。")
        old = db.execute(
            "SELECT * FROM memories WHERE id=? ORDER BY version DESC LIMIT 1", (form.id,)
        ).fetchone()
        if old and any(old[k] != getattr(form, k) for k in SCOPE):
            raise Problem("不能移动记忆的范围或更换原始出处。")
        epoch = group["epoch"] if group else None
        if (
            old
            and old["version"] == form.version + 1
            and old["body"] == form.body
            and old["retired"] == form.retired
            and old["epoch"] == epoch
        ):
            return display(dict(old), group)
        if (old and old["version"] != form.version) or (not old and (form.version or form.retired)):
            raise Problem("记忆已更新，请重新查看后再保存。")
        db.execute(
            """INSERT INTO memories (id,version,room_id,epoch,question_id,root_id,source_post,body,retired,created_at)
               VALUES (:id,:version+1,:room_id,:epoch,:question_id,:root_id,:source_post,:body,:retired,:at)""",
            {**form.model_dump(), "epoch": epoch, "at": now()},
        )
        db.execute("DELETE FROM memory_search WHERE id=?", (form.id,))
        db.execute("INSERT INTO memory_search(id,body) VALUES (?,?)", (form.id, form.body))
        return display(
            one(db, "SELECT * FROM memories WHERE id=? AND version=?", (form.id, form.version + 1)),
            group,
        )


def history(path, key, room_id):
    with transaction(path, write=False) as db:
        group = project(db, room_id) if room_id else None
        items = rows(
            db,
            "SELECT * FROM memories WHERE id=? AND room_id IS ? ORDER BY version DESC",
            (key, room_id),
        )
        return [display(r, group) for r in items]


def search(path, form: Search):
    # Search text never enters a URL, the queue or model context. The index
    # only supplies candidate IDs. Project boundaries always come from SQL.
    with transaction(path, write=False) as db:
        group = project(db, form.room_id) if form.room_id else None
        question = form.question_id
        if question:
            agenda.get(db, form.room_id, question)
        if form.root_id:
            task(db, form.room_id, form.root_id)
            question = agenda.for_work(db, form.root_id)
        where = [CURRENT, "(m.room_id IS NULL OR m.room_id=:room)", "m.retired=:retired"]
        if form.local_only:
            where.extend(
                ["m.room_id IS :room", "m.question_id IS :exact_question", "m.root_id IS :root"]
            )
        if form.view == "available":
            where.extend(
                [
                    "(m.epoch IS NULL OR m.epoch=:epoch)",
                    "(m.question_id IS NULL OR m.question_id=:question)",
                    "(m.root_id IS NULL OR m.root_id=:root)",
                ]
            )
        if len(form.query) >= 3:
            where.append("m.id IN (SELECT id FROM memory_search WHERE memory_search MATCH :literal)")
        elif form.query:
            db.create_function("fold", 1, str.casefold)
            where.append("instr(fold(m.body),fold(:query))>0")
        params = {
            "room": form.room_id,
            "retired": form.view == "retired",
            "epoch": group["epoch"] if group else None,
            "question": question,
            "exact_question": form.question_id,
            "root": form.root_id,
            "query": form.query,
            "literal": '"' + form.query.replace('"', '""') + '"',
            "offset": form.offset,
        }
        result = rows(
            db,
            "SELECT m.* FROM memories m WHERE "
            + " AND ".join(where)
            + " ORDER BY m.created_at DESC,m.rowid DESC LIMIT 41 OFFSET :offset",
            params,
        )
        return {
            "items": [display(r, group) for r in result[:40]],
            "next": form.offset + 40 if len(result) > 40 else None,
        }


def attach(db, group, form, offer):
    if not form.memories:
        return
    if offer and offer["restriction"]:
        raise Problem("请按新授权另写委托，不沿用原有记忆。")
    question = agenda.for_work(db, form.id)
    prior = offer["source_root_id"] if offer else None
    for ref in form.memories:
        record = one(db, "SELECT * FROM memories WHERE id=? ORDER BY version DESC LIMIT 1", (ref.id,))
        if (
            record["version"] != ref.version
            or record["retired"]
            or record["room_id"] not in (None, group["id"])
            or record["epoch"] not in (None, group["epoch"])
            or record["question_id"] not in (None, question)
            or record["root_id"] not in (None, prior)
        ):
            raise Problem("记忆内容或适用范围有变化，请重新选择。")
        db.execute("INSERT INTO selected_memories VALUES (?,?,?)", (form.id, ref.id, ref.version))


def selected(db, root):
    return rows(
        db,
        """SELECT m.* FROM selected_memories s JOIN memories m USING(id,version)
          WHERE s.root_id=? AND """
        + CURRENT
        + " ORDER BY s.rowid",
        (root,),
    )


def context(db, root):
    # Send text, not source identifiers, authority or other editions.
    return [
        {"id": m["id"], "version": m["version"], "scope": scope(m), "body": m["body"]}
        for m in selected(db, root)
    ]


def changed(db, job):
    data = job.team["data"] if job.team else {}
    notes = data.get("selected_memories")
    return bool(notes and notes != context(db, data["id"]))


def detail(db, key, posts):
    # Keep the original text and receipt immutable. Surface a later version as
    # metadata only, even when the researcher has retired the note since then.
    for row in rows(
        db,
        """SELECT m.*,s.root_id AS attached_to,latest.version AS latest_version,
                  latest.retired AS now_retired, m.epoch IS NOT NULL AND m.epoch<>r.epoch AS outdated
          FROM selected_memories s
          JOIN room_posts p ON s.root_id=p.id JOIN memories m ON m.id=s.id AND m.version=s.version
          JOIN rooms r ON r.id=p.room_id
          JOIN memories latest ON latest.id=s.id AND latest.version=(
              SELECT max(version) FROM memories WHERE id=s.id
          )
          WHERE p.room_id=? ORDER BY s.rowid""",
        (key,),
    ):
        post = posts[row.pop("attached_to")]
        for k in ("retired", "now_retired", "outdated"):
            row[k] = bool(row[k])
        post.setdefault("memories", []).append({**row, "scope": scope(row)})
