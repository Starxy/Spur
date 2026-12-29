"""Proposed memories belong to the researcher. They never enter model context."""

import json
import re
from typing import Literal

from pydantic import Field, model_validator

from . import agenda, memory
from .db import Problem, encode, new_id, now, one, rows, transaction
from .materials import digest
from .models import Id, Input, Positive


class Review(Input):
    room_id: Id
    room_revision: Positive
    post_id: Id
    version: Positive
    action: Literal["accept", "dismiss", "restore"]
    scope: Literal["task", "question", "project"] | None = None
    body: str | None = Field(default=None, min_length=1, max_length=600, pattern=r"^[^\x00]+$")

    @model_validator(mode="after")
    def check_action(self):
        if self.action == "accept":
            if not self.scope or not self.body:
                raise ValueError("请核对记忆内容并指定使用范围。")
        elif self.scope or self.body:
            raise ValueError("搁置或恢复时不修改原稿。")
        return self


def fields():
    return {
        "takeaway": {
            "type": "string",
            "minLength": 1,
            "maxLength": 600,
            "description": "建议保留的简短判断、适用范围、反例和重查条件，作为研究者待审草稿。收件人只看到正式正文和交回证据。",
        },
        "source_ids": {
            "type": "array",
            "maxItems": 12,
            "uniqueItems": True,
            "items": {"type": "string", "pattern": "^[a-f0-9]{32}$"},
            "description": "可选。仅填本人本会话的检索或对表 receipt、研究记录或实验 id，或实际收到的交回和答复 id。不填文件、任务或他人回执。",
        },
    }


def received(db, who):
    """Only inbound work actually delivered to this native session, including a batch."""
    return rows(
        db,
        """SELECT p.id,p.seq,p.sender_id,p.kind,p.source_turn,p.reply_to,p.body
           FROM room_posts p LEFT JOIN discussion_batches b ON b.reply_id=p.id
           JOIN room_deliveries d ON d.post_id=coalesce(b.first_reply_id,p.id)
           JOIN turns t ON t.id=d.turn_id JOIN turns me ON me.id=? AND me.session_id=t.session_id
           WHERE p.root_id=? AND d.member_id=? AND p.kind IN ('submit_result','reply_message')
           AND (t.id=me.id OR (t.seq<me.seq AND t.sent_at IS NOT NULL AND t.status='done'))
           ORDER BY p.seq""",
        (who.turn, who.root["id"], who.member_id),
    )


def sources(db, who, args, body, proof):
    # Being present in this turn does not mean a record supports a claim.
    # Preserve that distinction even if the model supplies no citations.
    explicit = args.get("source_ids", [])
    cited = set(explicit)
    cited.update(
        re.findall(r"(?<![a-f0-9])[a-f0-9]{32}(?![a-f0-9])", body + "\n" + args.get("takeaway", ""))
    )
    cited.update(f["via"] for f in proof["facts"] if "via" in f)
    links = {}
    for post in received(db, who):
        key = post["id"]
        links[key] = {
            "id": key,
            "kind": "post",
            "turn_id": post["source_turn"],
            "sha256": digest(post["body"].encode()),
            "relation": "cited" if key in cited else "received",
        }
    for row in db.execute(
        """WITH visible AS (
             SELECT t.id FROM turns t JOIN turns me ON me.id=? AND t.session_id=me.session_id
             WHERE t.id=me.id OR (t.seq<me.seq AND t.sent_at IS NOT NULL AND t.status='done')
           )
           SELECT 'research',id,turn_id,sha256 FROM research_runs WHERE turn_id IN visible
           UNION ALL SELECT 'experiment',id,turn_id,sha256 FROM experiments
             WHERE turn_id IN visible AND result_json IS NOT NULL
           UNION ALL SELECT 'finding',id,turn_id,request_sha256 FROM findings WHERE turn_id IN visible""",
        (who.turn,),
    ):
        kind, key, turn, checksum = row
        if turn == who.turn or key in cited:
            links[key] = {
                "id": key,
                "kind": kind,
                "turn_id": turn,
                "sha256": checksum,
                "relation": "cited" if key in cited else "activity",
            }
    if set(explicit) - links.keys():
        raise Problem(
            "source_ids 有无法定位的来源。仅引用本会话的回执、研究记录、已执行实验或已收到的交回答复。"
        )
    # Cite explicitly selected sources first. Avoid growing the project payload
    # without bound when a long investigation has many incidental lookups.
    return sorted(
        links.values(),
        key=lambda item: (
            item["id"] not in explicit,
            item["relation"] != "cited",
            item["kind"] != "post",
        ),
    )[:24]


def excerpt(text, size):
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


def capture(db, who, post_id, args, body, proof):
    takeaway = args.get("takeaway", "").strip()
    text = takeaway or body.strip()
    for fact in proof["facts"]:
        text = text.replace("{{" + fact["label"] + "}}", fact["value"])
    limits = proof["limitations"].strip()
    if limits and limits not in excerpt(text, 600):
        end = "\n限制 · " + excerpt(limits, 240)
        text = excerpt(text, 600 - len(end)) + end
    links = sources(db, who, args, body, proof)
    db.execute(
        """INSERT INTO memory_drafts(post_id,post_sha256,body,mode,sources_json)
           VALUES (?,?,?,?,?)""",
        (
            post_id,
            digest(body.encode()),
            excerpt(text, 600),
            "takeaway" if takeaway else "excerpt",
            encode(links),
        ),
    )


def review(path, form: Review):
    from . import service

    with transaction(path) as db:
        group = memory.project(db, form.room_id)
        service.check_revision(group, form.room_revision)
        if group["stage"] == "archived":
            raise Problem("请先恢复课题。")
        item = one(
            db,
            """SELECT d.*, p.body AS original, p.root_id, p.epoch FROM memory_drafts d
               JOIN room_posts p ON p.id=d.post_id WHERE p.id=? AND p.room_id=?""",
            (form.post_id, form.room_id),
        )
        signature = digest(encode(form.model_dump()).encode())
        if item["review_sha256"] == signature:
            return {"state": item["state"], "note_id": item["note_id"]}
        required = "dismissed" if form.action == "restore" else "pending"
        if item["version"] != form.version or item["state"] != required:
            raise Problem("草稿状态已变，请重新查看。")
        state = {"accept": "accepted", "dismiss": "dismissed", "restore": "pending"}[form.action]
        note = None
        if form.action == "accept":
            if (
                item["epoch"] != group["epoch"]
                or digest(item["original"].encode()) != item["post_sha256"]
            ):
                raise Problem("授权或原文已变，请重新核查依据，不能直接采纳旧稿。")
            question = None
            if form.scope == "question":
                question = agenda.for_work(db, item["root_id"])
                if not question:
                    raise Problem("这次委托没有关联研究问题。")
            note = new_id()
            memory.save(
                db,
                memory.Note(
                    id=note,
                    version=0,
                    room_id=form.room_id,
                    room_revision=form.room_revision,
                    question_id=question,
                    root_id=item["root_id"] if form.scope == "task" else None,
                    source_post=form.post_id,
                    body=form.body,
                ),
            )
        db.execute(
            """UPDATE memory_drafts SET version=version+1,state=?,reviewed_at=?,review_sha256=?,
               note_id=?,edition=? WHERE post_id=?""",
            (state, now(), signature, note, 1 if note else None, form.post_id),
        )
        return {"state": state, "note_id": note}


def detail(db, room_id, posts):
    for item in rows(
        db,
        """SELECT d.post_id,d.body,d.mode,d.sources_json,d.version,d.state,d.note_id,
                  d.reviewed_at,d.post_sha256 FROM memory_drafts d
           JOIN room_posts p ON p.id=d.post_id WHERE p.room_id=?""",
        (room_id,),
    ):
        post = posts[item.pop("post_id")]
        item["sources"] = json.loads(item.pop("sources_json"))
        item["changed"] = digest(post["body"].encode()) != item["post_sha256"]
        post["draft"] = item
