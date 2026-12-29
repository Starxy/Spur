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
    home = Path.home()
    private = [paths.root, paths.codex, paths.skills.parent]
    private.extend(home / key for key in (".codex", ".gemini", ".ssh", ".aws", ".gnupg", ".kube"))
    private.extend(
        Path(os.environ[k])
        for k in (
            "LOCALAPPDATA",
            "APPDATA",
            "SYSTEMROOT",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
            "CODEX_HOME",
        )
        if os.environ.get(k)
    )
    if folder == home or any(folder.is_relative_to(p) for p in private):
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


# A model sees only a purpose label and an opaque, per-destination tool name.
# In particular, no tool accepts a host path, a target file name or a command.
EXPORT_TYPES = {
    ".txt",
    ".md",
    ".csv",
    ".tsv",
    ".json",
    ".jsonl",
    ".tex",
    ".bib",
    ".ris",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".pdf",
}


def tools(db):
    return [
        {
            "id": row["id"],
            "label": "写出至 " + row["label"],
            "description": "可把本人 outputs 中的结果保存到此目录。不能读取目录或覆盖原文件。",
            "destination": row["label"],
            "revoked": bool(row["revoked_at"]),
        }
        for row in db.execute(
            "SELECT id,label,revoked_at FROM desktop_folders WHERE mode='delivery' ORDER BY rowid DESC"
        )
    ]


def available(db, names):
    """Remove revoked destinations from live tools without changing a saved session."""
    if not any(name.startswith(PREFIX) for name in names):
        return names
    active = {
        row[0]
        for row in db.execute(
            "SELECT id FROM desktop_folders WHERE mode='delivery' AND revoked_at IS NULL"
        )
    }
    return [name for name in names if not name.startswith(PREFIX) or name in active]


def describe(db, key):
    destination = registered(db, key, DELIVERY)
    return {
        "name": key,
        "description": f"按研究者要求将本人 outputs 中的结果写出至「{destination['label']}」，只新建，不覆盖。每个文件只写出一次。",
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "name": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 110,
                    "description": "outputs 内已有的单个报告、表格、文本或图片文件名，不含路径。",
                }
            },
            "required": ["name"],
        },
    }


def export(db, base, actor, key, args):
    from .db import event
    from .workspace import directory, file_bytes, snapshot

    if os.environ.get("SPUR_DESKTOP_EXPORT") != "1":
        raise Problem("请使用已授权的桌面工作台写出文件。")
    record = registered(db, key, DELIVERY)
    name = args.get("name")
    if (
        set(args) != {"name"}
        or not isinstance(name, str)
        or not materials.safe_name(name)
        or Path(name).suffix.lower() not in EXPORT_TYPES
    ):
        raise Problem("请使用 outputs 下已有的单个结果文件名，不能写出程序或传入路径。")
    source = directory(base, "work", actor["session_id"], "workspace")
    data = file_bytes(source, name)
    digest = materials.digest(data)
    tid = actor["id"]
    artifact = snapshot(db, tid, name, digest, data)
    result = {"name": name, "destination": record["label"], "artifact_id": artifact, "sha256": digest}
    previous = db.execute(
        "SELECT relative_path FROM desktop_exports WHERE folder_id=? AND artifact_id=?", (key, artifact)
    ).fetchone()
    if previous:
        return {**result, "path": previous["relative_path"], "duplicate": True}
    count, total = db.execute(
        """SELECT count(*),coalesce(sum(a.size),0) FROM desktop_exports x JOIN artifacts a
           ON x.artifact_id=a.id WHERE a.turn_id=?""",
        (tid,),
    ).fetchone()
    if count >= 40 or total + len(data) > MAX_BATCH:
        raise Problem("本轮写出上限为 40 份文件、合计 32 MiB。")
    folder = current(record)
    stamp = now()
    batch = f"{stamp[:10]}-{tid[:12]}"
    target = directory(folder, "Spur-交付", batch) / name
    if target.resolve() != target.absolute():
        raise Problem("交付路径发生变化，请核对目录。")
    try:
        with target.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        raise Problem("目的地已有同名文件，未覆盖。请核对后另存。") from None
    relative = target.relative_to(folder).as_posix()
    db.execute("INSERT INTO desktop_exports VALUES (?,?,?,?)", (key, artifact, relative, stamp))
    event(
        db,
        tid,
        "file",
        "已写出至 " + record["label"],
        f"{relative}\n{len(data)} 字节 · SHA-256 {digest}",
    )
    return {**result, "path": relative}
