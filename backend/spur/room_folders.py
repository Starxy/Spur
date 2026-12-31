"""One local working directory per project or group. Only native picks bind existing data."""

import logging
import re
from pathlib import Path

from . import desktop_folders, rooms, service
from .db import Problem, new_id, now, one, rows, transaction
from .models import Room
from .workspace import directory


def picked(paths, folder):
    if folder.parent == paths.skills.parent / "projects":
        stamp = desktop_folders.identity(folder)
        with transaction(paths.database, write=False) as db:
            if not db.execute(
                "SELECT 1 FROM room_folders WHERE managed=1 AND path=? AND identity=?",
                (str(folder), stamp),
            ).fetchone():
                raise Problem("请选择以前由 Spur 创建的工作目录，或其他本机研究目录。")
    else:
        stamp = desktop_folders.permitted(folder, paths)
    if any(p.is_relative_to(folder) for p in (paths.root, paths.codex, paths.skills, Path.home())):
        raise Problem("请选择具体的研究目录，不能包含工作台、个人配置或登录目录。")
    return {"directory": str(folder), "identity": stamp}


def managed(paths, group):
    base = paths.skills.parent
    parent = directory(base, "projects")
    title = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]', "-", group["title"])
    # Never adopt an existing directory just because its name looks familiar.
    folder = parent / (new_id()[:8] + "-" + (title[:42].strip(" .") or "Spur"))
    folder.mkdir(mode=0o700)
    return {"directory": str(folder), "identity": desktop_folders.identity(folder)}


def binding(db, key):
    row = db.execute(
        "SELECT * FROM room_folders WHERE room_id=? AND retired_at IS NULL", (key,)
    ).fetchone()
    return dict(row) if row else None


def summary(db, key):
    item = binding(db, key)
    if not item:
        return None
    return {
        "id": item["id"],
        "path": item["path"],
        "access": item["access"],
        "managed": bool(item["managed"]),
    }


def attach(db, group, draft, access, *, automatic):
    if access not in ("read", "write"):
        raise Problem("请选择只读或允许修改。")
    key = group["id"]
    db.execute(
        "UPDATE room_folders SET retired_at=? WHERE room_id=? AND retired_at IS NULL", (now(), key)
    )
    db.execute(
        "INSERT INTO room_folders VALUES (?,?,?,?,?,?,?,NULL)",
        (new_id(), key, draft["directory"], draft["identity"], automatic, access, now()),
    )
    return summary(db, key)


def provision(paths):
    """Provision managed directories for unbound rooms."""
    with transaction(paths.database) as db:
        for group in rows(
            db,
            """SELECT id,title FROM rooms r WHERE NOT EXISTS (
               SELECT 1 FROM room_folders f WHERE f.room_id=r.id AND f.retired_at IS NULL)""",
        ):
            try:
                draft = managed(paths, group)
            except (Problem, OSError):
                logging.getLogger(__name__).warning(
                    "Could not create room directory for %s", group["id"]
                )
                continue
            attach(db, group, draft, "write", automatic=True)


def verify(paths, draft):
    if picked(paths, Path(draft["directory"])) != draft:
        raise Problem("目录已更换，请重新选择。")
    return draft


def create(paths, form, draft=None, access="write"):
    with transaction(paths.database) as db:
        group = rooms.save(db, form)
        try:
            choice = verify(paths, draft) if draft else managed(paths, group)
            group["directory"] = attach(db, group, choice, access, automatic=not draft)
        except OSError:
            raise Problem("无法使用工作目录，请核对文件夹位置和写入权限。") from None
        return group


def change(paths, msg):
    with transaction(paths.database) as db:
        key, access = msg["key"], msg["access"]
        group = rooms.room(db, key)
        service.check_revision(group, msg["revision"])
        if group["stage"] == "archived":
            raise Problem("请先恢复已归档的记录。")
        old = binding(db, key)
        if msg.get("draft"):
            draft, automatic = verify(paths, msg["draft"]), False
        elif msg.get("empty") is True:
            draft, automatic = managed(paths, group), True
        elif old:
            folder = desktop_folders.current(old)
            draft = {"directory": str(folder), "identity": old["identity"]}
            automatic = old["managed"]
        else:
            raise Problem("请先选择工作目录。")
        same = old and (old["path"], old["identity"]) == (draft["directory"], draft["identity"])
        if same:
            automatic = old["managed"]
        if same and access == old["access"]:
            return summary(db, key)
        reason = "已更改目录读写权限" if same else "已切换工作目录"
        rooms.stop_work(db, group, reason)
        result = attach(db, group, draft, access, automatic=automatic)
        db.execute(
            "UPDATE rooms SET revision=revision+1,epoch=epoch+1,updated_at=? WHERE id=?", (now(), key)
        )
        rooms.snapshot(db, key, reason)
        return result


def claim(db, turn_id, desktop):
    # An independent reviewer gets only the submitted versions. An existing
    # external directory is never exposed to a process started as a web server.
    row = db.execute(
        """SELECT f.id,f.access FROM turns t JOIN room_channels c ON c.chat_id=t.chat_id
        JOIN room_deliveries d ON d.turn_id=t.id JOIN room_posts p ON p.id=d.post_id
        JOIN room_folders f ON f.room_id=c.room_id AND f.retired_at IS NULL
        LEFT JOIN goal_commissions g ON g.root_id=p.root_id
        WHERE t.id=? AND (c.scope='' OR c.scope=p.root_id) AND (f.managed OR ?)
        AND json_extract(g.selection_json,'$.claim_review') IS NULL
        AND json_extract(p.context_json,'$.panel_lead') IS NULL""",
        (turn_id, desktop),
    ).fetchone()
    return dict(row) if row else None


def for_turn(db, turn_id):
    # Match both the live grant and the original attempt, even on reconnects.
    record = db.execute(
        """SELECT f.* FROM context_receipts r JOIN room_folders f
        ON f.id=json_extract(r.scope_json,'$.directory.id')
        JOIN room_posts p ON p.room_id=f.room_id JOIN room_deliveries d ON d.post_id=p.id
        WHERE d.turn_id=r.turn_id AND r.turn_id=? AND r.ended_at IS NULL AND f.retired_at IS NULL""",
        (turn_id,),
    ).fetchone()
    return dict(record) if record else None


def command(paths, msg):
    action = msg.get("action")
    if action == "inspect":
        return picked(paths, Path(msg["directory"]))
    if action == "create":
        return create(paths, Room.model_validate(msg["form"]), msg["draft"], msg["access"])
    if action == "change":
        return change(paths, msg)
    if action == "open":
        with transaction(paths.database, write=False) as db:
            record = one(
                db, "SELECT * FROM room_folders WHERE room_id=? AND retired_at IS NULL", (msg["key"],)
            )
            return {"directory": str(desktop_folders.current(record))}
    raise Problem("未识别的工作目录操作。")
