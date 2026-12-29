"""Researcher-authored goals, scoped to one project, with immutable revisions."""

import json

from . import continuation, memory
from .db import Problem, encode, new_id, now, one, rows, transaction
from .materials import digest
from .models import ResearchGoal, ReviseGoal


def signature(form):
    # Preserve the stored signature of v6 requests without follow-up authority.
    exclude = {"supervise"} if not getattr(form, "supervise", False) else set()
    if not getattr(form, "autonomous", False):
        exclude.add("autonomous")
    if not getattr(form, "project_question", None):
        exclude.add("project_question")
    if not getattr(form, "memories", None):
        exclude.add("memories")
    return digest(encode(form.model_dump(exclude=exclude)).encode())


def current(db, root):
    # A completed commission must still display the last revision *of that
    # commission*, never a later owner's question or new acceptance criteria.
    row = db.execute(
        """SELECT v.* FROM goal_revisions v JOIN room_posts p ON p.id=v.post_id
           WHERE p.root_id=? ORDER BY v.revision DESC LIMIT 1""",
        (root,),
    ).fetchone()
    return dict(row) if row else None


def spec(version, root):
    if not version:
        return ResearchGoal(question=root["body"]).model_dump()
    return {k: version[k] for k in ResearchGoal.model_fields}


def check_source(db, group, root):
    record = db.execute(
        """SELECT g.* FROM goals g JOIN goal_commissions c ON c.goal_id=g.id
           WHERE c.root_id=? AND g.room_id=?""",
        (root["id"], group["id"]),
    ).fetchone()
    if not record:
        return 0
    # A stopped or superseded attempt without a report must not strand the
    # researcher. They can start again from the last finished report.
    if db.execute(
        """SELECT 1 FROM goal_commissions c JOIN room_posts p ON p.id=c.root_id
           WHERE c.goal_id=? AND p.seq>? AND
             ((p.epoch=? AND p.stopped_at IS NULL) OR EXISTS (
                  SELECT 1 FROM room_posts a WHERE a.root_id=p.id AND
                     (a.kind='submit_report' OR (a.kind='submit_result' AND a.reply_to=p.id))))""",
        (record["id"], root["seq"], group["epoch"]),
    ).fetchone():
        raise Problem("这个问题已有后续委托。请查看最新进展或从最近的正式报告继续。")
    return record["revision"]


def append(db, goal_id, post, fields, reason, request=None):
    revision = one(db, "SELECT revision FROM goals WHERE id=?", (goal_id,))["revision"]
    owner = json.loads(post["recipients_json"])[0]
    db.execute(
        """INSERT INTO goal_revisions
           (goal_id,revision,post_id,owner_id,question,criteria,scope,stop_when,reason,request_sha256,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            goal_id,
            revision,
            post["id"],
            owner,
            fields["question"],
            fields["criteria"],
            fields["scope"],
            fields["stop_when"],
            reason,
            request,
            now(),
        ),
    )
    return revision


def start(db, root, fields, request=None):
    key = new_id()
    db.execute("INSERT INTO goals VALUES (?,?,1,?)", (key, root["room_id"], now()))
    append(db, key, root, fields, "原始委托", request)
    db.execute("INSERT INTO goal_commissions VALUES (?,?,1,NULL,'{}')", (root["id"], key))
    return key


def register(db, group, form, offer):
    post = one(db, "SELECT * FROM room_posts WHERE id=?", (form.id,))
    if not offer:
        start(db, post, form.goal.model_dump(), signature(form))
        return
    root, _ = continuation.source(db, group["id"], form.continuation.source_report_id)
    previous = current(db, root["id"])
    goal_id = previous["goal_id"] if previous else start(db, root, spec(None, root))
    db.execute("UPDATE goals SET revision=revision+1 WHERE id=?", (goal_id,))
    revision = append(db, goal_id, post, form.goal.model_dump(), "继续研究", signature(form))
    db.execute(
        "INSERT INTO goal_commissions VALUES (?,?,?,?,?)",
        (
            post["id"],
            goal_id,
            revision,
            form.continuation.source_report_id,
            encode(continuation.selection(form, offer)),
        ),
    )


def duplicate(db, form):
    stored = db.execute(
        "SELECT request_sha256 FROM goal_revisions WHERE post_id=?", (form.id,)
    ).fetchone()
    expected = signature(form) if form.goal else None
    return (stored[0] if stored else None) == expected


def revise(path, key, root_id, form: ReviseGoal):
    from . import rooms, service

    with transaction(path) as db:
        group = rooms.room(db, key)
        known = db.execute(
            """SELECT p.room_id,p.root_id,p.kind,v.request_sha256,v.revision FROM room_posts p
               LEFT JOIN goal_revisions v ON v.post_id=p.id WHERE p.id=?""",
            (form.id,),
        ).fetchone()
        if known:
            if (
                known["room_id"] != key
                or known["root_id"] != root_id
                or known["kind"] != "follow_up"
                or known["request_sha256"] != signature(form)
            ):
                raise Problem("这个修订操作号已用于其他内容。")
            return {"id": form.id, "goal_revision": known["revision"]}
        service.check_revision(group, form.revision)
        rooms.active(group)
        root = rooms.post_record(db, group, root_id)
        if (
            root["id"] != root["root_id"]
            or root["kind"] not in rooms.TEAM_KINDS
            or rooms.terminal(db, root_id)
        ):
            raise Problem("仅可修订尚未结束的原始委托。")
        previous = current(db, root_id)
        if form.goal_revision != (previous["revision"] if previous else 0):
            raise Problem("这项目标已有新修订，请核对后再保存。")
        if spec(previous, root) == form.goal.model_dump():
            raise Problem("目标和判据没有变化。只需说明情况时可补充要求。")
        if rooms.available(db, root_id, rooms.pending(db, root_id)) < 1:
            raise Problem("剩余额度已为答复保留，不能投递修订。请先核对当前委托。")
        owner = json.loads(root["recipients_json"])
        goal_id = previous["goal_id"] if previous else start(db, root, spec(None, root))
        db.execute("UPDATE goals SET revision=revision+1 WHERE id=?", (goal_id,))
        rooms.enqueue(
            db,
            group,
            key=form.id,
            kind="follow_up",
            root=root_id,
            recipients=owner,
            body="研究者已修订目标。变更原因：" + form.reason,
            reply_to=root_id,
        )
        post = one(db, "SELECT * FROM room_posts WHERE id=?", (form.id,))
        version = append(db, goal_id, post, form.goal.model_dump(), form.reason, signature(form))
        return {"id": form.id, "goal_revision": version}


def is_owner(who):
    return not who.isolated and json.loads(who.root["recipients_json"]) == [who.member_id]


def context(db, who):
    if not is_owner(who):
        return {}
    version = current(db, who.root["id"])
    if not version:
        return {}
    data = {
        "research_goal": {
            "id": version["goal_id"],
            "revision": version["revision"],
            "source": version["post_id"],
            "reason": version["reason"],
            **spec(version, who.root),
        },
    }
    link = one(db, "SELECT * FROM goal_commissions WHERE root_id=?", (who.root["id"],))
    if who.post["id"] == who.root["id"] and (notes := memory.context(db, who.root["id"])):
        data["selected_memories"] = notes
    if link["source_report_id"]:
        data.update(continuation.context(db, link, who.member_id))
    return data


def changed(db, turn):
    return bool(
        db.execute(
            """SELECT 1 FROM room_deliveries d JOIN room_posts p ON p.id=d.post_id
           JOIN room_posts root ON root.id=p.root_id JOIN goal_commissions c ON c.root_id=root.id
           JOIN goals g ON g.id=c.goal_id JOIN turns t ON t.id=d.turn_id
           JOIN room_channels ch ON ch.chat_id=t.chat_id
           LEFT JOIN context_receipts a ON a.turn_id=d.turn_id AND a.ended_at IS NULL
           WHERE d.turn_id=? AND ch.scope=root.id AND d.member_id=json_extract(root.recipients_json,'$[0]')
             AND json_extract(a.scope_json,'$.goal_revision') IS NOT g.revision""",
            (turn,),
        ).fetchone()
    )


def ensure_current(db, turn):
    if changed(db, turn):
        raise Problem("研究目标已修订。旧口径不能再派工或提交，请结束本轮等待新要求。")


def detail(db, posts):
    keys = encode(list(posts))
    for row in rows(
        db,
        """SELECT c.root_id,c.goal_id,c.source_report_id,c.selection_json,v.post_id,v.owner_id,
                  v.revision,v.question,v.criteria,v.scope,v.stop_when,v.reason,v.created_at
           FROM goal_commissions c JOIN room_posts p ON p.root_id=c.root_id
           JOIN goal_revisions v ON v.post_id=p.id WHERE c.root_id IN (SELECT value FROM json_each(?))
           ORDER BY v.revision""",
        (keys,),
    ):
        root = posts[row.pop("root_id")]
        report = row.pop("source_report_id")
        selection = json.loads(row.pop("selection_json"))
        goal = root.setdefault(
            "research_goal",
            {
                "id": row.pop("goal_id"),
                "source_report_id": report,
                "selection": selection,
                "versions": [],
            },
        )
        goal["versions"].append(row)
        posts[row["post_id"]]["goal_revision"] = row["revision"]
        if report:
            posts[report]["continued_by"] = root["id"]
