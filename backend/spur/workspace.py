"""Stage authorized private inputs and collect supported files from outputs."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp

from .config import Paths
from .db import Problem, event, new_id, transaction
from .materials import MAX_BYTES, OUTPUT_FORMATS, TEXT_FORMATS, digest, original, safe_name


def directory(root: Path, *parts: str) -> Path:
    folder = root.joinpath(*parts)
    if folder.absolute() != folder.resolve() or not folder.is_relative_to(root):
        raise Problem("工作区路径异常，已停止操作。请重新开始会话。")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def regular(path: Path):
    return (
        not path.is_symlink()
        and not path.is_junction()
        and path.is_file()
        and path.stat().st_nlink == 1
        and path.resolve() == path.absolute()
    )


def workspace(paths: Paths, session_id: str):
    return directory(paths.root, "work", session_id, "workspace")


def prepare_files(paths: Paths, session_id: str, keys: list[str], with_files: bool):
    folder = workspace(paths, session_id)
    with transaction(paths.database, write=False) as db:
        return folder, stage_inputs(db, folder, keys, with_files)


def stage_inputs(db, folder: Path, keys: list[str], with_files: bool):
    directory(folder, "outputs")
    inputs = directory(folder, "inputs")
    records = []
    for key in keys:
        item = original(db, key)
        entry = {"id": key, "name": item["name"], "sha256": item["sha256"]}
        if with_files:
            # The opaque prefix also neutralizes reserved configuration filenames.
            if not safe_name(item["name"]):
                raise Problem("材料名称异常，已停止投递。")
            dest = inputs / f"{key}_{item['name']}"
            if dest.exists():
                if (
                    not regular(dest)
                    or dest.stat().st_size != item["size"]
                    or digest(dest.read_bytes()) != item["sha256"]
                ):
                    raise Problem("工作区材料已变更，请重新开始会话。")
            else:
                with dest.open("xb") as fh:
                    fh.write(item["data"])
            entry["path"] = dest.relative_to(folder).as_posix()
        records.append(entry)
    return records


def output_file(folder: Path, name: str):
    # Validate the original spelling before passing anything to Windows path handling.
    if not isinstance(name, str) or len(name) > 400:
        raise Problem("请使用 outputs 内的相对文件名。")
    parts = name.split("/")
    if not 1 <= len(parts) <= 5 or not all(safe_name(p) for p in parts):
        raise Problem("文件名无效，请勿传入绝对路径或目录跳转。")
    dest = directory(folder, "outputs").joinpath(*parts)
    if dest.suffix.lower() not in OUTPUT_FORMATS or dest.absolute() != dest.resolve():
        raise Problem("不支持该输出文件格式或路径。")
    return dest


def file_bytes(folder: Path, name: str):
    path = output_file(folder, name)
    if not regular(path) or path.stat().st_size > MAX_BYTES:
        raise Problem("找不到独立文件或超出 8 MiB。请检查 outputs 中的文件名和大小。")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or not regular(path):
        raise Problem("文件发生变化或过大，未收录。")
    return data


def write_text(folder: Path, name: str, data: bytes):
    # The MCP writer never follows a destination link or overwrites a shared inode.
    path = output_file(folder, name)
    if not safe_name(name) or path.suffix.lower() not in TEXT_FORMATS:
        raise Problem("只允许 outputs 下的单个文本文件名，如 experiment.py。")
    if path.exists() and not regular(path):
        raise Problem("目标文件异常，不能替换。")
    with NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        temp = Path(fp.name)
        fp.write(data)
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def snapshot(db, turn_id, name, checksum, data):
    saved = db.execute(
        "SELECT id,sha256 FROM artifacts WHERE turn_id=? AND name=?", (turn_id, name)
    ).fetchone()
    if saved:
        if saved["sha256"] != checksum:
            raise Problem("本轮已经交回过这个文件名的其他版本，请另存新文件。")
        return saved["id"]
    key = new_id()
    db.execute(
        "INSERT INTO artifacts VALUES (?,?,?,?,?,?)", (key, turn_id, name, checksum, len(data), data)
    )
    event(db, turn_id, "file", "已保存 " + name, f"{len(data)} 字节 · SHA-256 {checksum}")
    return key


def outputs(folder: Path):
    """Bound traversal, ignore links/devices and keep only validated file bytes."""
    base = directory(folder, "outputs")
    roots = [base]
    found, skipped = {}, 0
    budget = 32 * 1024 * 1024
    remaining = 500
    while roots:
        root = roots.pop()
        with os.scandir(root) as entries:
            for entry in entries:
                remaining -= 1
                if remaining < 0:
                    return found, skipped + 1
                path = Path(entry.path)
                rel = path.relative_to(base)
                if not safe_name(path.name) or path.is_symlink() or path.is_junction():
                    skipped += 1
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if len(rel.parts) < 5 and path.absolute() == path.resolve():
                        roots.append(path)
                    else:
                        skipped += 1
                    continue
                if (
                    not regular(path)
                    or path.suffix.lower() not in OUTPUT_FORMATS
                    or len(found) >= 40
                    or path.stat().st_size > min(MAX_BYTES, budget)
                ):
                    skipped += 1
                    continue
                with path.open("rb") as stream:
                    data = stream.read(min(MAX_BYTES, budget) + 1)
                if len(data) > min(MAX_BYTES, budget) or not regular(path):
                    skipped += 1
                    continue
                budget -= len(data)
                found[rel.as_posix()] = (digest(data), data)
    return found, skipped


def keep_native_edits(paths: Paths, folder: Path, turn_id: str):
    """Keep in-place edits as deliverables. Re-stage the original on the next turn."""
    with transaction(paths.database, write=False) as db:
        sources = db.execute(
            """SELECT m.id,m.name,m.size,m.sha256 FROM context_receipts r
               JOIN json_each(r.scope_json,'$.materials') a
               JOIN materials m ON m.id=json_extract(a.value,'$.id')
               WHERE r.turn_id=? AND r.sent_at IS NOT NULL
               AND json_extract(r.scope_json,'$.native_tools')=1
               AND NOT coalesce(json_extract(r.scope_json,'$.shared_cwd'),0)""",
            (turn_id,),
        ).fetchall()
    for key, name, size, checksum in sources:
        if not safe_name(name):
            continue
        source = directory(folder, "inputs") / f"{key}_{name}"
        if not regular(source):
            continue
        if source.stat().st_size == size and digest(source.read_bytes()) == checksum:
            continue
        # A unique directory avoids replacing an explicit output or a previous edit.
        target = Path(mkdtemp(prefix="附件改稿-", dir=directory(folder, "outputs")))
        source.rename(target / name)


def collect(paths: Paths, session_id: str, turn_id: str):
    folder = workspace(paths, session_id)
    keep_native_edits(paths, folder, turn_id)
    found, skipped = outputs(folder)
    with transaction(paths.database) as db:
        for name, (checksum, data) in found.items():
            last = db.execute(
                """
                SELECT a.sha256 FROM artifacts a JOIN turns t ON a.turn_id=t.id
                WHERE t.session_id=? AND a.name=? ORDER BY t.seq DESC LIMIT 1""",
                (session_id, name),
            ).fetchone()
            if last and last[0] == checksum:
                continue
            try:
                snapshot(db, turn_id, name, checksum, data)
            except Problem:
                event(db, turn_id, "warning", "交回后文件又有变化，保留交回时的版本", name)
        if skipped:
            event(db, turn_id, "warning", "部分输出未收录", "仅收录常用格式、大小合规的独立文件。")
