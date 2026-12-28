"""A native session owns exactly one folder. Only /outputs may be writable by Codex."""

import os
from pathlib import Path

from .config import Paths
from .db import Problem, event, new_id, transaction
from .materials import MAX_BYTES, OUTPUT_FORMATS, digest, original, safe_name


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
    directory(folder, "outputs")
    inputs = directory(folder, "inputs")
    records = []
    with transaction(paths.database, write=False) as db:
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
    return folder, records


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
                data = path.read_bytes()
                if len(data) > min(MAX_BYTES, budget):
                    skipped += 1
                    continue
                budget -= len(data)
                found[rel.as_posix()] = (digest(data), data)
    return found, skipped


def collect(paths: Paths, session_id: str, turn_id: str):
    found, skipped = outputs(workspace(paths, session_id))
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
            db.execute(
                "INSERT INTO artifacts VALUES (?,?,?,?,?,?)",
                (new_id(), turn_id, name, checksum, len(data), data),
            )
            event(db, turn_id, "file", "已保存 " + name, f"{len(data)} 字节 · SHA-256 {checksum}")
        if skipped:
            event(db, turn_id, "warning", "部分输出未收录", "仅收录常用格式、大小合规的独立文件。")
