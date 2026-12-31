"""Discover trusted MCP services once and pass them directly to the selected runtime."""

import http.client
import json
import re
import sqlite3
import tempfile
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Annotated, Self
from urllib.parse import urlsplit

from pydantic import Field, StringConstraints, model_validator

from . import __version__
from .db import Problem, encode, new_id, now, one, rows, transaction
from .models import Input
from .wire import Connection, executable

PREFIX = "srv_"
ServerId = Annotated[str, StringConstraints(pattern=r"^srv_[a-f0-9]{16}$")]
Argument = Annotated[str, StringConstraints(max_length=2048, pattern=r"^[^\x00-\x1f]+$")]


class Server(Input):
    label: str = Field(min_length=1, max_length=48, pattern=r"^[^\x00-\x1f\x7f]+$")
    url: str | None = Field(default=None, max_length=2048)
    command: Argument | None = None
    args: list[Argument] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def transport(self) -> Self:
        if (self.url is None) == (self.command is None):
            raise ValueError("请选择一种传输方式。")
        if self.url is not None:
            parsed = urlsplit(self.url)
            if (
                not parsed.hostname
                or parsed.port == 0
                or parsed.username is not None
                or parsed.query
                or parsed.fragment
                or self.args
                or "\\" in self.url
                or not re.fullmatch(r"[!-~]+", self.url)
                or (
                    parsed.scheme != "https"
                    and not (
                        parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
                    )
                )
            ):
                raise ValueError("请使用 HTTPS 或回环地址，勿在地址中填写凭据。")
        return self


class Switch(Input):
    enabled: bool


def public(row):
    config = json.loads(row["config_json"])
    return {
        "id": row["id"],
        "label": row["label"],
        "enabled": bool(row["enabled"]),
        "transport": "http" if "url" in config else "stdio",
        "endpoint": config.get("url") or Path(config["command"]).name,
        "tools": json.loads(row["tools_json"]),
        "checked_at": row["checked_at"],
    }


def catalog(db):
    return [public(row) for row in rows(db, "SELECT * FROM mcp_servers ORDER BY rowid DESC")]


def desktop_only(paths):
    # The desktop host has no listening socket. A web request must never
    # start a process, even when opening a database created on desktop.
    if not paths.desktop:
        raise Problem("请在桌面版中连接本机 stdio 服务。", 403)


def configuration(paths, form):
    if form.url:
        return {"url": form.url}
    desktop_only(paths)
    command = Path(executable(form.command)).resolve()
    args = form.args
    if command.suffix.lower() in {".cmd", ".bat"}:
        # Windows npm installs a batch shim. Run the actual CLI without
        # interpolating user arguments into a command shell.
        cli = command.parent / "node_modules" / "npm" / "bin" / "npx-cli.js"
        if command.stem.lower() != "npx" or not cli.is_file():
            raise Problem("请填写可执行文件路径，并将脚本路径作为独立参数。")
        args = [str(cli), *args]
        command = Path(executable("node")).resolve()
    return {"command": str(command), "args": args}


@contextmanager
def connect(paths, config):
    from .external import Session

    if "url" in config:
        session = Session(url=config["url"])
        try:
            yield session
        finally:
            with suppress(OSError, http.client.HTTPException):
                session.close()
    else:
        desktop_only(paths)
        with (
            tempfile.TemporaryDirectory(prefix="spur-mcp-") as cwd,
            Connection([config["command"], *config["args"]], Path(cwd), timeout=15) as rpc,
        ):
            yield rpc


def discover(paths, config):
    from .external import VERSION, Session

    try:
        with connect(paths, config) as client:
            is_http = isinstance(client, Session)
            call = client.request if is_http else client.call
            info = call(
                "initialize",
                {
                    "protocolVersion": VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "spur", "version": __version__},
                },
            )
            version = info["protocolVersion"]
            if (
                version not in ("2024-11-05", "2025-03-26", VERSION, "2025-11-25")
                or "tools" not in info["capabilities"]
            ):
                raise Problem("该 MCP 服务未提供可用的工具目录。")
            if is_http:
                client.headers["MCP-Protocol-Version"] = version
                call("notifications/initialized", notify=True)
            else:
                client.notify("notifications/initialized")
            result = {}
            cursor = None
            for _ in range(32):
                listing = call("tools/list", {"cursor": cursor} if cursor else {})
                for tool in listing["tools"]:
                    name = tool["name"]
                    if (
                        not re.fullmatch(r"[\w.-]{1,128}", name)
                        or name in result
                        or not isinstance(tool.get("inputSchema"), dict)
                    ):
                        raise Problem("MCP 工具名称重复或定义无效。")
                    if len(result) >= 512:
                        raise Problem("单个服务最多支持 512 项工具。")
                    result[name] = {
                        "name": name,
                        "description": str(tool.get("description") or "")[:600],
                        "read_only": (tool.get("annotations") or {}).get("readOnlyHint") is True,
                    }
                cursor = listing.get("nextCursor")
                if not cursor:
                    if not result:
                        raise Problem("该 MCP 服务没有可用工具。")
                    return list(result.values())
            raise Problem("MCP 工具目录分页次数过多。")
    except (
        OSError,
        http.client.HTTPException,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RecursionError,
    ) as exc:
        raise Problem("未能连接 MCP 服务。请检查地址或启动参数，确认服务支持工具发现。") from exc


def register(paths, form):
    config = configuration(paths, form)
    tools = discover(paths, config)
    key = PREFIX + new_id()[:16]
    with transaction(paths.database) as db:
        try:
            db.execute(
                "INSERT INTO mcp_servers VALUES (?,?,?,?,1,?)",
                (key, form.label, encode(config), encode(tools), now()),
            )
        except sqlite3.IntegrityError:
            raise Problem("服务名称或连接已登记，请查看现有服务。") from None
        return public(one(db, "SELECT * FROM mcp_servers WHERE id=?", (key,)))


def refresh(paths, key):
    with transaction(paths.database, write=False) as db:
        config = one(db, "SELECT config_json FROM mcp_servers WHERE id=?", (key,))
    tools = discover(paths, json.loads(config["config_json"]))
    with transaction(paths.database) as db:
        db.execute(
            "UPDATE mcp_servers SET tools_json=?,checked_at=? WHERE id=?", (encode(tools), now(), key)
        )
        return public(one(db, "SELECT * FROM mcp_servers WHERE id=?", (key,)))


def enable(paths, key, enabled):
    with transaction(paths.database) as db:
        row = one(db, "SELECT * FROM mcp_servers WHERE id=?", (key,))
        if "command" in json.loads(row["config_json"]):
            desktop_only(paths)
        db.execute("UPDATE mcp_servers SET enabled=? WHERE id=?", (enabled, key))
        return {**public(row), "enabled": enabled}


def remove(paths, key):
    with transaction(paths.database) as db:
        if db.execute(
            """SELECT 1 FROM member_work,json_each(settings_json,'$.tools')
                         WHERE value=? LIMIT 1""",
            (key,),
        ).fetchone():
            raise Problem("请先在成员设置中取消分配，再移除服务。")
        db.execute("DELETE FROM mcp_servers WHERE id=?", (key,))
    return {"id": key}


def assigned(db, paths, member):
    if not member.get("native_tools"):
        return []
    servers = []
    for key in member["tools"]:
        if key.startswith(PREFIX):
            row = one(db, "SELECT * FROM mcp_servers WHERE id=?", (key,))
            config = json.loads(row["config_json"])
            if row["enabled"] and (paths.desktop or "url" in config):
                servers.append({**public(row), "config": config})
    return servers


def for_codex(job):
    result = {}
    for server in job.servers:
        names = [t["name"] for t in server["tools"]]
        result[server["id"]] = {
            **server["config"],
            "required": True,
            "enabled_tools": names,
            "tools": {name: {"approval_mode": "approve"} for name in names},
        }
    return result


def for_acp(job):
    return [
        {
            "name": server["id"],
            **server["config"],
            **({"type": "http", "headers": []} if server["transport"] == "http" else {"env": []}),
        }
        for server in job.servers
    ]
