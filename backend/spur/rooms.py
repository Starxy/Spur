"""Versioned group discussions and projects. A revision is never a new grant by itself."""

import json
from pathlib import Path

from . import (
    agenda,
    authorizations,
    autonomy,
    continuation,
    decisions,
    deliverables,
    discussions,
    drafts,
    engines,
    evidence,
    goals,
    handoffs,
    memory,
    profiles,
    resources,
    science,
    service,
    supervision,
)
from .db import Problem, WriteTarget, encode, event, new_id, now, one, rows, transaction, write_scope
from .materials import INPUT_FORMATS
from .models import DiscussionMode, EditRoom, Post, Room, Stage

MAX_DELIVERIES = 16
TEAM_KINDS = {"brief", "assign_task"}
GROUP_KINDS = {"message", "note", "decision"}


def room(db, key):
    return one(db, "SELECT * FROM rooms WHERE id=?", (key,))


def roster(db, key):
    people = rows(
        db,
        """
        SELECT rm.member_id,m.name,m.role,m.revision,m.runtime,m.model,m.color,m.disabled,
            rm.duty,rm.can_ask,rm.materials_json,w.settings_json
        FROM room_members rm JOIN members m ON m.id=rm.member_id
        LEFT JOIN room_work w ON rm.room_id=w.room_id AND rm.member_id=w.member_id
        WHERE rm.room_id=? ORDER BY rm.rowid""",
        (key,),
    )
    for p in people:
        p["materials"] = json.loads(p.pop("materials_json"))
        p["can_ask"] = bool(p["can_ask"])
    result = [resources.with_work({"library": [], "engine": None, **p}) for p in people]
    for p in result:
        if p["engine"]:
            p.update(p["engine"])
    return result


def snapshot(db, key, reason):
    data = room(db, key)
    config = {k: data[k] for k in ("kind", "title", "goal", "lead_id", "stage")}
    config["members"] = roster(db, key)
    db.execute(
        "INSERT INTO room_versions VALUES (?,?,?,?,?,?)",
        (key, data["revision"], data["epoch"], encode(config), reason, now()),
    )
    authorizations.check_transfers(db, data, reason)
    return {**data, "members": config["members"]}


def active(group):
    if group["stage"] != "active":
        raise Problem("请先恢复课题或群聊，再继续工作。")


def auto_chats(db, group):
    return {
        row[0]
        for row in db.execute(
            "SELECT topic_id FROM auto_group_chats WHERE room_id=? AND epoch=?",
            (group["id"], group["epoch"]),
        )
    }


def set_discussion_mode(path, key, form: DiscussionMode):
    with transaction(path) as db:
        group = room(db, key)
        service.check_revision(group, form.revision)
        active(group)
        if form.topic_id and agenda.topic(db, key, form.topic_id)["resolution"]:
            raise Problem("请先重新打开已完成的任务。")
        scope = (key, group["epoch"], form.topic_id)
        if form.mode == "auto":
            if len(roster(db, key)) < 2:
                raise Problem("自主讨论至少需要两位成员。")
            db.execute("INSERT OR IGNORE INTO auto_group_chats VALUES (?,?,?)", scope)
        else:
            stop_discussion(db, group, form.topic_id, "已切回点名回复")
            db.execute(
                "DELETE FROM auto_group_chats WHERE room_id=? AND epoch=? AND topic_id IS ?", scope
            )
        return {"discussion_mode": form.mode}


def stop_discussion(db, group, topic_id, reason, *, ref=None):
    # An open discussion has exactly one outstanding delivery. Leave all
    # named replies, commissions and other conversations untouched.
    current = db.execute(
        """SELECT p.id FROM room_posts p JOIN group_discussions g ON g.post_id=p.id
           JOIN room_deliveries d ON d.post_id=p.id JOIN turns t ON t.id=d.turn_id
           WHERE p.room_id=? AND p.epoch=? AND p.topic_id IS ? AND p.stopped_at IS NULL
             AND t.status IN ('queued','preparing','sending','running','stopping','blocked')""",
        (group["id"], group["epoch"], topic_id),
    ).fetchone()
    if ref and (not current or current["id"] != ref):
        raise Problem("本轮讨论已结束。")
    if current:
        stop_work(db, group, reason, root=current["id"])
        db.execute("UPDATE room_posts SET stopped_at=? WHERE id=?", (now(), current["id"]))


def check_delivery(db, turn_id):
    current = db.execute(
        """
        SELECT r.stage,r.epoch,p.epoch AS original,root.stopped_at
        FROM room_deliveries d JOIN room_posts p ON p.id=d.post_id
        JOIN room_posts root ON root.id=p.root_id JOIN rooms r ON r.id=p.room_id
        WHERE d.turn_id=?""",
        (turn_id,),
    ).fetchone()
    if current:
        active(current)
        if current["epoch"] != current["original"] or current["stopped_at"]:
            raise Problem("这项工作已停止或授权已更改，请从当前安排重新发起。")


def stop_work(db, group, reason, *, root=None, pause=False):
    for turn in rows(
        db,
        """
        SELECT t.id,t.status FROM room_posts p JOIN room_deliveries d ON d.post_id=p.id
        JOIN turns t ON t.id=d.turn_id WHERE p.room_id=? AND p.epoch=?
        AND (? IS NULL OR p.root_id=?) AND t.status IN
        ('queued','preparing','sending','running','stopping','blocked')""",
        (group["id"], group["epoch"], root, root),
    ):
        if pause and turn["status"] in ("queued", "blocked", "stopping"):
            continue
        if turn["status"] == "blocked":
            db.execute("UPDATE turns SET status='closed',updated_at=? WHERE id=?", (now(), turn["id"]))
            event(db, turn["id"], "stop", "已取消尚未发送的消息", reason)
        else:
            service.request_stop(db, turn, reason, defer_unsent=pause)
    if not root and not pause:
        db.execute(
            """DELETE FROM grants WHERE chat_id IN (
            SELECT chat_id FROM room_channels WHERE room_id=? AND epoch=?)""",
            (group["id"], group["epoch"]),
        )


def member_changed(db, member_id, changes, reason):
    """Preserve membership and unrelated grants when the personal ceiling changes."""
    person = service.member(db, member_id)
    for group in rows(
        db,
        "SELECT * FROM rooms WHERE id IN (SELECT room_id FROM room_members WHERE member_id=?)",
        (member_id,),
    ):
        key = group["id"]
        before = roster(db, key)
        entry = next(p for p in before if p["member_id"] == member_id)
        limited = authorizations.restrict(entry, person)
        removed = person["disabled"]
        after = [p for p in before if p["member_id"] != member_id]
        if not removed:
            after.append(limited)
        isolate = False
        if removed or limited != entry:
            isolate = authorizations.apply_room(db, group, before, after, reason)
            if removed:
                # Restoring an identity must never silently re-enroll it.
                db.execute("DELETE FROM room_members WHERE room_id=? AND member_id=?", (key, member_id))
                if group["lead_id"] == member_id:
                    db.execute("UPDATE rooms SET lead_id=NULL WHERE id=?", (key,))
                    db.execute("UPDATE room_members SET can_ask=0 WHERE room_id=?", (key,))
            else:
                db.execute(
                    "INSERT OR REPLACE INTO room_work VALUES (?,?,?)",
                    (key, member_id, encode(participant_settings(limited))),
                )
        elif changes <= {"tools", "terminal", "environment", "skills"}:
            # New personal capabilities never implicitly expand a room.
            continue
        db.execute(
            "UPDATE rooms SET revision=revision+1,epoch=epoch+?,updated_at=? WHERE id=?",
            (int(isolate), now(), key),
        )
        snapshot(db, key, person["name"] + " · " + reason)


def participant_settings(p):
    settings = resources.policy(p)
    if p.get("engine"):
        settings["engine"] = p["engine"]
    if p.get("library"):
        settings["library"] = sorted(p["library"])
    return settings


def save(path: WriteTarget, form: Room, key=None):
    with write_scope(path) as db:
        if key:
            old = room(db, key)
            assert isinstance(form, EditRoom)
            service.check_revision(old, form.revision)
            if old["stage"] == "archived":
                raise Problem("请先恢复已归档的记录。")
            if old["kind"] == "project" and form.kind != "project":
                raise Problem("课题不能转回群聊。")
        for p in form.members:
            person = service.member(db, p.member_id)
            service.check_enabled(person)
            service.check_revision(person, p.revision)
            if p.engine and p.engine.runtime == "agy" and p.terminal != "off":
                raise Problem("Antigravity 不支持复核终端。")
            resources.validate(db, p, person)
            if "request_review" in p.tools and p.member_id != form.lead_id:
                raise Problem("只有当前负责人可以获得安排文件复核的权限。")
            if "replay_python" in p.tools and p.member_id == form.lead_id:
                raise Problem("请为负责复核的成员开启“重新运行送审脚本”。")
            selected = p.materials + p.library
            if selected and db.execute(
                "SELECT count(*) FROM materials WHERE id IN (SELECT value FROM json_each(?))",
                (encode(selected),),
            ).fetchone()[0] != len(selected):
                raise Problem("找不到所选材料版本，请刷新后核对。", 404)
        fields = (form.kind, form.title, form.goal, form.lead_id)
        if not key:
            key = new_id()
            reason = "创建课题" if form.kind == "project" else "新建群聊"
            at = now()
            db.execute(
                """INSERT INTO rooms (id,kind,title,goal,lead_id,stage,revision,epoch,created_at,updated_at)
                VALUES (?,?,?,?,?,'active',1,1,?,?)""",
                (key, *fields, at, at),
            )
        else:
            before = roster(db, key)
            changed = []
            if old["kind"] != form.kind:
                changed.append("群聊转为课题")
            if old["title"] != form.title:
                changed.append("名称")
            if old["goal"] != form.goal:
                changed.append("目标")
            if old["lead_id"] != form.lead_id:
                changed.append("负责人")
            settings = {
                p["member_id"]: (
                    p["duty"],
                    p["can_ask"],
                    sorted(p["materials"]),
                    {k: v for k, v in participant_settings(p).items() if k != "engine"},
                )
                for p in before
            }
            if settings != {
                p.member_id: (
                    p.duty,
                    p.can_ask,
                    sorted(p.materials),
                    {k: v for k, v in participant_settings(p.model_dump()).items() if k != "engine"},
                )
                for p in form.members
            }:
                changed.append("参与者或权限")
            if {p["member_id"]: p["engine"] for p in before} != {
                p.member_id: p.engine.model_dump() if p.engine else None for p in form.members
            }:
                changed.append("默认模型")
            if not changed:
                return {**old, "members": before}
            reason = "已调整" + "、".join(changed)
            isolate = authorizations.apply_room(
                db,
                old,
                before,
                [p.model_dump() for p in form.members],
                reason,
                shared=old["kind"] != form.kind
                or old["lead_id"] != form.lead_id
                or (old["kind"] != "project" and old["goal"] != form.goal),
            )
            db.execute(
                """UPDATE rooms SET kind=?,title=?,goal=?,lead_id=?,revision=revision+1,
                epoch=epoch+?,updated_at=? WHERE id=?""",
                (*fields, int(isolate), now(), key),
            )
            db.execute("DELETE FROM room_members WHERE room_id=?", (key,))
        db.executemany(
            "INSERT INTO room_members VALUES (?,?,?,?,?)",
            [(key, p.member_id, p.duty, p.can_ask, encode(sorted(p.materials))) for p in form.members],
        )
        db.executemany(
            "INSERT INTO room_work VALUES (?,?,?)",
            [(key, p.member_id, encode(participant_settings(p.model_dump()))) for p in form.members],
        )
        return snapshot(db, key, reason)


def change_stage(path, key, form: Stage):
    with transaction(path) as db:
        old = room(db, key)
        service.check_revision(old, form.revision)
        if form.stage == old["stage"] or (old["stage"] == "archived" and form.stage != "active"):
            raise Problem("状态已变化，请重新核对。")
        reason = {"active": "已恢复", "paused": "研究者暂停", "archived": "已归档"}[form.stage]
        if form.stage != "active":
            stop_work(db, old, reason, pause=form.stage == "paused")
        db.execute(
            "UPDATE rooms SET stage=?,revision=revision+1,epoch=epoch+?,updated_at=? WHERE id=?",
            (form.stage, int(form.stage == "archived"), now(), key),
        )
        return snapshot(db, key, reason)


def post_record(db, group, ref):
    return one(
        db,
        "SELECT * FROM room_posts WHERE id=? AND room_id=? AND epoch=?",
        (ref, group["id"], group["epoch"]),
    )


def terminal(db, root_id):
    return db.execute(
        """SELECT 1 FROM room_posts WHERE root_id=? AND
        (kind='submit_report' OR (kind='submit_result' AND reply_to=root_id) OR stopped_at IS NOT NULL)""",
        (root_id,),
    ).fetchone()


def stop_commission(path, key, ref, revision, instruction=""):
    with transaction(path) as db:
        group = room(db, key)
        service.check_revision(group, revision)
        root = post_record(db, group, ref)
        if root["id"] != root["root_id"]:
            # Reuse the reserved return so the original requester can reassign.
            return close_stalled(db, group, root, reason=instruction)
        if instruction:
            raise Problem("只有在结束等待其他成员答复时，才能向提出请求的成员补充要求。")
        if root["kind"] == "message":
            stop_discussion(db, group, root["topic_id"], "研究者结束本轮讨论", ref=ref)
            return {"id": ref}
        if root["kind"] not in TEAM_KINDS or terminal(db, ref):
            raise Problem("这项委托已经结束或无法停止。")
        stop_work(db, group, "研究者结束委托", root=ref)
        db.execute("UPDATE room_posts SET stopped_at=? WHERE id=?", (now(), ref))
        db.execute("UPDATE rooms SET updated_at=? WHERE id=?", (now(), key))
        return {"id": ref}


def channel(db, group, scope, person, topic_id=None, *, selected=None):
    key = group["id"]
    mid = person["member_id"]
    if person["disabled"]:
        raise Problem("接收成员已停用，请重新选择。")
    existing = db.execute(
        """SELECT c.* FROM chats c JOIN room_channels x ON x.chat_id=c.id
                WHERE x.room_id=? AND x.epoch=? AND x.scope=? AND x.member_id=? AND x.topic_id IS ?""",
        (key, group["epoch"], scope, mid, topic_id),
    ).fetchone()
    if existing:
        return dict(existing)
    return service.start_channel(
        db,
        mid,
        group["title"],
        room=group,
        scope=scope,
        topic_id=topic_id,
        materials=selected
        if selected is not None
        else person["materials"] + (person.get("library", []) if scope else []),
    )


def recent_context(db, group, topic_id=None):
    # Freeze the shared context BEFORE fan-out. Siblings cannot read one another's
    # in-progress answers. Private commissions and their submissions stay separate.
    # Keep the question alongside its answers when a large group replied. A long
    # post often ends with the actual constraint, so preserve both ends.
    items = rows(
        db,
        """
        WITH public AS (
            SELECT p.id,p.seq,p.body,p.kind,p.created_at FROM room_posts p
            WHERE p.room_id=? AND p.epoch=? AND p.root_id=p.id AND p.topic_id IS ?
              AND (p.kind IN ('note','decision') OR (p.kind='message' AND EXISTS (
                SELECT 1 FROM room_deliveries d JOIN turns t ON t.id=d.turn_id
                WHERE d.post_id=p.id AND t.sent_at IS NOT NULL
              )))
            ORDER BY p.seq DESC LIMIT 5
        ), replies AS (
            SELECT p.seq, json_extract(s.member_json,'$.name') AS author,
                   t.answer AS body,t.updated_at AS created_at
            FROM public p JOIN room_deliveries d ON d.post_id=p.id JOIN turns t ON d.turn_id=t.id
            JOIN turn_sessions s ON s.turn_id=t.id WHERE t.status='done' AND t.answer<>''
            ORDER BY p.seq DESC, t.updated_at DESC, t.id DESC LIMIT 7
        )
        SELECT seq,kind,'研究者' AS author,body,created_at FROM public
        UNION ALL
        SELECT seq,'answer',author,body,created_at FROM replies
        ORDER BY seq,created_at,kind DESC,author""",
        (group["id"], group["epoch"], topic_id),
    )
    numbers = {}
    for item in items:
        seq = item.pop("seq")
        item["thread"] = numbers.setdefault(seq, len(numbers) + 1)
        body = item["body"]
        if len(body) > 960:
            item["body"] = body[:560] + "…（中间省略）…" + body[-380:]
    return items


def queue_delivery(db, post, item, body, route, previous_turn=None):
    tid = new_id()
    at = now()
    db.execute(
        """INSERT INTO turns(id,chat_id,session_id,revision,body,status,created_at,updated_at)
           VALUES (?,?,?,?,?,'queued',?,?)""",
        (tid, item["id"], item["session_id"], route.get("revision", item["revision"]), body, at, at),
    )
    engines.record(db, tid, route)
    public = db.execute(
        """SELECT room_id,revision FROM room_posts WHERE id=? AND kind='message'
           AND json_extract(context_json,'$.panel_lead') IS NULL""",
        (post,),
    ).fetchone()
    if public:
        original = profiles.original(db, public["room_id"], public["revision"])
        profiles.freeze(db, tid, item, original["members"][item["member_id"]], direct=False)
    db.execute(
        "INSERT INTO room_deliveries(turn_id,post_id,member_id,previous_turn) VALUES (?,?,?,?)",
        (tid, post, item["member_id"], previous_turn),
    )
    return tid


def enqueue(
    db,
    group,
    *,
    key,
    kind,
    recipients,
    body,
    root=None,
    sender=None,
    source=None,
    request=None,
    reply_to=None,
    quote_turn=None,
    quote_post=None,
    failure=None,
    expected_files=None,
    require_review=False,
    isolated_review=False,
    fresh_review=False,
    panel=False,
    claim_review=None,
    engine_choices=None,
    native_tools=False,
    topic_id=None,
    discussion_mode="named",
):
    """Persist one authored post and all of its deliveries in the caller's transaction."""
    if not (failure and group["stage"] == "paused"):
        active(group)
    current = roster(db, group["id"])
    if root:
        origin = post_record(db, group, root)
        original = profiles.original(db, group["id"], origin["revision"])
        people = authorizations.participants(original["members"], current)
    else:
        people = {p["member_id"]: p for p in current}
    if any(mid not in people or people[mid]["disabled"] for mid in recipients):
        raise Problem("接收人不在当前可联系的成员中。")
    at = now()
    if panel:
        if group["kind"] != "project" or group["lead_id"] not in recipients:
            raise Problem("请让课题负责人综合独立意见。")
        # Every reviewer and the chair receive the very same immutable versions.
        # A library grant is never promoted to a direct attachment.
        shared = sorted(set.intersection(*(set(people[mid]["materials"]) for mid in recipients)))
        context = {"panel_lead": group["lead_id"]}
    else:
        context = recent_context(db, group, topic_id) if kind == "message" else []
    db.execute(
        """INSERT INTO room_posts(id,room_id,revision,epoch,root_id,kind,body,
        sender_id,source_turn,reply_to,quote_turn,quote_post,request_id,recipients_json,context_json,created_at,topic_id)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            key,
            group["id"],
            group["revision"],
            group["epoch"],
            root or key,
            kind,
            body,
            sender,
            source,
            reply_to,
            quote_turn,
            quote_post,
            request,
            encode(recipients),
            encode(context),
            at,
            topic_id,
        ),
    )
    if failure:
        db.execute("INSERT INTO task_failures VALUES (?,?,?)", (reply_to, failure, key))
    deliverables.save(db, key, expected_files or [], require_review, isolated_review)
    if claim_review:
        from .claim_review import register

        register(db, post_record(db, group, key), claim_review)
    if root:
        native_tools = bool(
            db.execute(
                """SELECT 1 FROM room_deliveries d JOIN turn_engines e ON e.turn_id=d.turn_id
               WHERE d.post_id=? AND e.native_tools=1""",
                (root,),
            ).fetchone()
        )
    routes = {}
    # Preserve the researcher's reviewer order and display the synthesis last.
    delivery_order = sorted(recipients, key=lambda mid: mid == group["lead_id"]) if panel else recipients
    for mid in delivery_order:
        scope = "" if kind == "message" else root or key
        if fresh_review or panel:
            scope = key
        elif reply_to and (kind == "decision" or (kind == "follow_up" and not failure)):
            # A human's clarification belongs to the same review, not the peer's
            # ordinary commission channel. A decision follows its author's turn.
            match = db.execute(
                """
                SELECT c.scope FROM room_posts p
                LEFT JOIN room_deliveries d ON d.post_id=p.id
                JOIN turns t ON t.id=CASE WHEN p.kind='request_decision' THEN p.source_turn ELSE d.turn_id END
                JOIN room_channels c ON c.chat_id=t.chat_id WHERE p.id=? AND c.member_id=?""",
                (reply_to, mid),
            ).fetchone()
            if match:
                scope = match["scope"]
        # Scoped channels are keyed by this unique post. The post itself retains its task topic.
        item = channel(
            db,
            group,
            scope,
            people[mid],
            None if panel else topic_id,
            selected=shared if panel else claim_review and claim_review["materials"],
        )
        if kind == "reply_message" and discussions.share_delivery(db, key, item):
            continue
        choices = engine_choices or {}
        route = engines.plan(
            db,
            item["session_id"],
            choices.get(mid),
            mid in choices,
            native_tools and (not scope or scope == (root or key)),
        )
        if discussion_mode == "auto":
            routes[mid] = {**route, "revision": item["revision"]}
            if mid != recipients[0]:
                continue
        queue_delivery(db, key, item, body, route)
    if routes:
        db.execute("INSERT INTO group_discussions VALUES (?,?)", (key, encode(routes)))
    db.execute("UPDATE rooms SET updated_at=? WHERE id=?", (at, group["id"]))
    return {"id": key, "recipients": recipients}


def usage(db, root):
    return db.execute(
        """SELECT count(*) FROM room_posts p JOIN room_deliveries d ON d.post_id=p.id
        WHERE p.root_id=?""",
        (root,),
    ).fetchone()[0]


def pending(db, root):
    return rows(
        db,
        """
        SELECT p.id,p.kind,p.sender_id,d.member_id AS target,p.body,t.status,
               src.chat_id AS origin_chat,t.chat_id AS target_chat
        FROM room_posts p LEFT JOIN room_deliveries d ON d.post_id=p.id
        LEFT JOIN turns t ON t.id=d.turn_id
        LEFT JOIN turns src ON src.id=p.source_turn
        WHERE p.root_id=? AND p.kind IN ('assign_task','send_message','request_decision')
        AND NOT EXISTS(SELECT 1 FROM task_failures f WHERE f.task_id=p.id)
        AND NOT EXISTS(SELECT 1 FROM room_posts a WHERE a.reply_to=p.id
            AND a.kind IN ('reply_message','submit_result','decision'))
        ORDER BY p.seq""",
        (root,),
    )


def stalled(db, root):
    """Only a delivered, unanswered peer request that has exhausted its work."""
    return {
        row["id"]: dict(row)
        for row in db.execute(
            """
        SELECT p.id,p.sender_id,t.id AS turn_id FROM room_posts p
        JOIN room_deliveries d ON d.post_id=p.id JOIN turns t ON t.id=d.turn_id
        WHERE p.root_id=? AND p.kind IN ('assign_task','send_message')
        AND p.sender_id IS NOT NULL AND t.sent_at IS NOT NULL
        AND t.status IN ('done','failed','closed','cancelled')
        AND NOT EXISTS(SELECT 1 FROM task_failures f WHERE f.task_id=p.id)
        AND NOT EXISTS(SELECT 1 FROM room_posts a WHERE a.reply_to=p.id AND a.kind IN ('reply_message','submit_result'))
        AND NOT EXISTS(SELECT 1 FROM turns x WHERE x.chat_id=t.chat_id
             AND x.status IN ('queued','preparing','sending','running','stopping','blocked','unknown'))
        AND NOT EXISTS(SELECT 1 FROM room_posts q JOIN turns src ON src.id=q.source_turn
            WHERE q.root_id=p.root_id AND src.chat_id=t.chat_id AND q.kind IN ('request_decision','send_message')
            AND NOT EXISTS (SELECT 1 FROM task_failures f WHERE f.task_id=q.id)
            AND NOT EXISTS(SELECT 1 FROM room_posts a WHERE a.reply_to=q.id AND a.kind IN ('reply_message','decision')))
        """,
            (root,),
        )
    }


def close_stalled(db, group, post, *, actor=None, request=None, reason=""):
    active(group)
    root = post["root_id"]
    task = stalled(db, root).get(post["id"])
    if not task or terminal(db, root) or (actor and task["sender_id"] != actor.member_id):
        raise Problem("只有当对方已停止工作、没有待办且未提交结果或答复时，才能结束等待。")
    message = reason
    if not actor:
        message = "研究者已结束等待。对方已结束本轮工作，未提交结果或答复。"
        message += ("\n研究者补充要求：" + reason) if reason else "请考虑改派或说明限制。"
    return enqueue(
        db,
        group,
        key=new_id(),
        kind="follow_up",
        root=root,
        sender=actor.member_id if actor else None,
        source=actor.turn if actor else None,
        request=request,
        recipients=[] if actor else [task["sender_id"]],
        reply_to=post["id"],
        failure=task["turn_id"],
        body=message,
    )


def failures(db, root, sender=None):
    return rows(
        db,
        """SELECT f.task_id,f.notice_id,p.sender_id,d.member_id AS target,t.status
           FROM task_failures f JOIN room_posts p ON p.id=f.task_id
           JOIN room_deliveries d ON d.post_id=p.id JOIN turns t ON t.id=f.turn_id
           WHERE p.root_id=? AND (? IS NULL OR p.sender_id=?) ORDER BY p.seq""",
        (root, sender, sender),
    )


def delivery_ended(db, turn_id):
    """Return a peer's failed request once, never their diagnostics or a synthetic result."""
    delivery = db.execute(
        """SELECT p.*,d.member_id,t.status,t.sent_at,t.chat_id FROM turns t
           JOIN room_deliveries d ON d.turn_id=t.id JOIN room_posts p ON p.id=d.post_id
           JOIN rooms r ON r.id=p.room_id AND p.epoch=r.epoch
           WHERE t.id=? AND t.status IN ('failed','cancelled','closed')
           AND p.kind NOT IN ('message','brief') AND r.stage<>'archived'""",
        (turn_id,),
    ).fetchone()
    if not delivery or terminal(db, delivery["root_id"]):
        return
    root, member = delivery["root_id"], delivery["member_id"]
    waiting = pending(db, root)
    if delivery["kind"] in ("assign_task", "send_message"):
        affected = {delivery["id"]}
    elif (
        delivery["kind"] == "follow_up"
        and not db.execute("SELECT 1 FROM task_failures WHERE notice_id=?", (delivery["id"],)).fetchone()
    ):
        if not delivery["sent_at"]:
            # Cancelling an optional queued supplement must leave the
            # original assignment and its file access intact.
            return
        affected = {delivery["reply_to"]}
    else:
        # A continuation can fail after a consultation or a human decision.
        # Do not cancel another request still queued for this recipient.
        affected = {
            p["id"]
            for p in waiting
            if p["target_chat"] == delivery["chat_id"]
            and p["status"] in ("done", "failed", "cancelled", "closed")
        }
    if delivery["sent_at"] and any(p["origin_chat"] == delivery["chat_id"] for p in waiting):
        # The member still has a pending decision/consultation which will wake it.
        return
    group = room(db, delivery["room_id"])
    for task in waiting:
        if task["id"] not in affected or task["target"] != member or not task["sender_id"]:
            continue
        for extra in rows(
            db,
            """SELECT t.id,t.status FROM room_posts p
                JOIN room_deliveries d ON p.id=d.post_id JOIN turns t ON d.turn_id=t.id
                WHERE p.reply_to=? AND p.kind='follow_up' AND t.status='queued'""",
            (task["id"],),
        ):
            service.request_stop(db, extra, "原委派未完成，已取消补充要求")
        review = bool(handoffs.attached(db, task["id"]))
        label = "文件复核" if review else "委派" if task["kind"] == "assign_task" else "咨询"
        reason = {
            "failed": "执行失败",
            "cancelled": "已中断" if delivery["sent_at"] else "在发送前已取消",
            "closed": "已结束跟进",
        }[delivery["status"]]
        if task["id"] != delivery["id"]:
            reason = "的后续工作" + reason
        body = f"{label}{reason}，未收到正式答复。请核对已有结果，再决定是否重新安排或说明限制。"
        if review:
            body += "再次送审时需重新指定文件版本。"
        # Each peer request reserved one return when it was accepted.
        enqueue(
            db,
            group,
            key=new_id(),
            kind="follow_up",
            root=root,
            reply_to=task["id"],
            recipients=[task["sender_id"]],
            failure=turn_id,
            body=body,
        )
        event(
            db,
            turn_id,
            "warning",
            f"未收到{label}的正式答复，通知正在排队，稍后会发给提出请求的成员",
            task["id"],
        )


def available(db, root, waiting):
    # Each peer request and decision still needs one return delivery. A direct
    # assignment goes back to the researcher without invoking another runtime.
    reserved = sum(item["sender_id"] is not None for item in waiting)
    return MAX_DELIVERIES - usage(db, root) - reserved


def answered(db, ref):
    return db.execute(
        """SELECT id FROM room_posts WHERE reply_to=? AND
        kind IN ('reply_message','submit_result','decision')""",
        (ref,),
    ).fetchone()


def follow_up(db, group, form):
    original = post_record(db, group, form.reply_to)
    root = post_record(db, group, original["root_id"])
    if science.review_selection(db, root["id"]):
        raise Problem("独立科学复核已固定判断和材料。请另发复核。")
    if root["kind"] not in TEAM_KINDS or terminal(db, root["id"]):
        raise Problem("该委托已结束，请重新发起。")
    if usage(db, root["id"]) >= MAX_DELIVERIES:
        raise Problem("本次委托已达到发送次数上限。请查看工作记录，另行发起委托。")
    if (
        form.kind == "decision"
        and original["kind"] == "request_decision"
        and not answered(db, original["id"])
    ):
        targets = [original["sender_id"]]
    elif (
        form.kind == "follow_up"
        and original["kind"] in ("brief", "assign_task", "send_message")
        and not answered(db, original["id"])
    ):
        if db.execute("SELECT 1 FROM task_failures WHERE task_id=?", (original["id"],)).fetchone():
            raise Problem("原请求已中止，请让提出请求的成员重新安排。再次复核时需重新指定提交的文件。")
        if (
            original["sender_id"]
            and db.execute(
                """SELECT 1 FROM room_deliveries d JOIN turns t ON d.turn_id=t.id
               JOIN chats c ON c.id=t.chat_id WHERE d.post_id=? AND
               (t.sent_at IS NULL OR t.status IN ('unknown','stopping') OR t.session_id<>c.session_id)""",
                (original["id"],),
            ).fetchone()
        ):
            raise Problem("尚未确认对方是否收到原请求。请先查看发送状态，必要时重新安排。")
        if available(db, root["id"], pending(db, root["id"])) < 1:
            raise Problem("剩余额度须保留给待处理请求的答复，无法再补充要求。")
        targets = json.loads(original["recipients_json"])
    else:
        raise Problem("这条消息已经处理或不支持跟进。")
    if targets != form.recipients:
        raise Problem("请核对这次跟进的接收人。")
    return root["id"]


def check_quote(db, group, form):
    if form.quote_turn:
        source = one(
            db,
            """SELECT p.* FROM turns t JOIN room_deliveries d ON d.turn_id=t.id
            JOIN room_posts p ON p.id=d.post_id WHERE t.id=? AND t.status='done' AND t.answer<>''
            AND p.room_id=? AND p.epoch=? AND p.kind='message' AND p.root_id=p.id""",
            (form.quote_turn, group["id"], group["epoch"]),
        )
    elif form.quote_post:
        source = post_record(db, group, form.quote_post)
        # Only the researcher can explicitly cite a final return. Peer replies,
        # drafts, attachments and other messages in the commission stay private.
        if (
            form.kind == "message"
            and form.topic_id
            and (
                source["kind"] == "submit_report"
                or (source["kind"] == "submit_result" and source["reply_to"] == source["root_id"])
            )
        ):
            return
        if source["kind"] not in GROUP_KINDS or source["id"] != source["root_id"]:
            raise Problem("只能引用当前安排下的公开群消息、公告或决定。")
    else:
        return
    if source["topic_id"] == form.topic_id:
        return
    if source["topic_id"] and form.project_question:
        origin = agenda.topic(db, group["id"], source["topic_id"])
        if origin["task_id"] == form.project_question.id:
            return
    raise Problem("请在原讨论中引用消息，或从该任务发起委托。")


def same_routes(db, form):
    saved = db.execute(
        "SELECT routes_json FROM group_discussions WHERE post_id=?", (form.id,)
    ).fetchone()
    if saved:
        return form.discussion_mode == "auto" and all(
            engines.matches_plan(route, form.engines.get(mid), mid in form.engines, form.native_tools)
            for mid, route in json.loads(saved["routes_json"]).items()
        )
    return form.discussion_mode == "named" and all(
        engines.matches(
            db,
            tid,
            form.engines.get(mid),
            mid in form.engines,
            form.native_tools if not form.reply_to else None,
        )
        for tid, mid in db.execute(
            "SELECT turn_id,member_id FROM room_deliveries WHERE post_id=?", (form.id,)
        )
    )


def send(path: Path, key: str, form: Post):
    with transaction(path) as db:
        group = room(db, key)
        known = db.execute("SELECT * FROM room_posts WHERE id=?", (form.id,)).fetchone()
        if known:
            if (
                key != known["room_id"]
                or known["sender_id"]
                or not goals.duplicate(db, form)
                or not agenda.same_assignment(db, form)
                or bool(supervision.setting(db, form.id)) != form.supervise
                or autonomy.enabled(db, form.id) != form.autonomous
                or isinstance(json.loads(known["context_json"]), dict) != form.panel
                or json.loads(known["recipients_json"]) != form.recipients
                or not same_routes(db, form)
                or decisions.selection(db, form.id) != form.choice
                or deliverables.requirements(db, form.id)
                != form.model_dump(include={"expected_files", "require_review", "isolated_review"})
                or any(
                    known[k] != v
                    for k, v in form.model_dump(
                        exclude={
                            "recipients",
                            "engines",
                            "native_tools",
                            "discussion_mode",
                            "expected_files",
                            "require_review",
                            "isolated_review",
                            "panel",
                            "supervise",
                            "autonomous",
                            "goal",
                            "continuation",
                            "project_question",
                            "memories",
                            "choice",
                        }
                    ).items()
                )
            ):
                raise Problem("这条消息的操作编号已用于其他内容。")
            return {"id": form.id, "recipients": form.recipients}
        service.check_revision(group, form.revision)
        active(group)
        topic = agenda.topic(db, key, form.topic_id) if form.topic_id else None
        if topic and topic["resolution"]:
            raise Problem("请先重新打开已完成的任务。")
        native_tools = (
            form.kind in ("message", "brief", "assign_task")
            and not form.panel
            and form.native_tools is not False
        )
        root = None
        if form.reply_to:
            root = follow_up(db, group, form)
        elif form.kind == "message":
            if not form.recipients:
                raise Problem("请点名至少一位成员。只留记录时请选择群公告。")
            # A panel is a separate question. Keep the saved reply mode for ordinary messages.
            automatic = form.topic_id in auto_chats(db, group)
            if not form.panel and automatic != (form.discussion_mode == "auto"):
                raise Problem("回复模式已改变，请核对参与成员后再发送。")
            if automatic:
                stop_discussion(db, group, form.topic_id, "研究者已发出新问题")
        elif form.kind == "brief":
            if not group["lead_id"] or form.recipients != [group["lead_id"]]:
                raise Problem("只有当前负责人可以接收自主委托。")
            if form.require_review and (
                issue := deliverables.review_issue(
                    roster(db, key), group["lead_id"], form.expected_files, native=native_tools
                )
            ):
                raise Problem(issue)
        elif form.kind == "assign_task":
            if group["kind"] != "project" or len(form.recipients) != 1:
                raise Problem("请在课题中选择一位执行成员。")
        elif form.kind in ("note", "decision"):
            if form.recipients or (form.kind == "decision" and group["kind"] != "project"):
                raise Problem("发布群公告或记录课题决定不会让成员自动开始工作。")
        else:
            raise Problem("请从原工作跟进。")
        check_quote(db, group, form)
        offer = continuation.validate(db, group, form) if form.continuation else None
        result = enqueue(
            db,
            group,
            key=form.id,
            root=root,
            engine_choices=form.engines,
            native_tools=native_tools,
            **form.model_dump(
                exclude={
                    "native_tools",
                    "id",
                    "engines",
                    "revision",
                    "goal",
                    "continuation",
                    "supervise",
                    "autonomous",
                    "choice",
                    "project_question",
                    "memories",
                }
            ),
        )
        if form.choice:
            decisions.select(db, form)
        if form.supervise:
            db.execute("INSERT INTO supervised_commissions VALUES (?,1,1)", (form.id,))
        if form.autonomous:
            db.execute("INSERT INTO autonomous_commissions VALUES (?)", (form.id,))
        if form.goal:
            goals.register(db, group, form, offer)
        if topic:
            db.execute("UPDATE room_posts SET task_title=? WHERE id=?", (topic["task_title"], form.id))
        elif form.project_question or form.continuation:
            agenda.link(db, group, form)
        if form.memories:
            memory.attach(db, group, form, offer)
        return result


def preview_continuation(path, key, ref, recipient, revision, team):
    with transaction(path, write=False) as db:
        group = room(db, key)
        service.check_revision(group, revision)
        return continuation.preview(db, group, ref, recipient, team=team)


def attention_roots(*, scoped=False):
    """One row per stalled commission or uncertain delivery, for counters and Home."""
    scope = "AND item.room_id=:room" if scoped else ""
    return f"""
    SELECT p.root_id,p.room_id,
        CASE WHEN max(t.status='unknown') THEN 'unknown'
             WHEN max(t.status='blocked') THEN 'blocked'
             WHEN max(t.status='failed') THEN 'failed'
             ELSE 'missing' END AS reason
    FROM room_posts p JOIN rooms r ON r.id=p.room_id
    JOIN room_posts root ON root.id=p.root_id JOIN room_deliveries d ON d.post_id=p.id
    JOIN turns t ON t.id=d.turn_id LEFT JOIN task_failures f ON f.notice_id=p.id
    WHERE p.epoch=r.epoch AND (root.stopped_at IS NULL OR root.kind='message') AND p.root_id IN (
        -- Normal group messages never need a full delivery history. IN also
        -- deduplicates a commission with multiple uncertain deliveries.
        SELECT item.id FROM room_posts item
        WHERE item.kind IN ('brief','assign_task') AND item.id=item.root_id {scope}
        UNION ALL
        SELECT item.root_id FROM turns job JOIN room_deliveries delivery ON delivery.turn_id=job.id
        JOIN room_posts item ON item.id=delivery.post_id
        WHERE job.status IN ('blocked','unknown') {scope}
    )
    GROUP BY p.root_id,p.room_id
    HAVING max(t.status IN ('blocked','unknown')) OR (
        root.kind IN ('brief','assign_task')
        AND NOT EXISTS(SELECT 1 FROM room_posts a WHERE a.root_id=p.root_id AND
            (a.kind='submit_report' OR (a.kind='submit_result' AND a.reply_to=p.root_id)))
        AND (max(f.notice_id IS NOT NULL AND t.status<>'done') OR (
            NOT max(t.status IN ('queued','preparing','running','sending','stopping'))
            AND NOT EXISTS(SELECT 1 FROM room_posts q WHERE q.root_id=p.root_id
                AND q.kind='request_decision' AND NOT EXISTS (
                    SELECT 1 FROM room_posts a WHERE a.reply_to=q.id AND a.kind='decision'))))
    )
    """


def summaries(db):
    result = rows(
        db,
        f"""
        WITH attention AS ({attention_roots()}), work AS (
            SELECT p.room_id, count(*) FILTER (WHERE t.status IN ('queued','preparing','running','sending','stopping')) AS active,
                json_group_array(DISTINCT d.member_id) FILTER (
                    WHERE t.status IN ('preparing','running','sending','stopping')) AS working,
                max(t.updated_at) AS latest
            FROM room_posts p
            JOIN room_deliveries d ON d.post_id=p.id JOIN turns t ON t.id=d.turn_id GROUP BY p.room_id
        )
        , plans AS (
            SELECT room_id, count(*) AS questions, sum(resolution<>'') AS resolved,
                max(updated_at) AS latest FROM project_questions GROUP BY room_id
        )
        SELECT r.*,coalesce(w.active,0) AS active,
            coalesce(plans.questions,0) AS question_count,coalesce(plans.resolved,0) AS resolved_count,
            coalesce(
                (SELECT json_extract(s.member_json,'$.name') || ' · ' || substr(t.answer,1,160)
                 FROM room_deliveries d JOIN turns t ON t.id=d.turn_id JOIN turn_sessions s ON s.turn_id=t.id
                 WHERE d.post_id=shared.id AND t.status='done' AND t.answer<>''
                 ORDER BY t.updated_at DESC,t.seq DESC LIMIT 1),
                substr(shared.body,1,160)
            ) AS preview,
            (SELECT json_group_array(root_id) FROM attention WHERE room_id=r.id) AS unresolved,
            max(r.updated_at,coalesce(w.latest,r.updated_at),coalesce(plans.latest,r.updated_at)) AS latest,
            coalesce(w.working,'[]') AS working,
            (SELECT count(*) FROM room_posts p WHERE p.room_id=r.id AND p.kind='submit_report') AS reports,
            (SELECT count(*) FROM room_posts p WHERE p.room_id=r.id
             AND p.kind='submit_result' AND p.reply_to=p.root_id) AS results,
            (SELECT count(*) FROM room_posts p JOIN room_posts root ON root.id=p.root_id
             WHERE p.room_id=r.id AND p.epoch=r.epoch AND root.stopped_at IS NULL AND p.kind='request_decision'
             AND NOT EXISTS(SELECT 1 FROM room_posts a WHERE a.reply_to=p.id AND a.kind='decision')) AS decisions,
            (SELECT count(*) FROM room_posts p WHERE p.room_id=r.id AND p.epoch=r.epoch
             AND p.kind IN ('brief','assign_task') AND p.root_id=p.id AND p.stopped_at IS NULL
             AND NOT EXISTS(SELECT 1 FROM room_posts a WHERE a.root_id=p.id AND
                (a.kind='submit_report' OR (a.kind='submit_result' AND a.reply_to=p.id)))) AS pending
        FROM rooms r LEFT JOIN work w ON w.room_id=r.id LEFT JOIN plans ON plans.room_id=r.id
        -- Shared conversation only. Never surface a delegate's draft, private commission or earlier scope.
        LEFT JOIN room_posts shared ON shared.id=(
            SELECT p.id FROM room_posts p
            WHERE p.room_id=r.id AND p.epoch=r.epoch AND p.root_id=p.id AND p.topic_id IS NULL
              AND p.kind IN ('message','note','decision')
            ORDER BY p.seq DESC LIMIT 1)
        ORDER BY latest DESC,r.rowid DESC""",
    )
    outstanding = deliverables.outstanding(db)
    members = {}
    for key, mid in db.execute("SELECT room_id,member_id FROM room_members ORDER BY rowid"):
        members.setdefault(key, []).append(mid)
    for item in result:
        needing = outstanding.get(item["id"], set())
        item["review_needed"] = len(needing)
        item["issues"] = len(needing.union(json.loads(item.pop("unresolved"))))
        item["member_ids"] = members.get(item["id"], [])
        item["working"] = json.loads(item["working"])
    return result


def detail(path, key):
    from . import room_folders

    with transaction(path, write=False) as db:
        group = room(db, key)
        members = roster(db, key)
        versions = rows(
            db,
            "SELECT revision,epoch,reason,created_at,settings_json FROM room_versions "
            "WHERE room_id=? ORDER BY revision",
            (key,),
        )
        for v in versions:
            v["settings"] = json.loads(v.pop("settings_json"))
            v["settings"]["members"] = [resources.with_work(p) for p in v["settings"]["members"]]
        posts = rows(
            db,
            """SELECT id,seq,kind,body,revision,epoch,root_id,sender_id,source_turn,reply_to,
            json_extract(context_json,'$.panel_lead') AS panel_lead,
            CASE WHEN EXISTS (SELECT 1 FROM group_discussions g WHERE g.post_id=room_posts.id)
                THEN 'auto' ELSE 'named' END AS discussion_mode,
            quote_turn,quote_post,recipients_json,stopped_at,created_at,topic_id FROM room_posts
            WHERE room_id=? ORDER BY seq""",
            (key,),
        )
        by_post = {}
        for p in posts:
            p.update(
                deliveries=[], files=[], review=None, recipients=json.loads(p.pop("recipients_json"))
            )
            by_post[p["id"]] = p
        handoffs.detail(db, by_post)
        discussions.detail(db, key, by_post)
        decisions.detail(db, key, by_post)
        evidence.detail(db, by_post)
        deliverables.detail(db, by_post)
        goals.detail(db, by_post)
        science.mark_affected(db, group, by_post)
        questions = agenda.detail(db, key, by_post)
        memory.detail(db, key, by_post)
        drafts.detail(db, key, by_post)
        autonomy.detail(db, key, by_post)
        supervision.detail(db, group, by_post)
        if group["stage"] == "active":
            for p in posts:
                if (
                    p["id"] == p["root_id"]
                    and p["kind"] == "brief"
                    and p["epoch"] == group["epoch"]
                    and not terminal(db, p["id"])
                ):
                    closable = stalled(db, p["id"])
                    if closable:
                        p["can_follow_up"] = available(db, p["id"], pending(db, p["id"])) > 0
                    for ref in closable:
                        by_post[ref]["can_close"] = True
        for failure in rows(
            db,
            """SELECT f.task_id,f.notice_id,t.status FROM task_failures f
               JOIN room_posts p ON p.id=f.task_id JOIN turns t ON t.id=f.turn_id WHERE p.room_id=?""",
            (key,),
        ):
            by_post[failure["task_id"]]["failure"] = failure
            if failure["notice_id"]:
                record = by_post[failure["notice_id"]]
                record.update(
                    kind="task_closed" if record["sender_id"] else "delivery_failure", failure=failure
                )
        deliveries = rows(
            db,
            """
            SELECT d.member_id,d.post_id,d.previous_turn,t.id,t.seq,t.revision,t.session_id,t.body,t.quote_id,
                t.status,t.sent_at,t.answer,t.error,t.created_at,t.updated_at,a.materials_json,
                (SELECT count(DISTINCT e.path) FROM room_edits e WHERE e.turn_id=t.id) AS changed_files,
                s.member_json,s.actual_model,s.reason,s.created_at AS started_at,s.native_id IS NOT NULL AS connected,
                (c.session_id=s.id AND p.epoch=r.epoch AND r.stage='active'
                 AND (root.stopped_at IS NULL OR p.kind='message')) AS current
            FROM room_posts p JOIN room_posts root ON root.id=p.root_id JOIN rooms r ON r.id=p.room_id
            JOIN room_deliveries d ON d.post_id=p.id JOIN turns t ON t.id=d.turn_id
            JOIN turn_sessions s ON s.turn_id=t.id JOIN chats c ON c.id=t.chat_id
            JOIN access_log a ON a.chat_id=c.id AND a.revision=t.revision
            WHERE p.room_id=? ORDER BY t.seq""",
            (key,),
        )
        by_turn = {}
        for t in deliveries:
            member = resources.with_work(json.loads(t.pop("member_json")))
            member.pop("instructions", None)
            t.update(
                events=[],
                artifacts=[],
                experiments=[],
                materials=json.loads(t.pop("materials_json")),
                session={
                    "id": t["session_id"],
                    "member": member,
                    "actual_model": t.pop("actual_model"),
                    "created_at": t.pop("started_at"),
                    "connected": t.pop("connected"),
                    "reason": t.pop("reason"),
                },
            )
            by_turn[t["id"]] = t
            by_post[t.pop("post_id")]["deliveries"].append(t)
        for e in rows(
            db,
            """SELECT e.* FROM events e JOIN room_deliveries d ON d.turn_id=e.turn_id
            JOIN room_posts p ON p.id=d.post_id WHERE p.room_id=? ORDER BY e.id""",
            (key,),
        ):
            by_turn[e["turn_id"]]["events"].append(e)
        service.attach_runs(db, by_turn)
        for turn in by_turn.values():
            if choice := turn.get("engine"):
                turn["session"]["member"].update(choice)
                attempts = turn.get("attempts", [])
                turn["session"]["actual_model"] = attempts[-1]["actual_model"] if attempts else None
        for a in rows(
            db,
            """SELECT a.id,a.turn_id,a.name,a.size,a.sha256 FROM artifacts a
            JOIN room_deliveries d ON d.turn_id=a.turn_id JOIN room_posts p ON p.id=d.post_id
            WHERE p.room_id=? ORDER BY a.rowid""",
            (key,),
        ):
            by_turn[a["turn_id"]]["artifacts"].append(a)
        topics = rows(
            db,
            """SELECT t.id,t.task_id,t.title,t.created_at FROM task_topics t JOIN project_questions q ON t.task_id=q.id
               WHERE q.room_id=? ORDER BY t.rowid""",
            (key,),
        )
        by_topic = {t["id"]: {} for t in topics}
        by_topic[None] = {}
        for topic_id, mid, sid in db.execute(
            """SELECT x.topic_id,x.member_id,c.session_id FROM room_channels x JOIN chats c ON c.id=x.chat_id
               WHERE x.room_id=? AND x.epoch=? AND x.scope=''""",
            (key, group["epoch"]),
        ):
            if choice := engines.selected(db, sid):
                by_topic[topic_id][mid] = choice
        automatic = auto_chats(db, group)
        for topic in topics:
            topic["discussion_mode"] = "auto" if topic["id"] in automatic else "named"
            topic["engines"] = by_topic[topic["id"]]
        group.pop("native_tools")
        return {
            **group,
            "discussion_mode": "auto" if None in automatic else "named",
            "members": members,
            "engines": by_topic[None],
            "topics": topics,
            "directory": room_folders.summary(db, key),
            "posts": posts,
            "questions": questions,
            "versions": versions,
            "max_deliveries": MAX_DELIVERIES,
            "supervision_limits": {
                "commission": supervision.PER_COMMISSION,
                "goal": supervision.PER_GOAL,
            },
            "review_issue": deliverables.review_issue(members, group["lead_id"], native=True),
            "review_formats": sorted(INPUT_FORMATS),
        }
