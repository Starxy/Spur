"""Single-flight JSON-RPC over stdio, with cancellable waits and no inherited tokens."""

import json
import os
import queue
import secrets
import shutil
import subprocess
import threading
import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit

from .db import Problem


class ConnectionIssue(Problem):
    def __init__(self, state: str, message: str):
        super().__init__(message)
        self.state = state


def cli_path(name: str):
    """Use the same executable for discovery, sign-in and the actual session."""
    found = shutil.which(name)
    if found or os.name != "nt" or name not in ("codex", "agy"):
        return found
    # Explorer and a running Spur can still have the PATH from before installation.
    local = os.environ.get("LOCALAPPDATA")
    if local:
        folder = "Programs/OpenAI/Codex/bin" if name == "codex" else "agy/bin"
        candidate = Path(local) / folder / f"{name}.exe"
        if candidate.is_absolute() and candidate.is_file():
            return str(candidate)
    candidate = Path.home() / ".local" / "bin" / f"{name}.exe"
    return str(candidate) if candidate.is_file() else None


def executable(name: str):
    path = cli_path(name)
    if not path:
        raise ConnectionIssue("missing", f"未找到 {name}，请先安装命令行工具。")
    return path


def environment():
    # MXC also needs SystemDrive and Windows' common folder variables. Inheriting the
    # full parent environment would expose personal tools, credentials and overrides.
    keep = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "TMPDIR",
        "USERPROFILE",
        "HOMEDRIVE",
        "HOMEPATH",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "USER",
        "USERNAME",
        "HOME",
        "LANG",
        "LC_ALL",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "TERM",
        "SYSTEMDRIVE",
        "ALLUSERSPROFILE",
        "PUBLIC",
        "PROGRAMW6432",
        "COMMONPROGRAMFILES",
        "COMMONPROGRAMFILES(X86)",
        "COMMONPROGRAMW6432",
        "PSMODULEPATH",
        "COMPUTERNAME",
        "OS",
        "PROCESSOR_ARCHITECTURE",
        "USERDOMAIN",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    # Preserve configured local transports without forwarding embedded credentials.
    for key in ("HTTP_PROXY", "HTTPS_PROXY"):
        value = os.environ.get(key)
        if value:
            proxy = urlsplit(value)
            if (
                proxy.scheme in {"http", "https"}
                and proxy.hostname in {"localhost", "127.0.0.1", "::1"}
                and not (proxy.username or proxy.password or proxy.query or proxy.fragment)
                and proxy.path in ("", "/")
            ):
                env[key] = value
    if any(key in env for key in ("HTTP_PROXY", "HTTPS_PROXY")) and "NO_PROXY" in os.environ:
        env["NO_PROXY"] = os.environ["NO_PROXY"]
    return env


def process_group(pid):
    """Tie only this RPC process and its descendants to our worker's lifetime."""
    if os.name != "nt":
        return None
    import win32api
    import win32con
    import win32job

    handle = win32job.CreateJobObject(None, "SpurV2-" + secrets.token_hex(16))
    limits = win32job.QueryInformationJobObject(handle, win32job.JobObjectExtendedLimitInformation)
    limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(handle, win32job.JobObjectExtendedLimitInformation, limits)
    process = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, pid)
    try:
        win32job.AssignProcessToJobObject(handle, process)
    finally:
        process.Close()
    return handle


class RpcFailure(Problem):
    def __init__(self, method, error):
        message = str(error.get("message", "")).lower()
        detail = "请检查运行时连接与成员设置。"
        self.authentication = (method.startswith("session/") and error.get("code") == -32000) or any(
            word in message
            for word in (
                "authentication",
                "unauthenticated",
                "login",
                "sign in",
                "auth required",
                "unauthorized",
            )
        )
        if self.authentication:
            detail = "请重新登录专用运行环境。"
        elif "quota" in message or "rate limit" in message:
            detail = "请检查账号额度，稍后再试。"
        elif method in ("thread/resume", "session/resume", "session/load"):
            detail = "无法接续原会话。请检查专用配置，也可以重新开始会话。"
        elif method == "command/exec":
            detail = "终端自检失败，请检查 Windows 沙箱和 Codex 版本。"
        # Never expose the protocol's raw error: it may include request text or credentials.
        super().__init__(f"{method} 失败。{detail}")


class Connection:
    def __init__(self, command, cwd, on_message=None, *, timeout=45, env=None, on_tick=None):
        exe = executable(command[0])
        self.timeout = timeout
        self.deadline = time.monotonic() + timeout
        self.on_message = on_message
        self.on_tick = on_tick
        self.next_tick = 0
        self.number = 0
        self.inbox = queue.SimpleQueue()
        self.child = subprocess.Popen(
            [exe, *command[1:]],
            cwd=cwd,
            env=env or environment(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            self.group = process_group(self.child.pid)
        except Exception:
            self.child.kill()
            self.child.wait()
            raise
        self.reader = threading.Thread(target=self.read_lines, daemon=True)
        self.reader.start()

    def read_lines(self):
        try:
            for line in self.child.stdout:
                msg = json.loads(line)
                if not isinstance(msg, dict):
                    break
                self.inbox.put(msg)
        except (UnicodeError, OSError, ValueError):
            pass
        finally:
            self.inbox.put(None)

    def send(self, message):
        self.child.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
        self.child.stdin.flush()

    def notify(self, method, params=None):
        self.send({"method": method, "params": params or {}})

    def call(self, method, params):
        self.number += 1
        number = self.number
        self.send({"id": number, "method": method, "params": params})
        result = self.wait_for(lambda m: m.get("id") == number and "method" not in m)
        if "error" in result:
            raise RpcFailure(method, result["error"])
        return result["result"]

    def wait_for(self, match):
        while True:
            at = time.monotonic()
            if at >= self.deadline:
                raise TimeoutError
            if self.on_tick and at >= self.next_tick:
                self.next_tick = at + 0.25
                self.on_tick(self)
            try:
                msg = self.inbox.get(timeout=min(0.25, self.deadline - at))
            except queue.Empty:
                continue
            if msg is None:
                raise Problem("运行时连接已断开。请检查专用配置和软件版本。")
            if match(msg):
                return msg
            if "method" in msg:
                response = (
                    self.on_message(msg["method"], msg.get("params") or {}) if self.on_message else None
                )
                if "id" in msg:
                    reply = (
                        {"result": response}
                        if response is not None
                        else {"error": {"code": -32601, "message": "Unsupported request"}}
                    )
                    self.send({"id": msg["id"], **reply})

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        with suppress(OSError):
            self.child.stdin.close()
        try:
            self.child.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self.child.kill()
            self.child.wait()
        finally:
            if self.group:
                self.group.Close()
        self.reader.join(timeout=2)
        self.child.stdout.close()
