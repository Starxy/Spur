"""One research question, several ordinary point-to-point deliveries.

A discussion is an index over existing consultations, not another chat or
another permission scope. Everything happens inside the caller's savepoint.
"""

import json

from .db import Problem, new_id, rows


def convene(db, who, args, addresses, send):
    by_address = {a: mid for mid, a in addresses.items()}
    members = [by_address.get(value, value) for value in args["member_ids"]]
    if who.member_id in members or set(members) - who.people.keys() or len(set(members)) != len(members):
        raise Problem("请从 list_members 选择不同的成员，使用当前 address 或完整 id。")
    previous = rows(
        db,
        """SELECT q.id,q.body,q.recipients_json
        FROM room_posts first JOIN discussion_questions d ON first.id=d.discussion_id
        JOIN room_posts q ON d.question_id=q.id
        WHERE first.root_id=? AND first.sender_id=? AND first.request_id=? ORDER BY q.seq""",
        (who.root["id"], who.member_id, args["request_id"]),
    )
    if previous:
        if (
            members != [json.loads(q["recipients_json"])[0] for q in previous]
            or args["body"] != previous[0]["body"]
        ):
            raise Problem("此操作编号已用于其他会商成员或问题。")
        keys = [q["id"] for q in previous]
    else:
        keys = []
        for member in members:
            question = send(
                {
                    "member_id": member,
                    "body": args["body"],
                    "request_id": args["request_id"] if not keys else new_id(),
                }
            )
            if question.get("duplicate"):
                raise Problem("此操作编号已用于其他请求。")
            keys.append(question["id"])
            db.execute("INSERT INTO discussion_questions VALUES(?,?)", (question["id"], keys[0]))
    return {
        "id": keys[0],
        "questions": [{"member_id": m, "message_id": k} for m, k in zip(members, keys, strict=True)],
        **({"duplicate": True} if previous else {"state": "queued"}),
    }


def share_delivery(db, reply_id, chat):
    """Only consecutive replies to the same discussion may share a first attempt.

    Both enqueue and claim use BEGIN IMMEDIATE. Once any attempt has begun,
    including an unsent attempt later returned to the queue, its input is frozen.
    Never hold a reply back to await another one.
    """
    match = db.execute(
        """SELECT d.post_id FROM room_posts p
           JOIN discussion_questions topic ON topic.question_id=p.reply_to
           JOIN room_posts prev ON prev.seq=(
               SELECT max(seq) FROM room_posts WHERE room_id=p.room_id AND seq<p.seq
           )
           JOIN discussion_questions before ON before.question_id=prev.reply_to
           LEFT JOIN discussion_batches b ON b.reply_id=prev.id
           JOIN room_deliveries d ON d.post_id=coalesce(b.first_reply_id,prev.id)
           JOIN turns t ON t.id=d.turn_id
           WHERE p.id=? AND prev.kind='reply_message' AND p.kind='reply_message'
             AND topic.discussion_id=before.discussion_id AND prev.root_id=p.root_id
             AND prev.revision=p.revision AND prev.epoch=p.epoch
             AND prev.recipients_json=p.recipients_json
             AND t.chat_id=? AND t.session_id=? AND t.revision=?
             AND t.status='queued' AND t.sent_at IS NULL
             AND NOT EXISTS (SELECT 1 FROM context_receipts a WHERE a.turn_id=t.id)""",
        (reply_id, chat["id"], chat["session_id"], chat["revision"]),
    ).fetchone()
    if not match:
        return False
    db.execute("INSERT INTO discussion_batches VALUES(?,?)", (reply_id, match[0]))
    return True


def also_received(db, first_id):
    return rows(
        db,
        """SELECT p.id, p.reply_to, p.body, p.sender_id,
                  json_extract(s.member_json,'$.name') AS author
           FROM discussion_batches b JOIN room_posts p ON p.id=b.reply_id
           JOIN turns t ON t.id=p.source_turn JOIN sessions s ON s.id=t.session_id
           WHERE b.first_reply_id=? ORDER BY p.seq""",
        (first_id,),
    )


def inbox(db, who):
    """Only the asker can see these rows, and no reply pre-empts the delivery sequence."""
    groups = {}
    for row in db.execute(
        """SELECT q.id, d.discussion_id, q.body, r.member_id, a.id AS reply_id, a.body AS answer,
                  t.seq,t.status,me.seq AS current_seq, f.task_id AS failed
           FROM room_posts q JOIN discussion_questions d ON q.id=d.question_id
           JOIN room_deliveries r ON r.post_id=q.id
           JOIN turns sender ON q.source_turn=sender.id
           JOIN turns me ON sender.session_id=me.session_id AND me.id=?
           LEFT JOIN room_posts a ON a.reply_to=q.id AND a.kind='reply_message'
           LEFT JOIN discussion_batches b ON b.reply_id=a.id
           LEFT JOIN room_deliveries delivery ON delivery.post_id=coalesce(b.first_reply_id,a.id)
           LEFT JOIN turns t ON delivery.turn_id=t.id AND t.session_id=me.session_id
           LEFT JOIN task_failures f ON f.task_id=q.id
           WHERE q.root_id=? AND q.sender_id=? ORDER BY q.seq""",
        (who.turn, who.root["id"], who.member_id),
    ):
        topic = groups.setdefault(
            row["discussion_id"],
            {"id": row["discussion_id"], "question": row["body"][:300], "responses": []},
        )
        state = {"message_id": row["id"], "member_id": row["member_id"]}
        if row["failed"]:
            state["status"] = "closed"
        elif not row["reply_id"]:
            state["status"] = "waiting"
        elif row["seq"] == row["current_seq"] or (
            row["status"] == "done" and row["seq"] < row["current_seq"]
        ):
            state.update(status="delivered", reply_id=row["reply_id"], preview=row["answer"][:400])
        else:
            state["status"] = "returning" if row["status"] == "queued" else "check_receipt"
        topic["responses"].append(state)
    return list(groups.values())


def detail(db, room_id, posts):
    if not posts:
        return
    for row in db.execute(
        """SELECT d.question_id,d.discussion_id,a.id AS reply_id,b.first_reply_id FROM discussion_questions d
                          JOIN room_posts q ON q.id=d.question_id
                          LEFT JOIN room_posts a ON a.reply_to=q.id AND a.kind='reply_message'
                          LEFT JOIN discussion_batches b ON b.reply_id=a.id
                          WHERE q.room_id=?""",
        (room_id,),
    ):
        posts[row["question_id"]]["discussion_id"] = row["discussion_id"]
        if row["reply_id"]:
            posts[row["reply_id"]]["discussion_id"] = row["discussion_id"]
        if row["first_reply_id"]:
            posts[row["reply_id"]]["delivered_with"] = row["first_reply_id"]
