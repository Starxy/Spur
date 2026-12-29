"""Native directory grants. The model never chooses an absolute path."""

import os
import sqlite3
from pathlib import Path

from . import materials
from .db import Problem, new_id, now, one, rows, transaction
from .skill_packages import check_directory, read_bytes

SOURCE = "source"
DELIVERY = "delivery"
PREFIX = "export_"
MAX_IMPORT = 12
MAX_BATCH = 32 * 1024 * 1024
MAX_SCAN = 128


def identity(folder):
    check_directory(folder)
    info = folder.stat()
    return f"{info.st_dev:x}-{info.st_ino:x}"


def permitted(folder, paths):
    if folder.drive.startswith("\\\\") or not folder.is_absolute() or folder.parent == folder:
        raise Problem("请选择本机的具体研究目录。")
    if os.name == "nt":
        from ctypes import windll

        if windll.kernel32.GetDriveTypeW(folder.anchor) not in (2, 3, 6):
            raise Problem("请选择本机磁盘上的研究目录。")
    private = [paths.root, paths.codex, paths.skills.parent]
    private.extend(
        Path(os.environ[k])
        for k in ("LOCALAPPDATA", "APPDATA", "SYSTEMROOT", "PROGRAMFILES")
        if os.environ.get(k)
    )
    if folder == Path.home() or any(folder.is_relative_to(p) for p in private):
        raise Problem("请选择独立的研究目录，不能使用应用配置、登录目录或用户主目录。")
    return identity(folder)


def registered(db, key, mode=None):
    item = one(db, "SELECT * FROM desktop_folders WHERE id=?", (key,))
    if item["revoked_at"] or (mode and item["mode"] != mode):
        raise Problem("此目录授权已撤回或用途不符。")
    return item


def current(item):
    folder = Path(item["path"])
    if identity(folder) != item["identity"]:
        raise Problem("目录已被替换，请撤回旧授权后重新选择。")
    return folder


def allowed(name):
    return materials.safe_name(name) and Path(name).suffix.lower() in (materials.TEXT_FORMATS | {".pdf"})


def source_file(folder, name):
    if not isinstance(name, str) or not allowed(name):
        raise Problem("请选择目录中列出的支持文件。")
    file = folder / name
    if getattr(file.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x406:
        raise Problem("不能读取隐藏、系统文件或重解析点。")
    return read_bytes(file, limit=materials.MAX_BYTES)


def inventory(folder, previous):
    files, skipped, budget = [], 0, 64 * 1024 * 1024
    with os.scandir(folder) as entries:
        for i, item in enumerate(entries):
            if i >= 2048:
                raise Problem("此目录条目过多，请选择包含所需资料的较小文件夹。")
            if len(files) >= MAX_SCAN or not allowed(item.name):
                skipped += 1
                continue
            try:
                if not item.is_file(follow_symlinks=False) or item.stat().st_size > budget:
                    skipped += 1
                    continue
                data = source_file(folder, item.name)
            except (Problem, OSError):
                skipped += 1
                continue
            budget -= len(data)
            digest = materials.digest(data)
            old = previous.get(item.name)
            files.append(
                {
                    "name": item.name,
                    "size": len(data),
                    "sha256": digest,
                    "state": "new" if not old else "same" if old == digest else "changed",
                }
            )
    return {"files": sorted(files, key=lambda x: x["name"].casefold()), "skipped": skipped}


def inspect(paths, folder=None, mode=None, key=None):
    previous = {}
    if key is not None:
        with transaction(paths.database, write=False) as db:
            old = registered(db, key)
            previous = dict(
                db.execute(
                    """SELECT s.name,m.sha256 FROM desktop_sources s JOIN materials m ON m.id=s.material_id
                WHERE s.folder_id=?""",
                    (key,),
                )
            )
        folder = current(old)
        mode, label = old["mode"], old["label"]
    elif mode in (SOURCE, DELIVERY) and isinstance(folder, Path):
        label = folder.name[:40]
    else:
        raise Problem("请选择目录及用途。")
    stamp = permitted(folder, paths)
    details = inventory(folder, previous) if mode == SOURCE else {"files": [], "skipped": 0}
    return {
        "key": key,
        "label": label,
        "mode": mode,
        "directory": str(folder),
        "identity": stamp,
        **details,
    }


def confirm(paths, draft, label, chosen):
    if not isinstance(label, str) or len(label) > 40 or not materials.safe_name(label):
        raise Problem("请填写 1 至 40 字的目录用途名称。")
    folder = Path(draft["directory"])
    if permitted(folder, paths) != draft["identity"]:
        raise Problem("目录发生变化，请重新预览。")
    mode, key = draft["mode"], draft["key"]
    if mode not in (SOURCE, DELIVERY) or not isinstance(chosen, list):
        raise Problem("请核对目录用途。")
    if mode == SOURCE and not 1 <= len(chosen) <= MAX_IMPORT:
        raise Problem("一次请选择 1 至 12 份材料。")
    if mode == DELIVERY and (chosen or key):
        raise Problem("交付目录不接受材料读取请求。")
    reviewed = {f["name"]: f["sha256"] for f in draft["files"]}
    data, size = {}, 0
    for name in chosen:
        if not isinstance(name, str) or name not in reviewed or name in data:
            raise Problem("请选择已经预览的文件。")
        raw = source_file(folder, name)
        size += len(raw)
        if size > MAX_BATCH:
            raise Problem("一次导入最多 32 MiB，请分批选择。")
        if materials.digest(raw) != reviewed[name]:
            raise Problem("预览后原件有变化，请重新检查目录。")
        data[name] = raw
    with transaction(paths.database) as db:
        if key:
            saved = registered(db, key, SOURCE)
            if current(saved) != folder or saved["label"] != label:
                raise Problem("材料目录已变化，请重新选择。")
        else:
            key = (PREFIX if mode == DELIVERY else "source_") + new_id()[:16]
            try:
                db.execute(
                    "INSERT INTO desktop_folders VALUES (?,?,?,?,?,?,NULL)",
                    (key, mode, label, str(folder), draft["identity"], now()),
                )
            except sqlite3.IntegrityError:
                raise Problem("此目录名称已在使用，请换一个名称。") from None
        added = []
        for name, raw in data.items():
            material = materials.upload(db, name, raw)
            db.execute(
                """INSERT INTO desktop_sources VALUES (?,?,?,?)
                   ON CONFLICT(folder_id,name) DO UPDATE SET material_id=excluded.material_id,
                   imported_at=excluded.imported_at""",
                (key, name, material["id"], now()),
            )
            added.append(material["id"])
        return {"id": key, "materials": added}


def command(paths, msg):
    action, key = msg.get("action"), msg.get("key")
    if action == "list":
        with transaction(paths.database, write=False) as db:
            return rows(
                db,
                """SELECT id,mode,label,path,created_at,
                (SELECT count(*) FROM desktop_sources WHERE folder_id=d.id) AS inputs,
                (SELECT count(*) FROM desktop_exports WHERE folder_id=d.id) AS exports
                FROM desktop_folders d WHERE revoked_at IS NULL ORDER BY d.rowid DESC""",
            )
    if action == "inspect":
        return inspect(paths, Path(msg["directory"]) if not key else None, msg.get("mode"), key)
    if action == "confirm":
        return confirm(paths, msg["draft"], msg["label"], msg["chosen"])
    if action == "open":
        with transaction(paths.database, write=False) as db:
            return {"directory": str(current(registered(db, key)))}
    if action == "revoke":
        with transaction(paths.database) as db:
            registered(db, key)
            db.execute("UPDATE desktop_folders SET revoked_at=? WHERE id=?", (now(), key))
        return {"id": key}
    raise Problem("未识别的本机目录操作。")
