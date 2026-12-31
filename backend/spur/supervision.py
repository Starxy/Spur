"""Bounded, opt-in contact after a normal end without a formal return.

The same read-only assessment drives both the researcher's preview and the
write transaction. A notice never consumes an outstanding task's return.
"""

import json

from .db import Problem, encode, new_id, now, rows, transaction

PER_COMMISSION = 2
PER_GOAL = 4


def setting(db, root):
    return db.execute("SELECT * FROM supervised_commissions WHERE root_id=?", (root,)).fetchone()


def active_assignments(db, who, waiting):
    """Earlier ordinary assignments still in flight in this requester's session."""
    if not who.supervised or who.group["lead_id"] != who.member_id:
        return {}
    if not setting(db, who.root["id"])["enabled"]:
        return {}
    # A review has a distinct file/version contract. An intentional fan-out
    # within one turn doesn't arise from waking up on another member's reply.
    earlier = {
        row[0]
        for row in db.execute(
            """SELECT p.id FROM room_posts p JOIN turns src ON src.id=p.source_turn
               JOIN turns me ON me.id=? AND me.chat_id=src.chat_id AND me.session_id=src.session_id
               WHERE p.root_id=? AND p.sender_id=? AND p.kind='assign_task' AND src.seq<me.seq
               AND NOT EXISTS(SELECT 1 FROM post_files f WHERE f.post_id=p.id)""",
            (who.turn, who.root["id"], who.member_id),
        )
    }
    return {
        p["id"]: p["target"]
        for p in waiting
        if p["id"] in earlier and p["status"] in ("queued", "preparing", "sending", "running")
    }


def configure(path, key, ref, form):
    from . import rooms, service

    with transaction(path) as db:
        group = rooms.room(db, key)
        service.check_revision(group, form.revision)
        rooms.active(group)
        root = rooms.post_record(db, group, ref)
        if (
            rooms.terminal(db, ref)
            or not db.execute(
                """UPDATE supervised_commissions SET enabled=?,version=version+1
               WHERE root_id=? AND version=? AND enabled<>?""",
                (form.enabled, ref, form.version, form.enabled),
            ).rowcount
        ):
            raise Problem("跟进设置或委托状态已变化，请刷新后核对。")
        db.execute("UPDATE rooms SET updated_at=? WHERE id=?", (now(), key))
        if form.enabled:
            schedule(db, group, root)
        return assess(db, group, root)


def reason(db, post):
    row = db.execute("SELECT reason FROM supervision_events WHERE post_id=?", (post,)).fetchone()
    return row[0] if row else None


def budget(db, root):
    used, total = db.execute(
        """SELECT count(*) FILTER (WHERE e.root_id=?),count(*) FROM supervision_events e
           WHERE e.root_id=? OR e.root_id IN (
             SELECT b.root_id FROM goal_commissions a JOIN goal_commissions b ON b.goal_id=a.goal_id
             WHERE a.root_id=?)""",
        (root, root, root),
    ).fetchone()
    return {
        "used": used,
        "limit": PER_COMMISSION,
        "goal_used": total,
        "goal_limit": PER_GOAL,
        "remaining": min(PER_COMMISSION - used, PER_GOAL - total),
    }


def assess(db, group, root):
    from . import rooms

    key = root["id"]
    rule = setting(db, key)
    result = {
        "enabled": bool(rule and rule["enabled"]),
        "version": rule["version"] if rule else 0,
        **budget(db, key),
    }

    def status(name, **info):
        return {**result, "status": name, **info}

    if root["epoch"] != group["epoch"] or rooms.terminal(db, key):
        return status("ended")
    if group["stage"] != "active":
        return status("paused")
    deliveries = rows(
        db,
        """
        SELECT t.id,t.status,t.sent_at,t.chat_id,t.session_id=c.session_id AS current,
            p.id AS post,d.member_id,p.kind
        FROM room_posts p JOIN room_deliveries d ON d.post_id=p.id
        JOIN turns t ON t.id=d.turn_id JOIN chats c ON c.id=t.chat_id
        WHERE p.root_id=? ORDER BY t.seq""",
        (key,),
    )
    if any(t["status"] in ("unknown", "blocked") or not t["current"] for t in deliveries):
        return status("receipt")
    waiting = rooms.pending(db, key)
    if any(p["kind"] == "request_decision" for p in waiting):
        return status("decision")
    if any(t["status"] in ("queued", "preparing", "sending", "running", "stopping") for t in deliveries):
        return status("working")
    if not deliveries or any(t["status"] != "done" or not t["sent_at"] for t in deliveries):
        return status("manual")
    if not result["remaining"] or rooms.available(db, key, waiting) < 1:
        return status("budget")
    if waiting:
        stalled = rooms.stalled(db, key)
        # One recipient sees its entire open inbox in list_tasks. Do not
        # re-notify the second task after a no-op or after closing the first.
        seen = {
            row[0]
            for row in db.execute(
                """SELECT x.value FROM supervision_events e,json_each(e.progress) x
                   WHERE e.root_id=? AND e.reason='missing_return'""",
                (key,),
            )
        }
        inbox = {}
        for p in waiting:
            if p["id"] in stalled and p["id"] not in seen:
                inbox.setdefault(p["sender_id"], []).append(p["id"])
        candidates = [(ids[0], mid, "missing_return", encode(ids)) for mid, ids in inbox.items()]
        if not inbox and stalled:
            return status("no_progress")
    else:
        # Only an actual decision, result or revision can reset the idle key.
        progress = db.execute(
            """
            SELECT p.id FROM room_posts p WHERE p.root_id=? AND
              (p.kind IN ('decision','submit_result','reply_message') OR
                EXISTS(SELECT 1 FROM goal_revisions g WHERE g.post_id=p.id))
            ORDER BY p.seq DESC LIMIT 1""",
            (key,),
        ).fetchone()
        candidates = [(key, group["lead_id"], "no_report", progress[0] if progress else key)]
    for subject, recipient, why, progress in candidates:
        if not db.execute(
            "SELECT 1 FROM supervision_events WHERE root_id=? AND subject_id=? AND reason=? AND progress=?",
            (key, subject, why, progress),
        ).fetchone():
            return status(
                "ready" if result["enabled"] else "manual",
                subject=subject,
                recipient=recipient,
                reason=why,
                progress=progress,
            )
    return status("no_progress" if candidates else "manual")


def schedule(db, group, root):
    from . import rooms

    if not (rule := setting(db, root["id"])) or not rule["enabled"]:
        return
    plan = assess(db, group, root)
    if plan["status"] != "ready":
        return
    key = new_id()
    body = (
        "对方已结束本轮工作，但你还没收到正式答复。请核对待办，决定是否催交、结束等待后改派或说明限制。"
        if plan["reason"] == "missing_return"
        else "团队已经停止运行，尚未向研究者提交报告。请核对已有证据，能交付时正式汇报，"
        "仍有缺口时补查、说明限制或请研究者决定。"
    )
    rooms.enqueue(
        db,
        group,
        key=key,
        kind="follow_up",
        recipients=[plan["recipient"]],
        body=body,
        root=root["id"],
        reply_to=plan["subject"],
    )
    db.execute(
        "INSERT INTO supervision_events VALUES (?,?,?,?,?)",
        (key, root["id"], plan["subject"], plan["reason"], plan["progress"]),
    )


def completed(db, turn):
    from . import rooms

    root = db.execute(
        """SELECT r.* FROM room_deliveries d JOIN room_posts p ON p.id=d.post_id
           JOIN room_posts r ON r.id=p.root_id JOIN supervised_commissions s ON s.root_id=r.id AND s.enabled
           WHERE d.turn_id=?""",
        (turn,),
    ).fetchone()
    if root:
        schedule(db, rooms.room(db, root["room_id"]), root)


def detail(db, group, posts):
    for p in posts.values():
        if (
            p["kind"] == "brief"
            and p["id"] == p["root_id"]
            and (p["epoch"] == group["epoch"] or setting(db, p["id"]))
        ):
            p["supervision"] = assess(db, group, p)
    for record in db.execute(
        "SELECT post_id,reason FROM supervision_events WHERE post_id IN (SELECT value FROM json_each(?))",
        (encode(list(posts)),),
    ):
        kind = "reminder" if record["reason"] == "remind" else "supervision"
        posts[record["post_id"]].update(kind=kind, reason=record["reason"])


def can_remind(db, root, task, waiting):
    from . import rooms

    rule = setting(db, root)
    return bool(
        rule
        and rule["enabled"]
        and budget(db, root)["remaining"] > 0
        and rooms.available(db, root, waiting) > 0
        and any(p["id"] == task and p["status"] == "done" for p in waiting)
        and not any(p["kind"] == "request_decision" for p in waiting)
        and not db.execute(
            "SELECT 1 FROM supervision_events WHERE root_id=? AND subject_id=? AND reason='remind'",
            (root, task),
        ).fetchone()
        and not db.execute(
            """SELECT 1 FROM room_posts p JOIN room_deliveries d ON d.post_id=p.id
            JOIN turns t ON t.id=d.turn_id JOIN chats c ON c.id=t.chat_id
            WHERE p.root_id=? AND (t.status IN ('unknown','blocked') OR t.session_id<>c.session_id)""",
            (root,),
        ).fetchone()
    )


def remind(db, who, task, request, body):
    from . import rooms

    root = who.root["id"]
    subject = task["id"]
    if (
        rooms.terminal(db, root)
        or subject not in rooms.stalled(db, root)
        or not can_remind(db, root, subject, rooms.pending(db, root))
    ):
        raise Problem("该请求不再允许催交。请核对 list_tasks 里的可用操作和剩余额度。")
    key = new_id()
    rooms.enqueue(
        db,
        who.group,
        key=key,
        kind="follow_up",
        recipients=json.loads(task["recipients_json"]),
        body=body,
        root=root,
        sender=who.member_id,
        source=who.turn,
        request=request,
        reply_to=subject,
    )
    db.execute("INSERT INTO supervision_events VALUES (?,?,?,'remind',?)", (key, root, subject, subject))
    return {"id": key, "state": "queued"}
