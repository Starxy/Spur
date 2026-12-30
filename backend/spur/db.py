"""Short, explicit SQLite transactions shared by the web service, workers and MCP."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

SCHEMA_VERSION = 22


class Problem(Exception):
    """An actionable message suitable for the local UI."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def new_id() -> str:
    return uuid4().hex


def encode(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def backup_before_upgrade(path: Path):
    """Called only by the workbench owner, before starting any worker."""
    if not path.exists():
        return None
    try:
        if path.resolve() != path.absolute() or path.stat().st_nlink != 1:
            raise Problem("数据库不能经过链接，未进行升级。")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source:
            version = source.execute("PRAGMA user_version").fetchone()[0]
            if not 0 < version < SCHEMA_VERSION:
                return None
            backups = path.parent / "backups"
            if backups.resolve() != backups.absolute():
                raise Problem("备份目录不能经过链接，未进行升级。")
            backups.mkdir(mode=0o700, exist_ok=True)
            dest = backups / f"workbench-v{version}-{now()[:10]}-{new_id()[:12]}.sqlite3"
            pending = dest.with_suffix(".partial")
            pending.touch(mode=0o600, exist_ok=False)
            try:
                # SQLite backup includes committed WAL pages without copying live lock files.
                with closing(sqlite3.connect(pending)) as target:
                    source.backup(target)
                    if target.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                        raise Problem("原库备份未通过校验，已停止升级。")
                    if target.execute("PRAGMA user_version").fetchone()[0] != version:
                        raise Problem("原库版本已变化，已停止升级。")
                pending.rename(dest)
                return dest
            finally:
                pending.unlink(missing_ok=True)
    except (sqlite3.Error, OSError):
        raise Problem("无法备份工作台数据库，未进行升级。请检查可用空间和本机目录权限。") from None


def init(path: Path):
    with transaction(path, write=False) as db:
        db.commit()
        db.execute("PRAGMA journal_mode = WAL")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in range(SCHEMA_VERSION + 1):
            raise RuntimeError("此数据目录由另一个版本创建，已停止启动。")
        schema = Path(__file__).with_name("schema.sql").read_text("utf-8")
        db.executescript("BEGIN IMMEDIATE;\n" + schema)
        if version < 19:
            from .materials import index_material

            for item in db.execute(
                """SELECT id,name,extracted FROM materials WHERE NOT EXISTS
                (SELECT 1 FROM indexed_materials WHERE material_id=materials.id)"""
            ):
                index_material(db, item["id"], item["name"], item["extracted"])
        if 0 < version < 4:
            # Release old unanswered requests without queuing a billable wake-up.
            # A pending reply or an already submitted result remains authoritative.
            db.execute("""
                INSERT OR IGNORE INTO task_failures(task_id,turn_id)
                SELECT p.id,t.id FROM room_posts p JOIN room_deliveries d ON d.post_id=p.id
                JOIN turns t ON t.id=d.turn_id JOIN rooms r ON r.id=p.room_id AND r.epoch=p.epoch
                JOIN room_posts root ON root.id=p.root_id
                WHERE p.sender_id IS NOT NULL AND p.kind IN ('assign_task','send_message')
                    AND t.status IN ('cancelled','closed','failed') AND root.stopped_at IS NULL
                    AND NOT EXISTS (SELECT 1 FROM room_posts a WHERE a.reply_to=p.id
                        AND a.kind IN ('submit_result','reply_message'))
                    AND NOT EXISTS (SELECT 1 FROM turns q WHERE q.chat_id=t.chat_id AND q.session_id=t.session_id
                        AND q.status IN ('queued','preparing','sending','running','stopping','unknown','blocked'))
                    AND NOT EXISTS (
                        SELECT 1 FROM room_posts q LEFT JOIN room_deliveries z ON z.post_id=q.id
                        LEFT JOIN turns child ON child.id=z.turn_id
                        WHERE t.sent_at IS NOT NULL AND q.root_id=p.root_id AND q.sender_id=d.member_id
                          AND q.kind IN ('send_message','request_decision')
                          AND (child.id IS NULL OR child.status NOT IN ('failed','cancelled','closed'))
                          AND NOT EXISTS (SELECT 1 FROM room_posts a WHERE a.reply_to=q.id
                            AND a.kind IN ('reply_message','decision')))
            """)
            db.execute("""
                UPDATE sessions SET native_id=NULL,identity=NULL,actual_model=NULL
                WHERE native_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM turns t WHERE t.chat_id=sessions.chat_id
                        AND t.session_id=sessions.id AND t.sent_at IS NOT NULL)
            """)


@contextmanager
def transaction(path: Path, *, write: bool = True) -> Iterator[sqlite3.Connection]:
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 10000")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


type WriteTarget = Path | sqlite3.Connection


@contextmanager
def write_scope(target: WriteTarget) -> Iterator[sqlite3.Connection]:
    """Let compound writes use the same validation and transaction as individual saves."""
    if isinstance(target, sqlite3.Connection):
        if not target.in_transaction:
            raise RuntimeError("批量写入需要已开启的事务。")
        yield target
    else:
        with transaction(target) as db:
            yield db


def one(db, sql, args=()):
    value = db.execute(sql, args).fetchone()
    if value is None:
        raise Problem("找不到这条记录，请刷新工作台。", 404)
    return dict(value)


def rows(db, sql, args=()):
    return [dict(row) for row in db.execute(sql, args)]


def event(db, turn_id: str, kind: str, title: str, detail: str = "", material_id: str | None = None):
    if len(detail) > 4000:
        detail = detail[:4000] + "\n…仅展示前 4000 字"
    return db.execute(
        "INSERT INTO events (turn_id,kind,title,detail,material_id,created_at) VALUES (?,?,?,?,?,?)",
        (turn_id, kind, title[:180], detail, material_id, now()),
    ).lastrowid
