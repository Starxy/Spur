"""Conversation choices and immutable per-recipient routing for queued work."""

import json

from .db import Problem, encode, one


def requirements(person, tools):
    native = person.get("native_tools")
    mode = "off" if native else person["terminal"]
    python = (person.get("environment") == "python" and not native) or any(
        name in tools for name in ("replay_python", "run_python")
    )
    return mode, python


def checked_effort(person, check):
    if check.get("error"):
        raise Problem(check["error"])
    selected = next((m for m in check["models"] if m["id"] == person["model"]), None)
    if not selected:
        raise Problem("当前账号没有成员所选模型，请更换模型或重新检查连接。")
    effort = person.get("effort")
    if effort and effort not in selected.get("efforts", []):
        raise Problem("当前模型不支持所选推理强度，请重新选择。")
    return effort or selected.get("effort")


def selected(db, session):
    last = db.execute(
        """SELECT e.engine_json,e.pinned FROM turns t JOIN turn_engines e ON e.turn_id=t.id
        WHERE t.session_id=? ORDER BY t.seq DESC LIMIT 1""",
        (session,),
    ).fetchone()
    return json.loads(last["engine_json"]) if last and last["pinned"] else None


def plan(db, session, choice, explicit, native_tools):
    engine = choice.model_dump(exclude_none=True) if choice else None
    if not explicit:
        engine = selected(db, session)
    pinned = engine is not None
    if not pinned:
        person = one(
            db,
            """SELECT m.runtime,m.model,w.settings_json,x.scope,s.member_json
            FROM sessions s JOIN chats c ON c.id=s.chat_id JOIN members m ON m.id=c.member_id
            LEFT JOIN room_channels x ON x.chat_id=c.id
            LEFT JOIN room_work w ON w.room_id=x.room_id AND w.member_id=x.member_id
            WHERE s.id=?""",
            (session,),
        )
        if person["scope"]:
            # Existing assignments continue on their original service.
            person = json.loads(person["member_json"])
        elif person["settings_json"]:
            person.update(json.loads(person["settings_json"]).get("engine") or {})
        engine = {"runtime": person["runtime"], "model": person["model"]}
    return {"engine": engine, "native_tools": native_tools, "pinned": pinned, "explicit": explicit}


def record(db, turn, route):
    db.execute(
        "INSERT INTO turn_engines VALUES (?,?,?,?,?)",
        (turn, encode(route["engine"]), route["native_tools"], route["pinned"], route["explicit"]),
    )


def freeze(db, turn, session, choice, explicit, native_tools):
    record(db, turn, plan(db, session, choice, explicit, native_tools))


def matches(db, turn, choice, explicit, native_tools=None):
    row = one(db, "SELECT * FROM turn_engines WHERE turn_id=?", (turn,))
    row["engine"] = json.loads(row["engine_json"])
    return matches_plan(row, choice, explicit, native_tools)


def matches_plan(row, choice, explicit, native_tools):
    if native_tools is not None and bool(row["native_tools"]) != native_tools:
        return False
    if not explicit:
        return not row["explicit"]
    return bool(
        row["explicit"]
        and (row["engine"] if row["pinned"] else None)
        == (choice.model_dump(exclude_none=True) if choice else None)
    )


def resolve(db, row, person):
    route = one(db, "SELECT engine_json,native_tools FROM turn_engines WHERE turn_id=?", (row["id"],))
    engine = json.loads(route["engine_json"])
    last = db.execute(
        """SELECT e.engine_json,e.native_tools,s.member_json FROM turns t JOIN turn_engines e ON e.turn_id=t.id
        JOIN turn_sessions s ON s.turn_id=t.id
        WHERE t.session_id=? AND t.sent_at IS NOT NULL ORDER BY t.seq DESC LIMIT 1""",
        (row["session_id"],),
    ).fetchone()
    native_tools = bool(route["native_tools"])
    switched = last is not None and (
        json.loads(last["engine_json"])["runtime"] != engine["runtime"]
        or bool(last["native_tools"]) != native_tools
    )
    if last and engine["runtime"] == "agy":
        # ACP applies the agent role only at session creation. Keep already
        # queued turns on their original role, then hand off the conversation.
        previous = json.loads(last["member_json"])
        switched |= any(
            previous.get(k) != person.get(k) for k in ("name", "role", "instructions", "skills")
        )
    person.update(engine)
    if native_tools:
        person["native_tools"] = True
    if person["runtime"] == "agy" and person["terminal"] in ("read", "write"):
        # A scoped Codex terminal grant is not permission for an unsandboxed ACP shell.
        person["terminal"] = "off"
    return engine.get("effort"), switched


def handoff(db, session):
    # Only final exchanges in this member's still-authorized session. No events,
    # failed requests, tool output, hidden reasoning, or turns from earlier grants.
    data = []
    for row in db.execute(
        """SELECT body,answer FROM turns WHERE session_id=? AND status='done'
           AND sent_at IS NOT NULL AND answer<>'' ORDER BY seq DESC LIMIT 6""",
        (session,),
    ):
        data.append(
            {k: v if len(v) <= 1800 else v[:900] + "…（节选）" + v[-900:] for k, v in dict(row).items()}
        )
    return data[::-1]
