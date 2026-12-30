"""Start only the selected provider's browser sign-in, without forwarding account data."""

import asyncio
import subprocess
from contextlib import suppress

from .codex import profile_env
from .config import Paths
from .db import Problem, transaction
from .wire import environment, executable


def login_command(paths: Paths, name: str):
    paths.prepare()
    if name == "agy":
        return [executable("agy"), "login"], environment()
    if name == "codex":
        args = [executable("codex"), "-c", 'cli_auth_credentials_store="file"', "login"]
        return args, profile_env(paths, create=True)
    raise Problem("请选择 Codex 或 Antigravity。", 400)


def active(paths: Paths) -> int:
    with transaction(paths.database, write=False) as db:
        return db.execute(
            "SELECT count(*) FROM turns WHERE status IN ('queued','preparing','sending','running','stopping')"
        ).fetchone()[0]


class BrowserLogin:
    """One user-initiated CLI at a time. Recheck even if the original page has closed."""

    def __init__(self, paths, refresh):
        self.paths = paths
        self.refresh = refresh
        self.provider = None
        self.current = None
        self.closed = False

    async def start(self, name):
        if self.current or self.closed:
            raise Problem("请先完成或取消已打开的登录。")
        self.current = asyncio.current_task()
        self.provider = name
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
            self.provider = None
            if proc and not self.closed:
                self.refresh(name)

    def cancel(self):
        if self.current:
            self.current.cancel()
