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
        raise Problem("请从 list_members 选择不同的同伴，使用当前 address 或完整 id。")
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
            raise Problem("该会商操作号已用于不同的同伴或问题。")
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
                raise Problem("该操作号已用于其他请求。")
            keys.append(question["id"])
            db.execute("INSERT INTO discussion_questions VALUES(?,?)", (question["id"], keys[0]))
    return {
        "id": keys[0],
        "questions": [{"member_id": m, "message_id": k} for m, k in zip(members, keys, strict=True)],
        **({"duplicate": True} if previous else {"state": "queued"}),
    }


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
           LEFT JOIN room_deliveries delivery ON delivery.post_id=a.id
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
        """SELECT d.question_id,d.discussion_id,a.id AS reply_id FROM discussion_questions d
                          JOIN room_posts q ON q.id=d.question_id
                          LEFT JOIN room_posts a ON a.reply_to=q.id AND a.kind='reply_message'
                          WHERE q.room_id=?""",
        (room_id,),
    ):
        posts[row["question_id"]]["discussion_id"] = row["discussion_id"]
        if row["reply_id"]:
            posts[row["reply_id"]]["discussion_id"] = row["discussion_id"]
