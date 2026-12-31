"""MCP file tools for a single live room. No host paths or process execution."""

import codecs
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from weakref import WeakValueDictionary

from . import desktop_folders, materials, room_folders
from .db import Problem, event, new_id, now, one, rows, transaction
from .skill_packages import check_directory, read_bytes

TEXT = materials.TEXT_FORMATS | {".rst", ".qmd", ".rmd", ".ipynb", ".markdown"}
READABLE = TEXT | materials.DOCUMENT_FORMATS
OFFICE = {".docx", ".pptx"}
READ_LABELS = {
    "list_room_files": "查看工作目录",
    "search_room_files": "搜索工作目录",
    "read_room_file": "读取工作目录文件",
}
READ = tuple(READ_LABELS)
WRITE = ("write_room_file", "edit_room_file")
TOOLS = READ + WRITE
MAX_PATH = 400
MAX_DEPTH = 12
PER_PAGE = 80
MAX_ENTRIES = 4096
MAX_WRITE = 64000
_writing = WeakValueDictionary()
_guard = Lock()

PATH = {"type": "string", "maxLength": MAX_PATH, "description": "工作目录内的相对路径，用 / 分隔。"}
OFFSET = {"type": "integer", "minimum": 0, "maximum": materials.MAX_TEXT}
VERSION = {"type": "string", "pattern": "^[a-f0-9]{16}$", "description": "上次读取返回的 version。"}
CONTENT = {"type": "string", "maxLength": MAX_WRITE}


def tools(grant):
    if not grant:
        return ()
    return TOOLS if grant["access"] == "write" else READ


def describe(tool):
    description, fields, required = {
        "list_room_files": (
            "列出当前工作目录或子目录中的文件和文件夹。省略 path 从根目录开始。",
            {"path": PATH, "offset": OFFSET},
            [],
        ),
        "search_room_files": (
            "递归搜索目录内的文件名和正文，每个文件取首处命中。按 nextOffset 续查，skipped 是无法读取的项数。",
            {
                "query": {"type": "string", "minLength": 1, "maxLength": 180},
                "path": PATH,
                "offset": OFFSET,
            },
            ["query"],
        ),
        "read_room_file": (
            "按相对路径读取最新文本或 PDF、Office 提取文字。续读时带上 version 与 nextOffset。offset 按字符计。",
            {"path": PATH, "offset": OFFSET, "version": VERSION},
            ["path"],
        ),
        "write_room_file": (
            "在工作目录中新建 UTF-8 文本（含 Markdown、表格、代码），可包含子目录。不会覆盖已有文件。",
            {"path": PATH, "text": CONTENT},
            ["path", "text"],
        ),
        "edit_room_file": (
            "用读到的 version 就地替换一处唯一原文。支持文本及 Word、PPT 同一文字片段。"
            "按研究者意图修改，版本变化须重读。成功后返回新 version。",
            {
                "path": PATH,
                "version": VERSION,
                "old_text": {**CONTENT, "minLength": 1},
                "new_text": CONTENT,
            },
            ["path", "version", "old_text", "new_text"],
        ),
    }[tool]
    return {
        "name": tool,
        "description": description,
        "annotations": {
            "readOnlyHint": tool in READ,
            "destructiveHint": tool == "edit_room_file",
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": fields,
            "required": required,
        },
    }


def validate(tool, args):
    schema = describe(tool)["inputSchema"]
    if not set(schema["required"]) <= args.keys() <= schema["properties"].keys():
        raise Problem("请核对文件工具的参数。")
    for name, value in args.items():
        field = schema["properties"][name]
        if field["type"] == "integer":
            if type(value) is not int or not 0 <= value <= field["maximum"]:
                raise Problem("文件位置应为有效的非负整数。")
        elif (
            not isinstance(value, str)
            or not field.get("minLength", 0) <= len(value) <= field.get("maxLength", MAX_WRITE)
            or "\0" in value
        ):
            raise Problem("请检查文件名、文字和长度。")
    if tool == "read_room_file" and args.get("offset") and "version" not in args:
        raise Problem("续读请提供上次返回的 version。")


def permitted_name(name):
    return (
        materials.safe_name(name)
        and not name.startswith("~$")
        and name.casefold()
        not in ("node_modules", "__pycache__", "appdata", "system volume information")
    )


def relative(value, *, folder=False):
    if folder and value in ("", "."):
        return ()
    parts = value.split("/")
    if not 1 <= len(parts) <= MAX_DEPTH or not all(permitted_name(p) for p in parts):
        raise Problem("请使用目录内的相对路径，不能使用隐藏项、绝对路径或目录跳转。")
    if not folder and Path(parts[-1]).suffix.lower() not in READABLE:
        raise Problem("仅支持文本、表格、代码、PDF 和 Office 文档。")
    return parts


def check_entry(path, *, folder):
    info = path.stat(follow_symlinks=False)
    if (
        getattr(info, "st_file_attributes", 0) & 0x406
        or (folder and not stat.S_ISDIR(info.st_mode))
        or (not folder and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1))
    ):
        raise Problem("请使用独立、可见的普通文件和目录，不能经过链接或系统文件。")
    if folder:
        check_directory(path)
    return info


def resolve(record, name, *, folder=False, create=False):
    parts = relative(name, folder=folder)
    parent = desktop_folders.current(record)
    for part in parts if folder else parts[:-1]:
        parent = parent / part
        if create:
            parent.mkdir(mode=0o700, exist_ok=True)
        check_entry(parent, folder=True)
    return parent if folder else parent / parts[-1]


def read(path):
    check_entry(path, folder=False)
    return read_bytes(path, materials.MAX_BYTES)


def content(path, raw):
    ext = path.suffix.lower()
    if ext in materials.DOCUMENT_FORMATS:
        return materials.document_text(ext, raw)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise Problem("请将文本保存为 UTF-8。") from None
    if "\0" in text or len(text) > materials.MAX_TEXT:
        raise Problem("文件是二进制或超过 2 Mi 个字符，无法作为文本读取。")
    return text


def version(raw):
    return materials.digest(raw)[:16]


def require_version(raw, expected):
    if version(raw) != expected:
        raise Problem("文件已变化，请重新读取最新版本后再决定如何修改。")


def entries(folder, root):
    found = []
    with os.scandir(folder) as items:
        for i, entry in enumerate(items):
            if i >= MAX_ENTRIES:
                raise Problem("单个目录内条目过多，请指定更具体的子目录。")
            if not permitted_name(entry.name):
                continue
            path = Path(entry.path)
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
                if not is_dir and path.suffix.lower() not in READABLE:
                    continue
                info = check_entry(path, folder=is_dir)
            except (OSError, Problem):
                continue
            name = path.relative_to(root).as_posix()
            if len(name) <= MAX_PATH and len(path.relative_to(root).parts) <= MAX_DEPTH:
                found.append(
                    {
                        "path": name,
                        "kind": "directory" if is_dir else "file",
                        "size": 0 if is_dir else info.st_size,
                    }
                )
    return sorted(found, key=lambda item: (item["kind"], item["path"].casefold()))


def walk(folder, root, budget):
    for item in entries(folder, root):
        budget[0] -= 1
        if budget[0] < 0:
            raise Problem("目录较大，请按子目录分别搜索。")
        if item["kind"] == "file":
            yield item
        else:
            child = root / item["path"]
            check_entry(child, folder=True)
            yield from walk(child, root, budget)


def suggestions(paths, key, folder_id):
    """Offer relative filenames to the composer without opening any file contents."""

    def current():
        with transaction(paths.database, write=False) as db:
            record = room_folders.binding(db, key)
            if not record or record["id"] != folder_id or not (paths.desktop or record["managed"]):
                raise Problem("工作目录已变化，请重新打开。", 404)
            return desktop_folders.current(record)

    try:
        root = current()
        files = []
        more = False
        for item in walk(root, root, [4096]):
            if item["size"] > materials.MAX_BYTES:
                continue
            if len(files) >= 1024:
                more = True
                break
            files.append({"path": item["path"], "size": item["size"]})
        current()
        return {"files": files, "more": more}
    except OSError:
        raise Problem("无法列出工作目录，请核对文件夹位置。") from None


def search(record, root, folder, query, offset):
    import re

    pattern = re.compile(re.escape(query), re.I)
    matches = []
    scanned = skipped = 0
    remaining = 12 * 1024 * 1024
    more = None
    for i, item in enumerate(walk(folder, root, [12000])):
        if i < offset:
            continue
        name, size = item["path"], item["size"]
        if (
            len(matches) >= 16
            or scanned >= PER_PAGE
            or (size <= materials.MAX_BYTES and size > remaining)
        ):
            more = i
            break
        scanned += 1
        found = bool(pattern.search(name))
        try:
            if size > materials.MAX_BYTES:
                raise Problem("文件过大。")
            remaining -= size
            path = resolve(record, name)
            raw = read(path)
            text = content(path, raw)
        except (Problem, OSError):
            skipped += 1
            if found:
                matches.append({"path": name})
            continue
        hit = pattern.search(text)
        if hit:
            start = max(0, hit.start() - 100)
            matches.append(
                {
                    "path": name,
                    "version": version(raw),
                    "line": text.count("\n", 0, hit.start()) + 1,
                    "offset": start,
                    "text": text[start : hit.end() + 100],
                }
            )
        elif found:
            matches.append({"path": name})
    return {"matches": matches, "scanned": scanned, "skipped": skipped, "nextOffset": more}


def inspect(record, tool, args):
    name, offset = args.get("path", ""), args.get("offset", 0)
    if tool == "read_room_file":
        path = resolve(record, name)
        raw = read(path)
        if "version" in args:
            require_version(raw, args["version"])
        text = content(path, raw)
        if offset > len(text):
            raise Problem("位置超出文字长度。")
        end = offset + materials.CHUNK
        return {
            "path": name,
            "version": version(raw),
            "offset": offset,
            "text": text[offset:end],
            "nextOffset": end if end < len(text) else None,
            "format": "extracted" if path.suffix.lower() in materials.DOCUMENT_FORMATS else "text",
        }
    root = desktop_folders.current(record)
    folder = resolve(record, name, folder=True)
    if tool == "search_room_files":
        return search(record, root, folder, args["query"], offset)
    files = entries(folder, root)
    end = offset + PER_PAGE
    return {"entries": files[offset:end], "nextOffset": end if end < len(files) else None}


def replace_text(path, raw, old, new):
    text = content(path, raw)
    if not old or (first := text.find(old)) < 0 or text.find(old, first + 1) >= 0 or old == new:
        raise Problem("请给出一处唯一的原文和不同的新文字。若有重名，请多带一些上下文。")
    ext = path.suffix.lower()
    if ext in OFFICE:
        from .office_text import replace_span

        data = replace_span(ext, raw, old, new)
        if content(path, data) != text.replace(old, new, 1):
            raise Problem("修改会影响其他文字，已保留原件。")
        return data
    if ext not in TEXT:
        raise Problem("此格式仅支持读取，可将修改稿另存为 Markdown 或 CSV。")
    updated = text.replace(old, new, 1)
    if len(updated) > materials.MAX_TEXT:
        raise Problem("修改后的文件文字过长。")
    return updated.encode("utf-8-sig" if raw.startswith(codecs.BOM_UTF8) else "utf-8")


def publish(record, name, previous, data):
    """Stage in the destination directory and check again immediately before publication."""
    if len(data) > materials.MAX_BYTES:
        raise Problem("文件超过 8 MiB。")
    target = resolve(record, name, create=previous is None)
    if previous is None and target.exists():
        raise Problem("已有同名文件。请先读取原件，用 edit_room_file 修改。")
    with NamedTemporaryFile(dir=target.parent, prefix=".spur-", delete=False) as fp:
        temp = Path(fp.name)
        try:
            fp.write(data)
            fp.flush()
            os.fsync(fp.fileno())
        except OSError:
            fp.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if resolve(record, name) != target or read(temp) != data:
            raise Problem("临时文件或路径已变化。")
        if previous is None:
            # Neither operation replaces a file created concurrently.
            if os.name == "nt":
                temp.rename(target)
            else:
                os.link(temp, target)
        else:
            if read(target) != previous:
                raise Problem("文件刚刚被修改，请重新读取。")
            if not target.stat().st_mode & stat.S_IWUSR:
                raise Problem("文件是只读的，未修改。")
            temp.chmod(stat.S_IMODE(target.stat().st_mode))
            os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def write(db, record, tid, tool, args):
    name = args["path"]
    path = resolve(record, name) if tool == "edit_room_file" else Path(*relative(name))
    previous = None
    if tool == "edit_room_file":
        previous = read(path)
        require_version(previous, args["version"])
        data = replace_text(path, previous, args["old_text"], args["new_text"])
    else:
        if path.suffix.lower() not in TEXT or not args["text"]:
            raise Problem("请新建非空的 UTF-8 文本文件。")
        data = args["text"].encode("utf-8")
    count, total = db.execute(
        "SELECT count(*),coalesce(sum(size+coalesce(length(previous),0)),0) FROM room_edits WHERE turn_id=?",
        (tid,),
    ).fetchone()
    if count >= 40 or total + len(data) + len(previous or b"") > 32 * 1024 * 1024:
        raise Problem("本轮目录修改已达 40 次或 32 MiB。")
    digest = materials.digest(data)
    db.execute(
        "INSERT INTO room_edits VALUES (?,?,?,?,?,?,?,?,NULL)",
        (new_id(), record["id"], tid, name, previous, digest, len(data), now()),
    )
    event(
        db,
        tid,
        "file",
        ("已新建 " if previous is None else "已修改 ") + name,
        f"{len(data)} 字节 · SHA-256 {digest}",
    )
    publish(record, name, previous, data)
    return {"path": name, "version": version(data), "size": len(data)}


def native_snapshot(record):
    """Bounded, in-memory snapshots of the same visible file types as the history UI."""
    root = desktop_folders.current(record)
    budget = 32 * 1024 * 1024
    files = {}
    incomplete = False
    try:
        for item in walk(root, root, [MAX_ENTRIES]):
            name = item["path"]
            if item["size"] > min(materials.MAX_BYTES, budget):
                incomplete = True
                continue
            data = read(resolve(record, name))
            files[name] = data
            budget -= len(data)
    except (Problem, OSError):
        incomplete = True
    return files, incomplete


def record_native_changes(job, record, before, incomplete):
    after, skipped = native_snapshot(record)
    budget = 32 * 1024 * 1024
    count = 0
    with transaction(job.path) as db:
        for name, data in after.items():
            old = before.get(name)
            if old == data or (old is None and incomplete):
                continue
            budget -= len(data) + len(old or b"")
            if count >= 40 or budget < 0:
                skipped = True
                break
            count += 1
            db.execute(
                "INSERT INTO room_edits VALUES (?,?,?,?,?,?,?,?,NULL)",
                (new_id(), record["id"], job.id, name, old, materials.digest(data), len(data), now()),
            )
            event(db, job.id, "file", "本轮期间目录变化 · " + name, "按工作前后的文件版本比较。")
        if incomplete or skipped or before.keys() - after.keys():
            event(db, job.id, "warning", "目录记录不完整", "删除、超限或读取失败的文件请在原目录核对。")


@contextmanager
def native_directory(job):
    # Avoid attributing another concurrent Spur writer's changes to this turn.
    with transaction(job.path, write=False) as db:
        record = room_folders.for_turn(db, job.id)
    if not record or record["access"] != "write" or not (job.paths.desktop or record["managed"]):
        raise Problem("工作目录授权已改变。")
    with _guard:
        lock = _writing.setdefault(record["identity"], Lock())
    while not lock.acquire(timeout=0.25):
        if job.stopping():
            raise InterruptedError
    try:
        root = desktop_folders.current(record)
        before, incomplete = native_snapshot(record)
        if job.stopping():
            raise InterruptedError
        yield root
    finally:
        try:
            if job.sent:
                record_native_changes(job, record, before, incomplete)
        except (Problem, OSError):
            job.note("warning", "目录已变化，未能保留原生改动记录。")
        finally:
            lock.release()


def history(db, key, turn=None):
    return rows(
        db,
        """SELECT e.id,e.path,e.created_at,e.reverted_at,e.previous IS NOT NULL AS edited,
                  json_extract(s.member_json,'$.name') AS author
           FROM room_folders f JOIN room_folders b ON b.room_id=f.room_id AND b.path=f.path AND b.identity=f.identity
           JOIN room_edits e ON e.folder_id=b.id JOIN turns t ON t.id=e.turn_id JOIN turn_sessions s ON s.turn_id=t.id
           WHERE f.room_id=? AND f.retired_at IS NULL AND (? IS NULL OR e.turn_id=?)
           ORDER BY e.rowid DESC LIMIT 60""",
        (key, turn, turn),
    )


def compare(paths, key, change_id):
    """Only display text from the recorded write, even after a subsequent edit."""
    with transaction(paths.database, write=False) as db:
        folder = room_folders.binding(db, key)
        if not folder or not (paths.desktop or folder["managed"]):
            raise Problem("请在原工作目录中查看。", 404)
        edit = one(
            db,
            """SELECT e.rowid,e.path,e.previous,e.sha256 FROM room_edits e
               JOIN room_folders f ON f.id=e.folder_id WHERE e.id=? AND f.room_id=?
               AND f.path=? AND f.identity=? AND e.reverted_at IS NULL""",
            (change_id, key, folder["path"], folder["identity"]),
        )
        # For successive changes to the same file the next backup is the best
        # candidate for the exact version that a previous write produced.
        next_edit = db.execute(
            """SELECT e.previous FROM room_edits e JOIN room_folders f ON f.id=e.folder_id
               WHERE e.rowid>? AND f.room_id=? AND f.path=? AND f.identity=? AND e.path=?
               ORDER BY e.rowid LIMIT 1""",
            (edit["rowid"], key, folder["path"], folder["identity"], edit["path"]),
        ).fetchone()
    try:
        path = resolve(folder, edit["path"])
        data = next_edit["previous"] if next_edit else None
        if data is None or materials.digest(data) != edit["sha256"]:
            data = read(path)
        if materials.digest(data) != edit["sha256"]:
            raise Problem("文件后来有变化，未找到当时的版本。")
        old = content(path, edit["previous"]) if edit["previous"] is not None else ""
        new = content(path, data)
    except OSError:
        raise Problem("无法读取当时的文件。") from None
    with transaction(paths.database, write=False) as db:
        if room_folders.binding(db, key) != folder:
            raise Problem("工作目录已变化，请重新打开。")
    # Every write is a single contiguous substitution or a new file.
    start = len(os.path.commonprefix((old, new)))
    tail = len(os.path.commonprefix((old[start:][::-1], new[start:][::-1])))

    def excerpt(text):
        begin = max(0, start - 80)
        stop = min(len(text), len(text) - tail + 80, begin + 1600)
        return ("…" if begin else "") + text[begin:stop] + ("…" if stop < len(text) else "")

    return {"before": excerpt(old), "after": excerpt(new)}


def restore(paths, key, change_id, revision):
    from . import rooms, service

    with transaction(paths.database) as db:
        group = rooms.room(db, key)
        service.check_revision(group, revision)
        rooms.active(group)
        record = room_folders.binding(db, key)
        if not record or record["access"] != "write" or not (paths.desktop or record["managed"]):
            raise Problem("请在可修改的当前工作目录中恢复。")
        edit = one(
            db,
            """SELECT e.* FROM room_edits e JOIN room_folders f ON f.id=e.folder_id
                        WHERE e.id=? AND f.room_id=? AND f.path=? AND f.identity=?
                        AND e.previous IS NOT NULL AND e.reverted_at IS NULL""",
            (change_id, key, record["path"], record["identity"]),
        )
        try:
            raw = read(resolve(record, edit["path"]))
            if materials.digest(raw) != edit["sha256"]:
                raise Problem("文件此后又有变化，未覆盖。请先核对最新版本。")
            db.execute("UPDATE room_edits SET reverted_at=? WHERE id=?", (now(), change_id))
            event(db, edit["turn_id"], "file", "研究者已还原 " + edit["path"])
            publish(record, edit["path"], raw, edit["previous"])
        except OSError:
            raise Problem("文件无法还原，请检查路径或关闭正在使用它的程序。") from None
        return {"id": change_id}
