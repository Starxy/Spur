"""One local owner, a durable queue and bounded concurrency across conversations."""

import json
import logging
import threading
import time
from contextlib import suppress

from . import antigravity, codex, desktop_folders, python_env, resources, rooms
from .config import Paths
from .db import Problem, event, now, one, rows, transaction
from .jobs import GoalChanged, Job, claim, recover
from .service import request_stop
from .workspace import collect, prepare_files

LOG = logging.getLogger(__name__)
RUNTIMES = {"codex": codex, "agy": antigravity}


def failure(exc):
    if isinstance(exc, Problem):
        return str(exc)
    if isinstance(exc, TimeoutError):
        return "运行时等待超时，请检查连接。"
    if isinstance(exc, FileNotFoundError):
        return "未找到对应软件，请检查安装路径。"
    LOG.warning("Runtime error (%s)", type(exc).__name__)
    return "运行时连接异常，请检查版本、登录和工作区权限。"


class Connections:
    def __init__(self, paths: Paths):
        self.paths = paths
        self.lock = threading.Lock()
        self.checks = {}
        self.ready = {r: threading.Event() for r in RUNTIMES}

    def inspect(self, name: str):
        try:
            result = RUNTIMES[name].inspect(self.paths)
        except Exception as exc:
            result = {"error": failure(exc), "models": [], "terminal": []}
        with self.lock:
            self.checks[name] = {**result, "checking": False, "checked_at": now()}
            self.ready[name].set()

    def refresh(self, name: str):
        with self.lock:
            if self.checks.get(name, {}).get("checking"):
                return
            self.ready[name].clear()
            self.checks[name] = {"checking": True, "models": [], "terminal": [], "error": ""}
        threading.Thread(target=self.inspect, args=(name,), daemon=True).start()

    def snapshot(self):
        with self.lock:
            return self.checks.copy()

    def wait_for_check(self, name: str, job: Job):
        deadline = time.monotonic() + 90
        while not self.ready[name].wait(0.25):
            if job.stopping():
                raise InterruptedError
            if time.monotonic() >= deadline:
                raise Problem("连接自检未完成，请在连接设置中重新检查。")
        return self.snapshot()[name]

    def validate(self, job: Job):
        destinations = [t for t in job.tools if t.startswith(desktop_folders.PREFIX)]
        if destinations:
            if not job.paths.desktop:
                raise Problem("本轮包含写出到本机目录的权限，请从桌面版运行。")
            with transaction(job.path, write=False) as db:
                for key in destinations:
                    desktop_folders.registered(db, key, "delivery")
        name = job.member["runtime"]
        check = self.wait_for_check(name, job)
        job.version = check.get("version")
        if check.get("error"):
            raise Problem(check["error"])
        if not any(m["id"] == job.member["model"] for m in check["models"]):
            raise Problem("当前账号没有成员所选模型，请更换模型或重新检查连接。")
        mode = job.member["terminal"]
        if mode != "off" and mode not in check["terminal"]:
            raise Problem(check.get("terminal_error") or "终端权限未通过自检，请检查连接。")

        if job.member.get("environment") == "python" or "replay_python" in job.tools:
            experiment = check if name == "codex" else self.wait_for_check("codex", job)
            if not experiment.get("python"):
                raise Problem(
                    experiment.get("python_error") or "实验需要已通过自检的 Spur 专用 Codex 沙箱。"
                )

    def execute(self, job: Job):
        self.validate(job)
        if job.stopping():
            raise InterruptedError
        folder, records = prepare_files(
            self.paths,
            job.session,
            job.materials,
            job.member["terminal"] != "off" or job.member["environment"] == "python",
        )
        resources.prepare_skills(job, folder)
        if job.member["environment"] == "python":
            job.python = str(python_env.prepare(job.paths))
        job.note("policy", "本轮开放的 MCP 工具", "、".join(job.tools))
        return RUNTIMES[job.member["runtime"]].run(job, folder, records)


def deliver(job: Job, connections: Connections):
    try:
        result = connections.execute(job)
    except GoalChanged:
        result = {"status": "unknown" if job.sent else "queued"}
    except InterruptedError:
        result = {"status": "unknown" if job.sent else "cancelled", "error": "投递已停止。"}
    except Exception as exc:
        result = {"status": "unknown" if job.sent else "blocked", "error": failure(exc)}
    job.finish(**result)


def reconcile(paths: Paths, key: str):
    with transaction(paths.database, write=False) as db:
        previous = one(
            db,
            """
            SELECT t.native_turn,t.session_id,s.native_id,s.identity,s.member_json FROM turns t
            JOIN sessions s ON s.id=t.session_id JOIN chats c ON c.session_id=s.id
            WHERE t.id=? AND t.status='unknown'""",
            (key,),
        )
        person = json.loads(previous["member_json"])
    if person["runtime"] != "codex" or not previous["native_id"] or not previous["native_turn"]:
        raise Problem("没有可独立核对的原生轮次。请检查已留记录，确认后结束跟进。")
    result = codex.receipt(paths, previous)
    with transaction(paths.database) as db:
        updated = db.execute(
            """
            UPDATE turns SET status=?,answer=coalesce(?,answer),error=?,updated_at=?
            WHERE id=? AND status='unknown' AND session_id=(SELECT session_id FROM chats WHERE id=turns.chat_id)
            """,
            (result["status"], result.get("answer"), result.get("error", ""), now(), key),
        ).rowcount
        if not updated:
            raise Problem("该轮已处理或会话已变更。")
        event(db, key, "recovery", "已核对原轮次回执", "仅从 Codex 读取记录，未重复投递。")
        rooms.delivery_ended(db, key)
    if resources.can_write(person):
        with suppress(OSError, Problem):
            collect(paths, previous["session_id"], key)
    return {"id": key, "status": result["status"]}


class Worker:
    def __init__(self, paths: Paths, connections=None):
        self.paths = paths
        self.connections = connections or Connections(paths)
        self.stopping = threading.Event()
        self.wake = threading.Event()
        self.threads = []
        self.claim_lock = threading.Lock()

    def start(self):
        recover(self.paths)
        for name in RUNTIMES:
            self.connections.refresh(name)
        for target in (self.check_receipts, self.run, self.run):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self.threads.append(thread)

    def check_receipts(self):
        with transaction(self.paths.database, write=False) as db:
            pending = rows(
                db,
                """
                SELECT t.id FROM turns t JOIN chats c ON c.session_id=t.session_id
                WHERE t.status='unknown' AND t.native_turn IS NOT NULL""",
            )
        for item in pending:
            if self.stopping.is_set():
                return
            with suppress(Problem, OSError, TimeoutError):
                reconcile(self.paths, item["id"])
        self.wake.set()

    def run(self):
        while not self.stopping.is_set():
            try:
                with self.claim_lock:
                    if self.stopping.is_set():
                        return
                    job = claim(self.paths)
                if job:
                    deliver(job, self.connections)
                    self.wake.set()
                    continue
            except Exception as exc:
                LOG.error("Queue operation failed (%s)", type(exc).__name__)
            self.wake.wait(timeout=2)
            self.wake.clear()

    def close(self):
        with self.claim_lock:
            self.stopping.set()
        self.wake.set()
        with transaction(self.paths.database) as db:
            for turn in rows(
                db, "SELECT id,status FROM turns WHERE status IN ('preparing','sending','running')"
            ):
                request_stop(db, turn, "本机后台正在关闭", defer_unsent=True)
        for thread in self.threads:
            thread.join(timeout=18)
