"""Short, explicit SQLite transactions shared by the web service, workers and MCP."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

SCHEMA_VERSION = 27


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


def init(path: Path):
    with transaction(path, write=False) as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (25, 26, SCHEMA_VERSION) and (
            version != 0 or db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
        ):
            raise RuntimeError("工作台数据库版本不匹配，已停止启动。")
        db.commit()
        db.execute("PRAGMA journal_mode = WAL")
        if version != SCHEMA_VERSION:
            schema = Path(__file__).with_name("schema.sql").read_text("utf-8")
            # v25 allowed one turn per member and post. Rebuild just that leaf
            # table, keeping every original turn and route in the same transaction.
            upgrade = "ALTER TABLE room_deliveries RENAME TO deliveries_v25;" if version == 25 else ""
            db.executescript("BEGIN IMMEDIATE;\n" + upgrade + "\n" + schema)
            if version == 25:
                db.execute(
                    """INSERT INTO room_deliveries(turn_id,post_id,member_id)
                       SELECT turn_id,post_id,member_id FROM deliveries_v25"""
                )
                db.execute("DROP TABLE deliveries_v25")
                if db.execute("PRAGMA foreign_key_check").fetchone():
                    raise RuntimeError("工作台的消息发送记录不完整，未升级数据库。")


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
