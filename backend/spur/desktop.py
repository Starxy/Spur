"""The desktop host owns the worker through two inherited pipes. No listening socket."""

import argparse
import asyncio
import base64
import json
import logging
import re
import subprocess
import sys
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from typing import BinaryIO

import httpx2
from filelock import Timeout

if __name__ == "__main__":
    # python -I -B -u <absolute path>. Only the bundled application is added.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from spur import desktop_folders, room_folders, skill_home
from spur.__main__ import login, login_command, running, stop
from spur.api import create_app
from spur.config import PORT, Paths
from spur.db import Problem, encode, new_id, transaction
from spur.materials import MAX_BYTES

LOG = logging.getLogger(__name__)
MAX_FRAME = 12 * 1024 * 1024  # One 8 MiB upload plus base64 and routing metadata.
ROUTE = re.compile(r"/api/[a-zA-Z0-9_/-]+(?:\?[A-Za-z0-9_=&%.-]+)?")
METHODS = {"GET", "POST", "PUT", "PATCH"}


def active(paths: Paths) -> int:
    with transaction(paths.database, write=False) as db:
        return db.execute(
            "SELECT count(*) FROM turns WHERE status IN ('queued','preparing','sending','running','stopping')"
        ).fetchone()[0]


def notices(paths: Paths):
    # Do not notify for every internal handoff or include any message text.
    with transaction(paths.database, write=False) as db:
        return dict(
            db.execute(
                """SELECT
                (SELECT coalesce(max(seq),0) FROM room_posts WHERE kind='request_decision') AS decision,
                (SELECT coalesce(max(seq),0) FROM room_posts WHERE kind='submit_report') AS report,
                (SELECT coalesce(max(updated_at),'') FROM turns
                   WHERE status IN ('failed','blocked','unknown')) AS problem,
                (SELECT coalesce(max(t.updated_at),'') FROM turns t
                   LEFT JOIN room_deliveries d ON d.turn_id=t.id
                   LEFT JOIN room_posts p ON p.id=d.post_id
                   WHERE t.status='done' AND (d.turn_id IS NULL OR p.kind='message')) AS reply"""
            ).fetchone()
        )


def acquire(paths: Paths, takeover: str | None):
    """Only a fresh confirmation for the current, idle legacy instance can close it."""
    paths.prepare()
    info = running(paths)
    if not info:
        return None
    if info.get("desktop"):
        raise Problem("此工作台已经在桌面版打开，请从托盘返回。")
    pending = active(paths)
    if pending or takeover != info["instance"]:
        return {"event": "occupied", "instance": info["instance"], "active": pending}
    stop(paths, info)
    return None


async def request(client, msg):
    method, path = msg.get("method"), msg.get("path")
    if method not in METHODS or not isinstance(path, str) or not ROUTE.fullmatch(path):
        raise Problem("无效的工作台请求。", 400)
    payload = base64.b64decode(msg.get("data", ""), validate=True)
    headers = {"X-Spur-Client": "v2", "Content-Type": "application/json"}
    if path == "/api/materials" and method == "POST":
        headers["X-Spur-Filename"] = msg.get("filename", "")
        headers["Content-Type"] = "application/octet-stream"
    if len(payload) > MAX_BYTES:
        raise Problem("每份材料最多 8 MiB。", 413)
    res = await client.request(method, path, headers=headers, content=payload)
    return {
        "status": res.status_code,
        "type": res.headers.get("content-type", "application/octet-stream"),
        "data": base64.b64encode(res.content).decode("ascii"),
    }


class BrowserLogin:
    """One user-initiated CLI at a time, confined to the desktop's private pipe."""

    def __init__(self, paths, client):
        self.paths = paths
        self.client = client
        self.current = None
        self.closed = False

    async def start(self, name):
        if self.current or self.closed:
            raise Problem("请先完成或取消已打开的登录。")
        self.current = asyncio.current_task()
        proc = None
        try:
            if await asyncio.to_thread(active, self.paths):
                raise Problem("请在当前任务完成后再登录。")
            args, env = login_command(self.paths, name)
            # The provider owns the browser flow. Neither the pipe nor the renderer sees its output.
            proc = await asyncio.create_subprocess_exec(
                *args,
                cwd=self.paths.root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            code = await asyncio.wait_for(proc.wait(), timeout=300)
            if code:
                raise Problem("登录未完成。请重新登录，或在浏览器授权后重新检查。")
            return True
        except asyncio.CancelledError:
            return False
        except TimeoutError:
            raise Problem("登录已超时。请重新打开登录页。") from None
        except OSError:
            raise Problem("未能启动登录，请检查软件是否已安装。") from None
        finally:
            if proc and proc.returncode is None:
                with suppress(ProcessLookupError):
                    proc.kill()
                await proc.wait()
            self.current = None
            if proc and not self.closed:
                await request(self.client, {"method": "POST", "path": f"/api/runtimes/{name}/check"})

    def cancel(self):
        if self.current:
            self.current.cancel()


async def dispatch(paths, client, msg, signin=None):
    if msg.get("op") == "api":
        return await request(client, msg)
    if msg.get("op") == "activity":
        return {"active": await asyncio.to_thread(active, paths)}
    if msg.get("op") == "login" and signin:
        return {"value": await signin.start(msg.get("name"))}
    if msg.get("op") == "cancel_login" and signin:
        signin.cancel()
        return {"value": True}
    if msg.get("op") == "notices":
        return {"value": await asyncio.to_thread(notices, paths)}
    if msg.get("op") == "skills":
        return {"value": await asyncio.to_thread(skill_home.command, paths, msg)}
    if msg.get("op") == "room_folders":
        return {"value": await asyncio.to_thread(room_folders.command, paths, msg)}
    if msg.get("op") == "folders":
        return {"value": await asyncio.to_thread(desktop_folders.command, paths, msg)}
    raise Problem("未知桌面操作。", 400)


async def exchange(paths: Paths, client, incoming: BinaryIO, outgoing: BinaryIO):
    # One reader, bounded concurrent operations, one writer. Inspection of a slow
    # local MCP service must not stall other requests or mix their responses.
    slots = asyncio.Semaphore(16)
    sending = asyncio.Lock()
    signin = BrowserLogin(paths, client)

    def emit(data):
        outgoing.write((encode(data) + "\n").encode())
        outgoing.flush()

    async def respond(msg):
        try:
            try:
                result = await dispatch(paths, client, msg, signin)
            except Problem as exc:
                result = {"error": str(exc), "status": exc.status}
            except (KeyError, TypeError, ValueError):
                result = {"error": "请检查桌面请求参数。", "status": 400}
            except Exception as exc:
                LOG.error("Desktop operation failed (%s)", type(exc).__name__)
                result = {"error": "桌面操作未完成，请检查本机文件或稍后重试。", "status": 500}
            async with sending:
                await asyncio.to_thread(emit, {"id": msg["id"], **result})
        finally:
            slots.release()

    emit({"event": "ready"})

    async def receive(tasks):
        while True:
            frame = await asyncio.to_thread(incoming.readline, MAX_FRAME + 1)
            if not frame or len(frame) > MAX_FRAME or not frame.endswith(b"\n"):
                return
            try:
                msg = json.loads(frame)
                if not isinstance(msg, dict) or type(msg.get("id")) is not int:
                    return
            except (ValueError, RecursionError):
                return
            await slots.acquire()
            tasks.create_task(respond(msg))

    async with asyncio.TaskGroup() as tasks:
        try:
            await receive(tasks)
        finally:
            signin.closed = True
            signin.cancel()


async def serve(paths, incoming, outgoing, *, worker=None, takeover=None, defaults=False):
    occupied = acquire(paths, takeover)
    if occupied:
        outgoing.write((encode(occupied) + "\n").encode())
        outgoing.flush()
        return
    app = create_app(replace(paths, desktop=True), worker=worker, defaults=defaults)
    transport = httpx2.ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        info = paths.root / "server.json"
        info.write_text(encode({"instance": new_id(), "desktop": True}), "utf-8")
        try:
            async with httpx2.AsyncClient(
                transport=transport, base_url=f"http://127.0.0.1:{PORT}", trust_env=False
            ) as client:
                await exchange(paths, client, incoming, outgoing)
        finally:
            info.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--take-over")
    parser.add_argument("--login", action="store_true")
    args = parser.parse_args()
    if args.login:
        raise SystemExit(login(Paths.local(), console=True))
    outgoing = sys.stdout.buffer
    sys.stdout = sys.stderr  # Reserve stdout for the wire, including during legacy shutdown.
    try:
        asyncio.run(
            serve(Paths.local(), sys.stdin.buffer, outgoing, takeover=args.take_over, defaults=True)
        )
    except (Problem, Timeout, RuntimeError, OSError) as exc:
        detail = str(exc) if isinstance(exc, Problem) else "无法启动本机工作台，请检查目录和其他实例。"
        outgoing.write((encode({"event": "failed", "error": detail}) + "\n").encode())
        outgoing.flush()
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
