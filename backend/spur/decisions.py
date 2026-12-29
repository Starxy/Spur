"""Alternatives are the requester's opinion. Only the human reply selects one."""

import unicodedata

from pydantic import Field, ValidationError

from .db import Problem, rows
from .models import Input


class Option(Input):
    label: str = Field(
        min_length=1,
        max_length=80,
        pattern=r"^[^\x00\r\n]+$",
        description="可独立阅读的行动或决定，勿只写 A、B。",
    )
    impact: str = Field(
        min_length=1,
        max_length=500,
        pattern=r"^[^\x00]+$",
        description="对证据、进度或资源的影响，说明主要取舍。",
    )
    recommended: bool = Field(
        default=False, description="成员建议，最多一项。不采纳时也允许研究者继续。"
    )


def field():
    return {
        "type": "array",
        "minItems": 2,
        "maxItems": 4,
        "items": Option.model_json_schema(),
        "description": "需要取舍时给出 2 至 4 个不同方案。在 body 说明问题和依据。仅需补充信息时省略。",
    }


def validate(value):
    if not isinstance(value, list) or not 2 <= len(value) <= 4:
        raise Problem("options 须为 2 至 4 个方案。开放问题请省略。")
    try:
        items = [Option.model_validate(v) for v in value]
    except ValidationError:
        raise Problem(
            "每个方案需要短标题 label（单行，最多 80 字）、影响 impact（最多 500 字），可选 recommended 布尔值。"
        ) from None
    if len({unicodedata.normalize("NFKC", i.label).casefold() for i in items}) != len(items):
        raise Problem("方案标题不能重复。")
    if sum(i.recommended for i in items) > 1:
        raise Problem("最多建议一个方案。")
    return [i.model_dump() for i in items]


def save(db, question, options):
    db.executemany(
        "INSERT INTO decision_options(question_id,position,label,impact,recommended) VALUES (?,?,?,?,?)",
        [(question, n, i["label"], i["impact"], i["recommended"]) for n, i in enumerate(options)],
    )


def select(db, reply):
    # The post was just accepted in this transaction. Never infer a selection
    # by matching free text, even if it is identical to a suggested label.
    cursor = db.execute(
        "UPDATE decision_options SET answer_id=? WHERE question_id=? AND label=? AND answer_id IS NULL",
        (reply.id, reply.reply_to, reply.choice),
    )
    if cursor.rowcount != 1:
        raise Problem("请核对原请示中的方案，或直接填写你的决定。")


def selection(db, answer_id):
    row = db.execute("SELECT label FROM decision_options WHERE answer_id=?", (answer_id,)).fetchone()
    return row[0] if row else None


def option(row):
    return {"label": row["label"], "impact": row["impact"], "recommended": bool(row["recommended"])}


def options(db, question):
    return [
        option(r)
        for r in rows(
            db, "SELECT * FROM decision_options WHERE question_id=? ORDER BY position", (question,)
        )
    ]


def detail(db, room_id, posts):
    for row in rows(
        db,
        """SELECT o.* FROM decision_options o JOIN room_posts p ON p.id=o.question_id
                           WHERE p.room_id=? ORDER BY p.seq,o.position""",
        (room_id,),
    ):
        posts[row["question_id"]].setdefault("options", []).append(option(row))
        if row["answer_id"]:
            posts[row["answer_id"]]["choice"] = row["label"]
