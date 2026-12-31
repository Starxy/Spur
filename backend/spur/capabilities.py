"""Read-only projections for a new message, a commission or a scoped follow-up."""

import json
from typing import Literal

from pydantic import Field

from . import (
    collaboration,
    deliverables,
    desktop_folders,
    engines,
    mcp_servers,
    resources,
    room_folders,
    rooms,
    service,
)
from .config import Paths
from .db import Problem, one, transaction
from .models import Id, Input, Positive, TurnEngine, Work


class Request(Input):
    mode: Literal["chat", "message", "brief", "assign_task", "review"] = "chat"
    chat_id: Id | None = None
    room_id: Id | None = None
    revision: Positive | None = None
    prior_turn: Id | None = None
    engine: TurnEngine | None = None
    requested_skills: list[Id] = Field(default_factory=list, max_length=24)
    autonomous: bool = False
    supervise: bool = False


def policy(member):
    return {
        "runtime": member["runtime"],
        "model": member["model"],
        **resources.policy(member),
        "materials": member.get("materials", []),
        "library": member.get("library", []),
        "can_ask": bool(member.get("can_ask")),
    }


def direct(db, member, form):
    allowed = policy(member)
    allowed["tools"] = resources.personal_tools(allowed["tools"])
    active = {**allowed, "native_tools": True}
    if form.chat_id:
        chat = service.chat(db, form.chat_id)
        if chat["member_id"] != member["id"]:
            raise Problem("这段单聊不属于所选成员。")
        if form.revision:
            service.check_revision(chat, form.revision)
        active["materials"] = allowed["materials"] = service.grants(db, form.chat_id)
        if "engine" not in form.model_fields_set:
            active.update(engines.selected(db, chat["session_id"]) or {})
    return allowed, active, None, None, {}


def follow_up(db, paths, key, form):
    actor = collaboration.actor(db, form.prior_turn)
    if (
        not actor
        or actor.member_id != key
        or actor.group["id"] != form.room_id
        or actor.root["kind"] not in ("brief", "assign_task")
    ):
        raise Problem("请从成员的原委托检查后续权限。")
    previous = one(
        db,
        """SELECT s.member_json,s.id,t.chat_id,e.native_tools
           FROM turns t JOIN turn_sessions s ON s.turn_id=t.id
           JOIN turn_engines e ON e.turn_id=t.id JOIN chats c ON c.id=t.chat_id
           WHERE t.id=? AND t.session_id=c.session_id""",
        (form.prior_turn,),
    )
    settings = resources.with_work(json.loads(previous["member_json"]))
    active = {**policy(settings), "native_tools": bool(previous["native_tools"])}
    if "engine" not in form.model_fields_set:
        active.update(engines.selected(db, previous["id"]) or {})
    active["materials"] = [
        mid for mid in service.grants(db, previous["chat_id"]) if mid not in active["library"]
    ]
    directory = room_folders.claim(db, form.prior_turn, paths.desktop)
    return active, {"tools": actor.tools}, directory, actor


def project(db, paths, key, form):
    group = rooms.room(db, form.room_id)
    if form.revision:
        service.check_revision(group, form.revision)
    people = {p["member_id"]: p for p in rooms.roster(db, group["id"]) if not p["disabled"]}
    if key not in people:
        raise Problem("这位成员不在当前课题或群聊中。")
    if group["kind"] != "project" and form.mode != "message":
        raise Problem("群聊不能发起课题委托。")
    lead = group["lead_id"]
    isolated = form.mode == "review"
    if (
        not form.prior_turn
        and form.mode in ("brief", "review")
        and (not lead or (isolated and key == lead))
    ):
        raise Problem("团队委托需要负责人，独立文件复核需要另一位成员。")
    allowed = policy(people[key])
    folder = room_folders.summary(db, group["id"])
    external = bool(folder and not folder["managed"] and not paths.desktop)
    if form.prior_turn:
        active, team, directory, actor = follow_up(db, paths, key, form)
        people = actor.people
        isolated = actor.isolated or actor.claim_review
    else:
        directory = None
        if folder and not isolated and not external:
            directory = {"id": folder["id"], "access": folder["access"]}
        # A fresh review uses the restricted channel even when the lead has
        # native tools. Public discussions keep their own model selection.
        active = {**allowed, "native_tools": not isolated}
        if form.mode == "message":
            active.update(Work().model_dump(), library=[])
            discussion = db.execute(
                """SELECT c.session_id FROM room_channels x JOIN chats c ON c.id=x.chat_id
                   WHERE x.room_id=? AND x.epoch=? AND x.member_id=? AND x.scope=''
                     AND x.topic_id IS NULL""",
                (group["id"], group["epoch"], key),
            ).fetchone()
            if discussion and "engine" not in form.model_fields_set:
                active.update(engines.selected(db, discussion["session_id"]) or {})
        consult = allowed["can_ask"] and not isolated
        active["tools"] = resources.session_tools(
            active,
            "brief" if isolated else form.mode,
            consult=consult,
            material_count=len(active["materials"]) + len(active["library"]),
        )
        team = {
            "tools": collaboration.cooperation_tools(
                "brief" if isolated else form.mode,
                lead=key == lead,
                consult=consult,
                isolated=isolated,
                supervised=form.supervise or form.autonomous,
                autonomous=form.autonomous,
            )
        }
    extra = {
        "kind": group["kind"],
        "stage": group["stage"],
        "lead": lead == key,
        "peers": len(people) - 1,
        "isolated": isolated,
        "desktop_only": external,
        "directory_grant": folder["access"] if folder and not external else None,
        "review_issue": deliverables.review_issue(
            list(people.values()), lead, native=active["native_tools"] or form.mode == "review"
        ),
    }
    return allowed, active, team, directory, extra


def runtime(person, tools, checks):
    mode, python = engines.requirements(person, tools)
    check = checks.get(person["runtime"], {})
    sandbox = checks.get("codex", {})
    effort = None
    issues = {}
    if not check or check.get("checking"):
        issues["model"] = "正在检查模型连接"
    else:
        try:
            effort = engines.checked_effort(person, check)
        except Problem as error:
            issues["model"] = str(error)
    if mode != "off" and mode not in check.get("terminal", []):
        issues["terminal"] = check.get("terminal_error") or "复核终端尚未通过自检"
    if python and not sandbox.get("python"):
        issues["python"] = sandbox.get("python_error") or "实验需要已通过自检的 Spur 专用 Codex 沙箱。"
    return {
        "effort": effort or person.get("effort"),
        "python": python,
        "terminal": mode,
        "issues": issues,
        "checking": bool(
            not check
            or check.get("checking")
            or (mode != "off" and check.get("checking_tools"))
            or (python and (sandbox.get("checking") or sandbox.get("checking_tools")))
        ),
    }


def last_sent(db, key, form):
    # No draft, tool payload, folder path, credentials or instructions leave the
    # original thread here. An attempted but unsent retry is not evidence of use.
    row = db.execute(
        """SELECT t.id,t.status,t.chat_id,t.body,p.room_id,p.root_id,rc.sent_at,rc.scope_json,rc.actual_model,rc.effort
           FROM context_receipts rc JOIN turns t ON t.id=rc.turn_id
           JOIN chats c ON c.id=t.chat_id LEFT JOIN room_channels x ON x.chat_id=c.id
           LEFT JOIN room_deliveries d ON d.turn_id=t.id LEFT JOIN room_posts p ON p.id=d.post_id
           LEFT JOIN room_posts root ON root.id=p.root_id
           WHERE c.member_id=:member AND rc.sent_at IS NOT NULL AND p.room_id IS :room
             AND (:chat IS NULL OR t.chat_id=:chat) AND (
               (:mode='chat' AND x.chat_id IS NULL) OR
               (:mode='message' AND root.kind='message' AND x.scope='') OR
               (:mode='review' AND root.kind='brief' AND x.scope<>p.root_id) OR
               (:mode IN ('brief','assign_task') AND root.kind=:mode AND x.scope=p.root_id))
           ORDER BY rc.id DESC LIMIT 1""",
        {"member": key, "room": form.room_id, "chat": form.chat_id, "mode": form.mode},
    ).fetchone()
    if not row:
        return None
    receipt = dict(row)
    scope = json.loads(receipt.pop("scope_json"))
    # Receipts record the grant, including methods requiring a per-message opt-in.
    body = receipt.pop("body")
    granted = [s["id"] for s in scope["skills"]]
    manual = resources.manual_skills(db, granted)
    return {
        **receipt,
        "runtime": scope["runtime"],
        "model": scope["requested_model"],
        "native_tools": bool(scope.get("native_tools")),
        "tools": scope["tools"],
        "skills": [k for k in granted if k not in manual or resources.mentioned(body, manual[k])],
        "servers": [s["id"] for s in scope.get("servers", [])],
        "materials": len(scope["materials"]),
        "library": len(scope.get("library", [])),
        "directory": scope.get("directory", {}).get("access"),
        "terminal": scope["terminal"],
    }


def inspect(paths: Paths, key, form: Request, checks):
    if (
        bool(form.room_id) != (form.mode != "chat")
        or (form.chat_id and form.room_id)
        or (form.prior_turn and form.mode not in ("brief", "assign_task"))
    ):
        raise Problem("请核对单聊或课题范围。", 422)
    with transaction(paths.database, write=False) as db:
        member = service.member(db, key)
        if form.room_id:
            allowed, active, team, directory, extra = project(db, paths, key, form)
        else:
            allowed, active, team, directory, extra = direct(db, member, form)
        if form.engine:
            active.pop("effort", None)
            active.update(form.engine.model_dump(exclude_none=True))
        if active["runtime"] == "agy":
            active["terminal"] = "off"
        active["tools"] = desktop_folders.available(db, active["tools"])
        servers = mcp_servers.assigned(db, paths, active)
        manual = resources.manual_skills(db, active["skills"])
        selected = manual.keys() & set(form.requested_skills)
        if selected and active["native_tools"]:
            active["manual_skill"] = True
        tools = resources.turn_tools(active, team, directory, bool(active["materials"]))
        active.pop("manual_skill", None)
        active["manual"] = list(manual)
        active["skills"] = [k for k in active["skills"] if k not in manual or k in selected]
        state = runtime(active, tools, checks)
        if member["disabled"]:
            state["issues"]["member"] = "成员已停用，请先恢复成员。"
        if extra.get("stage", "active") != "active":
            state["issues"]["room"] = "已暂停或归档，请先恢复工作。"
        if not paths.desktop and any(t.startswith(desktop_folders.PREFIX) for t in tools):
            state["issues"]["export"] = "导出到本机目录需要使用桌面版。"
        return {
            "revision": member["revision"],
            "grant": allowed,
            **extra,
            "effective": {
                **active,
                **state,
                "tools": tools,
                "can_ask": "send_message" in tools,
                "servers": [s["id"] for s in servers],
                "directory": directory["access"] if directory else None,
            },
            "last": last_sent(db, key, form) if not form.prior_turn else None,
        }
