"""Member, chat and access changes are committed together with their work queue."""

import json
import unicodedata
from pathlib import Path

from . import engines, notebook, profiles, resources
from . import receipts as runtime_receipts
from .db import Problem, WriteTarget, encode, event, new_id, now, one, rows, transaction, write_scope
from .models import Access, Chat, EditMember, Member, Message

ACTIVE = ("queued", "preparing", "sending", "running", "stopping")
UNRESOLVED = ("blocked", "unknown")
PUBLIC_MEMBER = (
    "id,revision,name,role,instructions,runtime,model,terminal,color,disabled,created_at,updated_at"
)


def member(db, key: str):
    return resources.with_work(
        one(
            db,
            f"SELECT {PUBLIC_MEMBER},settings_json FROM members LEFT JOIN member_work ON id=member_id WHERE id=?",
            (key,),
        )
    )


def chat(db, key: str):
    return one(
        db,
        "SELECT * FROM chats WHERE id=? AND NOT EXISTS "
        "(SELECT 1 FROM room_channels WHERE chat_id=chats.id)",
        (key,),
    )


def grants(db, key: str):
    return [
        r[0] for r in db.execute("SELECT material_id FROM grants WHERE chat_id=? ORDER BY 1", (key,))
    ]


def check_revision(row, revision):
    if revision != row["revision"]:
        raise Problem("设置或材料授权已更改。请重新核对接收方和授权，再继续操作。")


def check_enabled(person):
    if person["disabled"]:
        raise Problem("成员已停用，请先恢复成员。")


def log_access(db, item, reason):
    db.execute(
        "INSERT INTO access_log(chat_id,revision,session_id,materials_json,reason,created_at) "
        "VALUES (?,?,?,?,?,?)",
        (
            item["id"],
            item["revision"],
            item["session_id"],
            encode(grants(db, item["id"])),
            reason,
            now(),
        ),
    )


def new_session(db, item, reason):
    person = member(db, item["member_id"])
    channel = db.execute(
        """SELECT c.scope,c.room_id,w.settings_json,r.kind,r.revision,(p.id=r.id AND m.can_ask) AS consult,
                  json_extract(g.selection_json,'$.claim_review') AS claim_review
        FROM room_channels c LEFT JOIN room_work w
          ON c.room_id=w.room_id AND c.member_id=w.member_id
        LEFT JOIN room_posts p ON p.id=c.scope LEFT JOIN room_posts r ON r.id=p.root_id
        LEFT JOIN goal_commissions g ON g.root_id=p.id
        LEFT JOIN room_members m ON m.room_id=c.room_id AND m.member_id=c.member_id
        WHERE c.chat_id=?""",
        (item["id"],),
    ).fetchone()
    if channel:
        if channel["scope"]:
            original = profiles.original(db, channel["room_id"], channel["revision"])
            profiles.at_revision(db, person, original["members"][item["member_id"]])
        # Group messages never inherit the capabilities of a project commission.
        person.update(
            resources.with_work(
                {"settings_json": channel["settings_json"] if channel["scope"] else None}
            )
        )
        # Apply the room's model to its own conversations only. Revisions
        # preserve the resolved pair even if the directory changes later.
        if not channel["scope"] and (
            engine := json.loads(channel["settings_json"] or "{}").get("engine")
        ):
            person.update(engine)
        if channel["scope"] and channel["kind"] == "message":
            # A panel may read its assigned methods and shared packet only.
            person.update(
                tools=[name for name in person["tools"] if name == "search_material"],
                terminal="off",
                environment="standard",
                library=[],
            )
        elif channel["claim_review"]:
            # This session has its own explicit subset of the reviewer's grants.
            # Preserve the selected runtime, never inherit private tools or instructions.
            review = json.loads(channel["claim_review"])
            python = review["python"]
            # A library grant stays searchable. It must never turn into an
            # attachment in the reviewer's workspace, even for Python reviews.
            library = [key for key in person.get("library", []) if key in review["materials"]]
            tools = ["search_material"] if "search_material" in person["tools"] else []
            if python:
                tools.extend(["write_output", "run_python"])
            person.update(
                instructions="",
                role="独立科学复核",
                terminal="off",
                library=library,
                skills=[],
                environment="python" if python else "standard",
                tools=tools,
            )
    # Freeze the cross-version tool with this commission's grants. A single
    # direct attachment still uses only the existing in-file search.
    if (
        channel
        and channel["scope"]
        and channel["kind"] != "message"
        and "search_material" in person["tools"]
        and (person.get("library") or len(grants(db, item["id"])) > 1)
    ):
        person["tools"].append("search_library")
    if not channel or channel["kind"] != "brief":
        person["tools"] = resources.personal_tools(person["tools"])
    elif not channel["consult"]:
        # An isolated review never inherits peer contact from the commission.
        person["tools"] = [t for t in person["tools"] if t != "convene"]
    db.execute(
        "INSERT INTO sessions(id,chat_id,member_json,reason,created_at) VALUES (?,?,?,?,?)",
        (item["session_id"], item["id"], encode(person), reason, now()),
    )


def request_stop(db, turn, reason, *, defer_unsent=False):
    # Invalidate access immediately. Only the worker can confirm an in-flight interruption.
    state = turn["status"]
    if state not in ACTIVE:
        return
    if defer_unsent and state == "preparing":
        db.execute("INSERT OR IGNORE INTO deferred_turns VALUES (?)", (turn["id"],))
    elif not defer_unsent:
        db.execute("DELETE FROM deferred_turns WHERE turn_id=?", (turn["id"],))
    target = "cancelled" if state == "queued" else "stopping"
    db.execute(
        "UPDATE turns SET status=?,ticket_hash=NULL,expires=NULL,error=?,updated_at=? WHERE id=?",
        (target, reason, now(), turn["id"]),
    )
    if state != "stopping":
        event(db, turn["id"], "stop", "已取消排队" if target == "cancelled" else "已请求中断", reason)


def advance(db, item, reason: str, *, isolate: bool):
    if isolate:
        for turn in rows(db, "SELECT id,status FROM turns WHERE session_id=?", (item["session_id"],)):
            request_stop(db, turn, reason)
        item["session_id"] = new_id()
        new_session(db, item, reason)
    item["revision"] += 1
    item["updated_at"] = now()
    db.execute(
        "UPDATE chats SET revision=:revision,session_id=:session_id,updated_at=:updated_at WHERE id=:id",
        item,
    )
    log_access(db, item, reason)


def save_member(path: WriteTarget, form: Member, key: str | None = None):
    with write_scope(path) as db:
        previous = member(db, key) if key else None
        resources.validate(db, form)
        data = form.model_dump()
        data.update(
            id=key or new_id(), name_key=unicodedata.normalize("NFKC", form.name).casefold(), at=now()
        )
        if db.execute("SELECT 1 FROM members WHERE name_key=:name_key AND id<>:id", data).fetchone():
            raise Problem("已有同名成员，包括已停用的成员。请换个名字。")
        settings = resources.policy(data)
        settings.pop("terminal")
        if not previous:
            db.execute(
                "INSERT INTO members VALUES "
                "(:id,1,:name,:name_key,:role,:instructions,:runtime,:model,:terminal,:color,0,:at,:at)",
                data,
            )
        else:
            assert isinstance(form, EditMember)
            check_revision(previous, form.revision)
            changes = {k for k in form.model_dump() if data[k] != previous[k]}
            if not changes:
                return previous
            profiles.remember(db, previous)
            db.execute(
                "UPDATE members SET name=:name,name_key=:name_key,role=:role,instructions=:instructions,"
                "runtime=:runtime,model=:model,terminal=:terminal,color=:color,disabled=:disabled,"
                "revision=revision+1,updated_at=:at WHERE id=:id",
                data,
            )
            db.execute("INSERT OR REPLACE INTO member_work VALUES (?,?)", (key, encode(settings)))
            # Model defaults apply to future sends; queued messages already have a route.
            if changes - {*profiles.IDENTITY, "runtime", "model"}:
                reason = "成员设置已更改"
                if "disabled" in changes:
                    reason = "成员已停用" if form.disabled else "成员已恢复"
                from .rooms import member_changed

                # A larger personal catalog cannot widen a room's fixed subset.
                # Replacing a version or withdrawing a skill still invalidates
                # those grants. Direct chats inherit the entire new catalog.
                only_added_skills = changes <= {"skills", "color"} and set(previous["skills"]) < set(
                    form.skills
                )
                if not only_added_skills:
                    member_changed(db, key, reason)
                for item in rows(
                    db,
                    "SELECT * FROM chats WHERE member_id=? AND NOT EXISTS "
                    "(SELECT 1 FROM room_channels WHERE chat_id=chats.id)",
                    (key,),
                ):
                    db.execute("DELETE FROM grants WHERE chat_id=?", (item["id"],))
                    advance(db, item, reason, isolate=True)
            else:
                from . import rooms

                reason = (
                    "已调整成员资料" if changes.intersection(profiles.IDENTITY) else "已调整默认模型"
                )
                # Invalidate stale recipients without revoking grants or interrupting work.
                for item in rows(
                    db,
                    """SELECT * FROM chats WHERE member_id=? AND NOT EXISTS
                       (SELECT 1 FROM room_channels WHERE chat_id=chats.id)""",
                    (key,),
                ):
                    advance(db, item, reason, isolate=False)
                for group in rows(db, """SELECT room_id FROM room_members WHERE member_id=?""", (key,)):
                    db.execute(
                        "UPDATE rooms SET revision=revision+1,updated_at=? WHERE id=?",
                        (now(), group["room_id"]),
                    )
                    rooms.snapshot(db, group["room_id"], reason)
        if not previous:
            db.execute("INSERT INTO member_work VALUES (?,?)", (data["id"], encode(settings)))
        result = member(db, data["id"])
        profiles.remember(db, result)
        return result


def start_channel(db, member_id, title, *, room=None, scope="", materials=(), topic_id=None):
    check_enabled(member(db, member_id))
    key, at = new_id(), now()
    db.execute(
        """INSERT INTO chats (id,member_id,title,revision,session_id,created_at,updated_at)
        VALUES (?,?,?,1,?,?,?)""",
        (key, member_id, title, new_id(), at, at),
    )
    reason = "新建单聊"
    if room:
        reason = "独立委托" if scope else "任务讨论" if topic_id else "群聊"
        if (
            scope
            and db.execute("SELECT 1 FROM room_posts WHERE id=? AND kind='message'", (scope,)).fetchone()
        ):
            reason = "独立评议"
        db.execute(
            "INSERT INTO room_channels VALUES (?,?,?,?,?,?)",
            (key, room["id"], room["epoch"], scope, member_id, topic_id),
        )
        db.executemany("INSERT INTO grants VALUES (?,?)", [(key, m) for m in materials])
    item = one(db, "SELECT * FROM chats WHERE id=?", (key,))
    new_session(db, item, reason)
    log_access(db, item, reason)
    return item


def create_chat(path: Path, form: Chat):
    with transaction(path) as db:
        return start_channel(db, form.member_id, form.title)


def rename_chat(path: Path, key: str, title: str):
    with transaction(path) as db:
        db.execute("UPDATE chats SET title=? WHERE id=?", (title, key))
        return chat(db, key)


def set_access(path: Path, key: str, form: Access):
    with transaction(path) as db:
        item = chat(db, key)
        check_revision(item, form.revision)
        check_enabled(member(db, item["member_id"]))
        before, after = set(grants(db, key)), set(form.materials)
        if len(after) != len(form.materials):
            raise Problem("同一份材料只能选择一次。", 422)
        if before == after:
            return item
        for value in after - before:
            one(db, "SELECT id FROM materials WHERE id=?", (value,))
            db.execute("INSERT INTO grants VALUES (?,?)", (key, value))
        for value in before - after:
            db.execute("DELETE FROM grants WHERE chat_id=? AND material_id=?", (key, value))
        revoked = bool(before - after)
        advance(db, item, "已收回材料授权" if revoked else "已增加材料授权", isolate=revoked)
        return item


def reset_session(path: Path, key: str, revision: int):
    with transaction(path) as db:
        item = chat(db, key)
        check_revision(item, revision)
        check_enabled(member(db, item["member_id"]))
        advance(db, item, "研究者重新开始会话", isolate=True)
        return item


def send(path: Path, key: str, form: Message):
    with transaction(path) as db:
        item = chat(db, key)
        known = db.execute("SELECT * FROM turns WHERE id=?", (form.id,)).fetchone()
        if known:
            if (
                key != known["chat_id"]
                or any(
                    known[k] != v for k, v in form.model_dump(exclude={"engine", "native_tools"}).items()
                )
                or not engines.matches(
                    db, form.id, form.engine, "engine" in form.model_fields_set, form.native_tools
                )
            ):
                raise Problem("这条消息的操作编号已用于其他内容，请核对原消息。")
            return {"id": form.id, "status": known["status"]}
        check_revision(item, form.revision)
        recipient = member(db, item["member_id"])
        check_enabled(recipient)
        if form.quote_id:
            one(
                db,
                "SELECT id FROM turns WHERE id=? AND session_id=? AND status='done' AND answer<>''",
                (form.quote_id, item["session_id"]),
            )
        at = now()
        db.execute(
            "INSERT INTO turns(id,chat_id,session_id,revision,body,quote_id,status,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,'queued',?,?)",
            (form.id, key, item["session_id"], form.revision, form.body, form.quote_id, at, at),
        )
        profiles.freeze(db, form.id, item, recipient, direct=True)
        engines.freeze(
            db,
            form.id,
            item["session_id"],
            form.engine,
            "engine" in form.model_fields_set,
            form.native_tools is not False,
        )
        title = item["title"] or " ".join(form.body.split())[:42]
        db.execute("UPDATE chats SET updated_at=?,title=? WHERE id=?", (at, title, key))
        return {"id": form.id, "status": "queued"}


def action(path: Path, key: str, verb: str):
    from . import rooms

    with transaction(path) as db:
        turn = one(db, "SELECT * FROM turns WHERE id=?", (key,))
        item = one(db, "SELECT * FROM chats WHERE id=?", (turn["chat_id"],))
        if verb == "retry":
            rooms.check_delivery(db, key)
        state = turn["status"]
        if verb == "stop" and state in ACTIVE:
            request_stop(db, turn, "研究者要求停止")
            if state == "queued":
                rooms.delivery_ended(db, key)
        elif verb == "retry" and state == "blocked" and turn["session_id"] == item["session_id"]:
            check_enabled(member(db, item["member_id"]))
            db.execute("UPDATE turns SET status='queued',error='',updated_at=? WHERE id=?", (now(), key))
            event(db, key, "queue", "已重新排队", "上次未能将消息发给模型。")
        elif verb == "close" and state in UNRESOLVED:
            db.execute("UPDATE turns SET status='closed',updated_at=? WHERE id=?", (now(), key))
            event(db, key, "stop", "已结束跟进", "不会自动重发。")
            if state == "unknown" and turn["session_id"] == item["session_id"]:
                advance(db, item, "上轮执行结果未确认，已隔离旧会话", isolate=True)
                for cancelled in rows(
                    db,
                    "SELECT id FROM turns WHERE session_id=? AND status='cancelled'",
                    (turn["session_id"],),
                ):
                    rooms.delivery_ended(db, cancelled["id"])
            rooms.delivery_ended(db, key)
        else:
            raise Problem("这轮工作的状态已变化，请刷新后查看。")
        return dict(db.execute("SELECT id,status FROM turns WHERE id=?", (key,)).fetchone())


def overview(path: Path):
    with transaction(path, write=False) as db:
        members = [
            resources.with_work(m)
            for m in rows(
                db,
                f"SELECT {PUBLIC_MEMBER},settings_json FROM members LEFT JOIN member_work ON id=member_id ORDER BY disabled,created_at",
            )
        ]
        chats = rows(
            db,
            """
            SELECT c.*, (SELECT count(*) FROM grants WHERE chat_id=c.id) AS material_count,
                (SELECT status FROM turns WHERE chat_id=c.id AND (session_id=c.session_id OR status='stopping')
                    ORDER BY CASE WHEN status IN ('preparing','running','stopping','sending','blocked','unknown')
                    THEN 0 WHEN status='queued' THEN 1 ELSE 2 END,seq DESC LIMIT 1) AS status,
                (SELECT count(*) FROM turns WHERE chat_id=c.id AND status='queued') AS queued,
                (SELECT substr(CASE WHEN status='done' AND answer<>'' THEN answer ELSE body END,1,160)
                 FROM turns WHERE chat_id=c.id AND session_id=c.session_id ORDER BY seq DESC LIMIT 1) AS preview
            FROM chats c WHERE NOT EXISTS (SELECT 1 FROM room_channels WHERE chat_id=c.id)
            ORDER BY updated_at DESC,c.rowid DESC""",
        )
        materials = rows(db, "SELECT id,name,size,sha256,created_at FROM materials ORDER BY rowid DESC")
        from .rooms import summaries

        return {
            "members": members,
            "chats": chats,
            "materials": materials,
            "rooms": summaries(db),
            **resources.catalog(db),
        }


def conversation(path: Path, key: str):
    with transaction(path, write=False) as db:
        result = chat(db, key)
        # Editing needs the full profile. The current session has narrower tool
        # grants, and the separately polled directory may be an older revision.
        result["member"] = member(db, result["member_id"])
        result["engine"] = engines.selected(db, result["session_id"])
        result["materials"] = grants(db, key)
        result["sessions"] = rows(
            db,
            """
            SELECT id,member_json,reason,actual_model,created_at,native_id IS NOT NULL AS connected
            FROM sessions WHERE chat_id=? ORDER BY rowid""",
            (key,),
        )
        for s in result["sessions"]:
            s["member"] = resources.with_work(json.loads(s.pop("member_json")))
        result["access"] = rows(
            db,
            """
            SELECT revision,session_id,materials_json,reason,created_at FROM access_log
            WHERE chat_id=? ORDER BY revision""",
            (key,),
        )
        for a in result["access"]:
            a["materials"] = json.loads(a.pop("materials_json"))
        turns = rows(
            db,
            """
            SELECT t.id,t.seq,t.session_id,t.revision,t.body,t.quote_id,t.status,t.sent_at,t.answer,
                   t.error,t.created_at,t.updated_at,json_extract(s.member_json,'$.name') AS name,
                   json_extract(s.member_json,'$.color') AS color
            FROM turns t JOIN turn_sessions s ON s.turn_id=t.id WHERE t.chat_id=? ORDER BY t.seq""",
            (key,),
        )
        by_id = {t["id"]: t for t in turns}
        for turn in turns:
            turn["author"] = {"name": turn.pop("name"), "color": turn.pop("color")}
            turn.update(events=[], artifacts=[], experiments=[])
        for entry in rows(
            db,
            """
            SELECT e.* FROM events e JOIN turns t ON t.id=e.turn_id WHERE chat_id=? ORDER BY e.id""",
            (key,),
        ):
            by_id[entry["turn_id"]]["events"].append(entry)
        for artifact in rows(
            db,
            """
            SELECT a.id,turn_id,name,size,sha256 FROM artifacts a JOIN turns t ON t.id=a.turn_id
            WHERE chat_id=? ORDER BY a.rowid""",
            (key,),
        ):
            by_id[artifact["turn_id"]]["artifacts"].append(artifact)
        attach_runs(db, by_id)
        result.pop("native_tools")
        return {**result, "turns": turns}


def attach_runs(db, turns):
    if not turns:
        return
    for record in db.execute(
        "SELECT turn_id,engine_json,native_tools FROM turn_engines WHERE turn_id IN (SELECT value FROM json_each(?))",
        (encode(list(turns)),),
    ):
        turns[record["turn_id"]]["engine"] = json.loads(record["engine_json"])
        turns[record["turn_id"]]["native_tools"] = bool(record["native_tools"])
    # Pass the turn IDs as one parameter even in a long-running project.
    keys = encode(list(turns))
    runtime_receipts.attach(db, turns, keys)
    for row in db.execute(
        f"""SELECT {notebook.INFO} FROM findings
        WHERE turn_id IN (SELECT value FROM json_each(?)) ORDER BY rowid""",
        (keys,),
    ):
        turns[row["turn_id"]].setdefault("findings", []).append(notebook.unpack(row))
    for row in db.execute(
        """SELECT id,turn_id,tool,summary,sha256,created_at FROM research_runs
        WHERE turn_id IN (SELECT value FROM json_each(?)) ORDER BY rowid""",
        (keys,),
    ):
        turns[row["turn_id"]].setdefault("research", []).append(dict(row))
    for row in db.execute(
        """SELECT x.id,x.turn_id,x.script,x.sha256,x.created_at,x.result_json,r.task_id,r.artifact_id
        FROM experiments x LEFT JOIN experiment_replays r ON r.experiment_id=x.id
        WHERE x.turn_id IN (SELECT value FROM json_each(?)) ORDER BY x.rowid""",
        (keys,),
    ):
        entry = dict(row)
        result = json.loads(entry.pop("result_json") or "{}")
        entry.update(
            exit_code=result.get("exit_code"),
            duration_ms=result.get("duration_ms"),
            finished_at=result.get("finished_at"),
            outputs=result.get("outputs", []),
            comparisons=result.get("comparisons", []),
            skipped=result.get("skipped", False),
        )
        turns[entry["turn_id"]]["experiments"].append(entry)
