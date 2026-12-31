"""Durable, per-conversation delivery. The send boundary is persisted before RPC."""

import json
import secrets
import time
from dataclasses import dataclass, field

from . import (
    collaboration,
    desktop_folders,
    engines,
    goals,
    group_chat,
    mcp_servers,
    memory,
    receipts,
    resources,
    room_folders,
    rooms,
    supervision,
)
from .config import DEFAULT_MODELS, EFFORT, Paths
from .db import Problem, event, now, one, transaction
from .materials import digest
from .workspace import collect

TIMEOUT = 15 * 60


class GoalChanged(Exception):
    """Reassemble only before the durable send boundary."""


@dataclass
class Job:
    paths: Paths
    id: str
    session: str
    member: dict
    native: str | None
    identity: str | None
    materials: list[str]
    body: str
    quote: str | None
    ticket: str = field(repr=False)
    sent: bool = False
    last_update: float = 0
    team: dict | None = None
    directory: dict | None = None
    skills: list[dict] = field(default_factory=list)
    python: str | None = None
    attempt: int | None = None
    version: str | None = None
    requested_effort: str | None = None
    usage: dict | None = None
    handoff: list[dict] = field(default_factory=list)
    servers: list[dict] = field(default_factory=list, repr=False)

    @property
    def tools(self):
        return resources.turn_tools(self.member, self.team, self.directory, bool(self.materials))

    @property
    def native_tools(self):
        return bool(self.member.get("native_tools"))

    @property
    def shared_cwd(self):
        return self.native_tools and resources.shared_workspace(self.team, self.directory)

    @property
    def path(self):
        return self.paths.database

    def note(self, kind, title, detail=""):
        with transaction(self.path) as db:
            event(db, self.id, kind, title, detail)

    def stopping(self):
        with transaction(self.path, write=False) as db:
            return one(db, "SELECT status FROM turns WHERE id=?", (self.id,))["status"] == "stopping"

    def connected(self, native: str, identity: str, model: str, method: str, effort: str | None = None):
        if (
            not native
            or (self.native and self.native != native)
            or (self.identity and self.identity != identity)
        ):
            raise Problem("运行环境或会话信息已变化，无法继续原会话。请检查连接或重新开始会话。")
        if self.member["model"] != model:
            raise Problem("实际模型与成员设置不符，请检查连接和成员设置。")
        expected = self.requested_effort
        if not self.native_tools and not expected and model == DEFAULT_MODELS[self.member["runtime"]]:
            expected = EFFORT
        if expected and effort != expected:
            raise Problem(f"模型服务未确认 {expected} 推理强度，已停止发送。请重新检查连接。")
        with transaction(self.path) as db:
            if not db.execute(
                "SELECT 1 FROM turns WHERE id=? AND status='preparing' AND ticket_hash=?",
                (self.id, digest(self.ticket.encode())),
            ).fetchone():
                raise InterruptedError
            receipts.connected(db, self, model, effort, method)
            event(
                db,
                self.id,
                "session",
                "已继续使用原会话" if self.native else "已建立新会话",
                " · ".join(value for value in (model, effort, method) if value),
            )
        self.native, self.identity = native, identity

    def sending(self, *, role=None, prompt=None, tools=None):
        # No automatic retry past this commit, even if the provider response is lost.
        with transaction(self.path) as db:
            rooms.check_delivery(db, self.id)
            if goals.changed(db, self.id) or memory.changed(db, self):
                raise GoalChanged
            at = now()
            count = db.execute(
                """
                UPDATE turns SET status='sending',sent_at=?,updated_at=?
                WHERE id=? AND status='preparing' AND ticket_hash=? AND expires>?
                AND session_id=(SELECT session_id FROM chats WHERE id=turns.chat_id)
                """,
                (at, at, self.id, digest(self.ticket.encode()), int(time.time())),
            ).rowcount
            if not count:
                raise InterruptedError
            # A fresh Codex thread has no resumable record until its first
            # turn. A pause after connection must not pin that empty thread.
            if self.native:
                db.execute(
                    "UPDATE sessions SET native_id=?,identity=?,actual_model=? WHERE id=?",
                    (self.native, self.identity, self.member["model"], self.session),
                )
            receipts.sent(db, self, at, role, prompt, tools)
            event(db, self.id, "send", "正在发送消息")
        self.sent = True

    def accepted(self, key: str):
        with transaction(self.path) as db:
            db.execute(
                """
                UPDATE turns SET status=CASE WHEN status='sending' THEN 'running' ELSE status END,
                native_turn=?,updated_at=? WHERE id=?""",
                (key, now(), self.id),
            )
            event(
                db,
                self.id,
                "run",
                "运行时已接收" if self.member["runtime"] == "codex" else "已发出 ACP 请求",
            )

    def progress(self, text: str):
        at = time.monotonic()
        if at - self.last_update < 0.4 or not text:
            return
        if (
            self.team
            and self.team["data"].get("group_discussion")
            and group_chat.PASS.startswith(text.strip())
        ):
            return
        with transaction(self.path) as db:
            db.execute(
                "UPDATE turns SET answer=?,updated_at=? WHERE id=? AND status='running'",
                (text, now(), self.id),
            )
        self.last_update = at

    def finish(self, status: str, *, answer: str | None = None, error: str = ""):
        if self.sent and resources.can_write(self.member) and status != "unknown":
            try:
                collect(self.paths, self.session, self.id)
            except (Problem, OSError):
                self.note("warning", "未能核对输出目录", "请检查工作区。")
        with transaction(self.path) as db:
            current = one(
                db, "SELECT status,error,chat_id,ticket_hash FROM turns WHERE id=?", (self.id,)
            )
            if current["status"] != "stopping" and current["ticket_hash"] != digest(
                self.ticket.encode()
            ):
                return
            if current["status"] == "stopping":
                if restore_unsent(db, self.id):
                    receipts.finish(db, self, "queued")
                    return
                if not self.sent:
                    status = "cancelled"
                if status == "cancelled":
                    error = current["error"]
                if status == "done":
                    event(db, self.id, "stop", "中断前本轮已完成")
            db.execute(
                """
                UPDATE turns SET status=?,answer=coalesce(?,answer),error=?,updated_at=?,
                    ticket_hash=NULL,expires=NULL WHERE id=?""",
                (status, answer, error, now(), self.id),
            )
            receipts.finish(db, self, status)
            db.execute("UPDATE chats SET updated_at=? WHERE id=?", (now(), current["chat_id"]))
            if status == "queued":
                event(db, self.id, "queue", "发送前目标或记忆有更新，正在重新核对本轮依据")
            elif status == "cancelled":
                event(db, self.id, "stop", "已确认中断" if self.sent else "发送前已取消")
            elif status == "unknown":
                event(db, self.id, "warning", "尚未确认是否送达，未自动重发", error)
            if status in ("failed", "cancelled"):
                rooms.delivery_ended(db, self.id)
            if status == "done" and self.sent:
                stopping = current["status"] == "stopping"
                if self.team and self.team["data"].get("group_discussion"):
                    group_chat.completed(db, self.id, advance=not stopping)
                if not stopping:
                    supervision.completed(db, self.id)


def restore_unsent(db, key):
    """Only a pause/shutdown before the durable send boundary can release this claim."""
    if not db.execute("DELETE FROM deferred_turns WHERE turn_id=?", (key,)).rowcount:
        return False
    if not db.execute(
        """UPDATE turns SET status='queued',ticket_hash=NULL,expires=NULL,error='',updated_at=?
           WHERE id=? AND status='stopping' AND sent_at IS NULL
           AND session_id=(SELECT session_id FROM chats WHERE id=turns.chat_id)""",
        (now(), key),
    ).rowcount:
        return False
    event(db, key, "queue", "发送前已暂停，消息仍在排队", "恢复后仍会使用原消息编号。")
    return True


def claim(paths: Paths) -> Job | None:
    with transaction(paths.database) as db:
        row = db.execute("""
            SELECT t.*,s.member_json,s.native_id,s.identity,a.materials_json,q.answer AS quote
            FROM turns t JOIN chats c ON c.id=t.chat_id AND c.session_id=t.session_id
            JOIN members m ON m.id=c.member_id AND m.disabled=0
            JOIN turn_sessions s ON s.turn_id=t.id
            JOIN access_log a ON a.chat_id=c.id AND a.revision=t.revision AND a.session_id=t.session_id
            LEFT JOIN turns q ON q.id=t.quote_id AND q.session_id=t.session_id
            WHERE t.status='queued' AND NOT EXISTS (
                SELECT 1 FROM room_deliveries d JOIN room_posts p ON p.id=d.post_id
                JOIN room_posts root ON root.id=p.root_id JOIN rooms r ON r.id=p.room_id
                WHERE d.turn_id=t.id AND (
                    r.stage<>'active' OR p.epoch<>r.epoch OR root.stopped_at IS NOT NULL
                    OR (d.member_id=json_extract(p.context_json,'$.panel_lead') AND EXISTS (
                        SELECT 1 FROM room_deliveries peer JOIN turns review ON review.id=peer.turn_id
                        WHERE peer.post_id=p.id AND peer.turn_id<>t.id
                        AND review.status NOT IN ('done','failed','cancelled','closed')
                    ))
                )
            ) AND NOT EXISTS (
                SELECT 1 FROM turns p WHERE p.chat_id=t.chat_id AND p.seq<t.seq
                AND (p.status IN ('preparing','sending','running','stopping')
                    OR (p.session_id=t.session_id AND p.status IN ('queued','blocked','unknown')))
            ) ORDER BY t.seq LIMIT 1""").fetchone()
        if not row:
            return None
        token = secrets.token_urlsafe(32)
        db.execute(
            """
            UPDATE turns SET status='preparing',ticket_hash=?,expires=?,updated_at=? WHERE id=?
            """,
            (digest(token.encode()), int(time.time()) + TIMEOUT + 120, now(), row["id"]),
        )
        event(db, row["id"], "connect", "正在核对运行环境")
        person = resources.with_work(json.loads(row["member_json"]))
        person.pop("bio", None)  # A researcher-facing description is never an instruction.
        effort, switched = engines.resolve(db, row, person)
        if resources.needs_skill_reader(db, person, row["body"]):
            person["manual_skill"] = True
        person["tools"] = desktop_folders.available(db, person["tools"])
        library = set(person.get("library", ()))
        job = Job(
            paths,
            row["id"],
            row["session_id"],
            person,
            None if switched else row["native_id"],
            None if switched else row["identity"],
            [key for key in json.loads(row["materials_json"]) if key not in library],
            row["body"],
            row["quote"],
            token,
            team=collaboration.context(db, row["id"]),
            directory=room_folders.claim(db, row["id"], paths.desktop),
            requested_effort=effort,
            handoff=engines.handoff(db, row["session_id"]) if switched else [],
            servers=mcp_servers.assigned(db, paths, person),
        )
        if switched:
            event(
                db,
                row["id"],
                "session",
                "运行配置已变化，建立新会话",
                "仅使用当前授权范围内的最近对话。",
            )
        job.attempt = receipts.begin(db, job, row)
        return job


def recover(paths: Paths):
    """Called once with the application lock held. Never replay a possibly delivered turn."""
    with transaction(paths.database) as db:
        db.execute("UPDATE turns SET ticket_hash=NULL,expires=NULL WHERE ticket_hash IS NOT NULL")
        db.execute(
            "UPDATE turns SET status='queued',updated_at=? WHERE status='preparing' AND sent_at IS NULL",
            (now(),),
        )
        for row in db.execute(
            "SELECT id FROM turns WHERE status='stopping' AND sent_at IS NULL"
        ).fetchall():
            if not restore_unsent(db, row["id"]):
                db.execute(
                    "UPDATE turns SET status='cancelled',updated_at=? WHERE id=?", (now(), row["id"])
                )
                rooms.delivery_ended(db, row["id"])
        for row in db.execute(
            "SELECT id FROM turns WHERE status IN ('preparing','sending','running','stopping')"
        ).fetchall():
            db.execute(
                """
                UPDATE turns SET status='unknown',updated_at=?,error='开始发送消息后后台连接中断，暂时无法确认执行结果。'
                WHERE id=?""",
                (now(), row["id"]),
            )
            event(db, row["id"], "warning", "后台已恢复，未自动重发")
        db.execute(
            """UPDATE context_receipts SET ended_at=?,
                outcome=(SELECT status FROM turns WHERE id=context_receipts.turn_id)
                WHERE ended_at IS NULL""",
            (now(),),
        )
