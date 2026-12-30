"""Run, inspect or stop the current user's local V2 instance."""

import argparse
import json
import re
import subprocess
from pathlib import Path

import uvicorn
from filelock import FileLock, Timeout

from .api import create_app
from .codex import profile_env
from .config import FRONTEND, PORT, Paths
from .db import Problem, new_id
from .wire import environment, executable
from .worker import RUNTIMES, failure


def running(paths: Paths):
    try:
        with FileLock(paths.root / "workbench.lock", timeout=0):
            return None
    except Timeout:
        try:
            data = json.loads((paths.root / "server.json").read_text("utf-8"))
            if re.fullmatch(r"[0-9a-f]{32}", data["instance"]) and (
                data.get("desktop") is True or isinstance(data.get("port"), int)
            ):
                return data
        except (OSError, ValueError, KeyError, TypeError):
            pass
        raise Problem("V2 后台正在启动或关闭，请稍后重试。") from None


def stop(paths: Paths, info: dict):
    (paths.root / (info["instance"] + ".stop")).touch(exist_ok=True)
    try:
        with FileLock(paths.root / "workbench.lock", timeout=65):
            print("Spur V2 已停止。")
    except Timeout as exc:
        raise Problem("已请求退出，V2 后台仍在收尾。请稍后用 -Status 检查。") from exc


class Server(uvicorn.Server):
    def __init__(self, config, root: Path):
        super().__init__(config)
        self.info = root / "server.json"
        self.instance = new_id()
        self.signal = root / (self.instance + ".stop")

    async def main_loop(self):
        # The lifespan lock is already held and the socket is listening.
        self.info.write_text(json.dumps({"port": self.config.port, "instance": self.instance}), "utf-8")
        try:
            await super().main_loop()
        finally:
            self.info.unlink(missing_ok=True)
            self.signal.unlink(missing_ok=True)

    async def on_tick(self, counter: int):
        return self.signal.exists() or await super().on_tick(counter)


def login_command(paths: Paths, name: str):
    paths.prepare()
    if name == "agy":
        return [executable("agy"), "login"], environment()
    if name == "codex":
        args = [executable("codex"), "-c", 'cli_auth_credentials_store="file"', "login"]
        return args, profile_env(paths, create=True)
    raise Problem("请选择 Codex 或 Antigravity。", 400)


def login(paths: Paths, *, console=False, name="codex"):
    args, env = login_command(paths, name)
    print("请在浏览器中登录" + (" Spur 专用 Codex。" if name == "codex" else " Antigravity。"))
    return subprocess.run(
        args,
        cwd=paths.root,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0) if console else 0,
    ).returncode


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=("run", "stop", "status", "login", "check"), default="run", nargs="?"
    )
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    paths = Paths.local()
    paths.prepare()
    if args.action == "login":
        return login(paths)
    if args.action == "check":
        ok = True
        for name, runtime in RUNTIMES.items():
            try:
                r = runtime.inspect(paths)
                print(name, r["version"], "可用模型", len(r["models"]), "终端", r["terminal"] or "关闭")
                if r.get("terminal_error"):
                    print(r["terminal_error"])
                    ok = False
                if r.get("python"):
                    print("Python 3.12 实验与复跑环境自检通过。")
                elif r.get("python_error"):
                    print(r["python_error"])
                    ok = False
            except Exception as exc:
                print(name, failure(exc))
                ok = False
        return 0 if ok else 1
    info = running(paths)
    if info and info.get("desktop"):
        print("Spur 桌面版正在运行。请从系统托盘打开或退出。")
        return 0
    if args.action == "stop":
        if info:
            stop(paths, info)
        else:
            print("Spur V2 未运行。")
    elif info:
        print(f"Spur V2 正在运行 http://127.0.0.1:{info['port']}/")
    elif args.action == "status":
        print("Spur V2 未运行。")
        return 3
    else:
        if not (FRONTEND / "index.html").is_file():
            raise Problem("请先构建 V2 界面。")
        if args.port not in range(1024, 65536):
            raise Problem("请使用有效端口。")
        config = uvicorn.Config(
            create_app(paths, args.port, defaults=True),
            host="127.0.0.1",
            port=args.port,
            access_log=False,
            proxy_headers=False,
            log_level="info",
        )
        Server(config, paths.root).run()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Problem as exc:
        raise SystemExit(str(exc)) from None
