"""Codex App Server with a dedicated home and verified Windows permission profiles."""

import json
import os
import secrets
import tempfile
import tomllib
from pathlib import Path

from . import __version__, python_env, resources
from .config import DEFAULT_MODELS, EFFORT, Paths, model_option
from .db import Problem, encode
from .jobs import TIMEOUT, Job
from .materials import digest
from .native import Cancellation, catalog, instructions, mcp, prompt, require, version
from .wire import Connection, ConnectionIssue, environment, executable
from .workspace import directory, workspace

NO_LOGIN = "请用 ChatGPT 账号登录 Spur 专用的 Codex。"


def profile_env(paths: Paths, *, create=False):
    home = paths.codex.absolute()
    personal = (Path.home() / ".codex").resolve()
    inherited = Path(os.environ.get("CODEX_HOME") or personal).resolve()
    for base in (personal, inherited):
        require(
            not home.resolve().is_relative_to(base) and not base.is_relative_to(home.resolve()),
            "Spur 不能使用个人 Codex 目录。",
        )
    require(home == home.resolve(), "专用 Codex 配置不能经过链接。")
    if create:
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not home.is_dir():
        raise ConnectionIssue("login", NO_LOGIN)
    for path in home.iterdir():
        require(
            not path.is_symlink()
            and not path.is_junction()
            and path.resolve() == path
            and (not path.is_file() or path.stat().st_nlink == 1),
            "专用配置不能链接到其他文件。",
        )
    config = home / "config.toml"
    if config.exists():
        try:
            settings = tomllib.loads(config.read_text("utf-8"))
        except ValueError as exc:
            raise Problem("专用 Codex 配置无法解析。") from exc
        require(
            not set(settings).difference(
                {"model", "model_reasoning_effort", "notice", "cli_auth_credentials_store"}
            ),
            "专用 Codex 配置含额外设置，请检查独立目录，避免继承个人工具和记录。",
        )
    return {**environment(), "CODEX_HOME": str(home)}


def command(paths: Paths, cwd: Path, terminal: str, python: Path | None = None, *, effort=EFFORT):
    env = profile_env(paths)
    native_tools = terminal == "native"
    flags = dict.fromkeys(
        (
            "apps",
            "hooks",
            "memories",
            "multi_agent",
            "view_image",
            "image_generation",
            "chronicle",
            "plugins",
            "js_repl",
        ),
        False,
    )
    if native_tools:
        for feature in ("view_image", "image_generation", "js_repl", "multi_agent"):
            flags.pop(feature)
    flags.update(shell_tool=terminal != "off", prefer_mxc=os.name == "nt")
    options = {
        "sqlite_home": paths.codex.as_posix(),
        "log_dir": (paths.codex / "log").as_posix(),
        "cli_auth_credentials_store": "file",
        "notify": [],
        "web_search": "live" if native_tools else "disabled",
        "history.persistence": "none",
        **({} if native_tools else {"project_doc_max_bytes": 0}),
        "approval_policy": "never",
        "default_permissions": "spur",
        "permissions.spur.network.enabled": native_tools,
        "memories.generate_memories": False,
        "memories.use_memories": False,
        **({"model_reasoning_effort": effort} if effort else {}),
        "shell_environment_policy.exclude": ["*_PROXY", "CODEX_HOME"],
        **{"features." + k: v for k, v in flags.items()},
    }
    # A legacy sandbox_mode or thread.sandbox overrides this named policy. Never mix them.
    filesystem = {
        ":root": "deny",
        ":minimal": "read",
        ":workspace_roots": "write" if native_tools else "read",
    }
    if native_tools:
        for install in python_env.native_binaries(paths, env):
            filesystem[install.as_posix()] = "read"
    if python:
        filesystem[python.parent.as_posix()] = "read"
    if terminal == "write":
        filesystem[directory(cwd, "outputs").as_posix()] = "write"
    policy = ", ".join(
        f"{json.dumps(k, ensure_ascii=False)}={json.dumps(v)}" for k, v in filesystem.items()
    )
    args = ["codex", "app-server", "--stdio", "-c", "permissions.spur.filesystem={ " + policy + " }"]
    for key, value in options.items():
        args.extend(["-c", f"{key}={json.dumps(value, ensure_ascii=False)}"])
    return args, env, flags


def initialize(rpc: Connection, paths: Paths):
    init = rpc.call(
        "initialize",
        {
            "clientInfo": {"name": "spur_v2", "title": "Spur", "version": __version__},
            "capabilities": {"experimentalApi": True},
        },
    )
    require(
        init.get("codexHome") and Path(init["codexHome"]).resolve() == paths.codex.resolve(),
        "Codex 返回的记录目录与专用目录不一致，未创建对话。",
    )
    rpc.notify("initialized")
    account = rpc.call("account/read", {"refreshToken": False}).get("account") or {}
    if account.get("type") != "chatgpt" or not account.get("email"):
        raise ConnectionIssue("login", NO_LOGIN)
    return digest(
        encode([str(paths.codex.resolve()), account["email"], account.get("workspaceName")]).encode()
    )


def models(rpc):
    data = rpc.call("model/list", {"limit": 100})
    options = []
    # If Spur's preferred model is absent, keep the account default ahead of the rest.
    for m in sorted(data["data"], key=lambda item: not item.get("isDefault")):
        if m.get("hidden"):
            continue
        option = model_option("codex", m["id"], m.get("displayName") or m["id"])
        levels = [e["reasoningEffort"] for e in m.get("supportedReasoningEfforts", [])]
        option["efforts"] = levels
        preferred = m.get("defaultReasoningEffort")
        option["effort"] = preferred if preferred in levels else next(iter(levels), None)
        options.append(option)
    return options


def verify_policy(result, folder: Path, terminal: str):
    policy = result["sandbox"]
    require(
        result.get("activePermissionProfile") == {"id": "spur", "extends": None}
        and result["approvalPolicy"] == "never"
        and bool(policy.get("networkAccess")) == (terminal == "native")
        and result["modelProvider"] == "openai"
        and Path(result["cwd"]).resolve() == folder
        and all(
            terminal == "native"
            and isinstance(path, str)
            and Path(path).resolve().is_relative_to(folder)
            for path in result.get("instructionSources") or ()
        ),
        "Codex 实际目录、服务或权限与成员设置不符。",
    )
    if terminal in ("native", "write"):
        extra = [] if terminal == "native" else [folder / "outputs"]
        require(
            policy["type"] == "workspaceWrite"
            and policy.get("excludeTmpdirEnvVar")
            and policy.get("excludeSlashTmp")
            and [Path(p).resolve() for p in policy.get("writableRoots", [])] == extra,
            "Codex 返回的可写目录与本轮授权不一致。",
        )
    else:
        require(policy["type"] == "readOnly", "Codex 未应用只读限制。")


def check_windows(rpc, folder: Path, writable: bool):
    """Exercise only synthetic files, without creating any thread or model turn."""
    marker = secrets.token_hex(16)
    (folder / "inside.txt").write_text(marker, "utf-8")
    (folder.parent / "outside.txt").write_text("synthetic", "utf-8")
    target = directory(folder, "outputs") / "probe.txt"

    def check(code):
        script = "try { " + code + "; exit 0 } catch { exit 9 }"
        response = rpc.call(
            "command/exec",
            {
                "command": ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                "cwd": str(folder),
                "timeoutMs": 15000,
                "outputBytesCap": 1024,
            },
        )
        return response["exitCode"], response.get("stdout", "").strip()

    require(
        check("[IO.File]::ReadAllText((Join-Path $pwd 'inside.txt'))") == (0, marker),
        "终端无法读取本工作区。请检查 Windows 沙箱。",
    )
    require(
        check("[IO.File]::ReadAllText((Join-Path $pwd '../outside.txt'))")[0] == 9,
        "终端没有拒绝相邻工作区读取。",
    )
    require(
        check("[IO.File]::WriteAllText((Join-Path $pwd 'root.txt'),'test')")[0] == 9
        and not (folder / "root.txt").exists(),
        "终端没有保护工作区根目录。",
    )
    write = check("[IO.File]::WriteAllText((Join-Path $pwd 'outputs/probe.txt'),'test')")
    require(
        write[0] == (0 if writable else 9) and target.exists() == writable,
        "终端实际写入权限与设置不符。",
    )
    if writable:
        require(target.read_bytes() == b"test", "终端未能交回测试文件。")


def inspect(paths: Paths, *, on_models=None):
    executable("codex")
    env = profile_env(paths)
    data = {"version": version("codex", paths.root, env), "terminal": [], "models": [], "error": ""}
    with tempfile.TemporaryDirectory(dir=paths.root, prefix="check-codex-") as base:
        for mode in ("read", "write"):
            folder = directory(Path(base), mode)
            try:
                args, env, _ = command(paths, folder, mode)
                with Connection(args, folder, env=env, timeout=70) as rpc:
                    initialize(rpc, paths)
                    if not data["models"]:
                        data.update(catalog(models(rpc)))
                        if on_models:
                            on_models({**data, "terminal": []})
                    require(os.name == "nt", "终端自检当前只支持 Windows。")
                    check_windows(rpc, folder, mode == "write")
                data["terminal"].append(mode)
            except (Problem, OSError, TimeoutError) as exc:
                if not data["models"] or isinstance(exc, ConnectionIssue):
                    raise
                data["terminal_error"] = str(exc) if isinstance(exc, Problem) else "终端自检未完成。"
                break
        data["python"] = False
        if "write" in data["terminal"]:
            try:
                exe = python_env.prepare(paths)
                folder = directory(Path(base), "python")
                args, env, _ = command(paths, folder, "write", exe)
                with Connection(args, folder, env=env, timeout=70) as rpc:
                    initialize(rpc, paths)
                    check_windows(rpc, folder, True)
                    python_env.probe(rpc, folder, exe)
                data["python"] = True
            except (Problem, OSError, TimeoutError) as exc:
                data["python_error"] = (
                    str(exc) if isinstance(exc, Problem) else "Python 实验环境自检失败。"
                )
    return data


def open_thread(job: Job, rpc: Connection, folder: Path, flags, effort):
    identity = initialize(rpc, job.paths)
    require(not job.identity or job.identity == identity, "专用登录已改变，不能接续原会话。")
    selected = next((m for m in models(rpc) if m["id"] == job.member["model"]), None)
    require(selected, "配置的模型不可用，请更换成员模型。")
    require(
        not selected["efforts"] or effort in selected["efforts"],
        "模型支持的推理强度已变化，请重新检查连接。",
    )
    visible = rpc.call("skills/list", {"cwds": [str(folder)], "forceReload": True})["data"][0]["skills"]
    allowed = resources.native_skills(job)
    enabled = {p for p, key in resources.skill_files(folder, job.member).items() if key in allowed}
    discovered = {Path(skill["path"]) for skill in visible if skill["enabled"]}
    require(set(enabled) <= discovered, "Codex 未发现全部获准技能，已停止投递。")
    disabled = [
        {"path": skill["path"], "enabled": False}
        for skill in visible
        if Path(skill["path"]) not in enabled
    ]
    # Only individually authorized operations may write to either workspace.
    # Never expand the terminal policy or approve a server-wide category.
    grants = {
        key: {"approval_mode": "approve"}
        for key in (
            "write_output",
            "run_python",
            "replay_python",
            "record_finding",
            "write_room_file",
            "edit_room_file",
        )
        if key in job.tools
    }
    if job.paths.desktop:
        grants.update(
            {key: {"approval_mode": "approve"} for key in job.tools if key.startswith("export_")}
        )
    from . import mcp_servers

    servers = mcp_servers.for_codex(job)
    if job.tools:
        servers["spur"] = {**mcp(job), "required": True, "enabled_tools": job.tools, "tools": grants}
    params = {
        "cwd": str(folder),
        "approvalPolicy": "never",
        "developerInstructions": instructions(job.member, job.team),
        "model": job.member["model"],
        "config": {
            "mcp_servers": servers,
            "features": flags,
            "skills": {"config": disabled},
            **({"model_reasoning_effort": effort} if effort else {}),
        },
    }
    method = "thread/resume" if job.native else "thread/start"
    if job.native:
        params.update(threadId=job.native, excludeTurns=True)
    result = rpc.call(method, params)
    sid = result["thread"]["id"]
    verify_policy(result, folder, "native" if job.native_tools else job.member["terminal"])
    require(not job.native or job.native == sid, "恢复的 Codex 会话不符。")
    listing = rpc.call("mcpServerStatus/list", {"threadId": sid})
    tools = {entry["name"]: sorted(entry["tools"]) for entry in listing["data"] if entry["tools"]}
    require(
        not listing.get("nextCursor")
        and tools == {name: sorted(server["enabled_tools"]) for name, server in servers.items()},
        "Codex 工作区的工具清单不符，请检查专用连接。",
    )
    job.connected(sid, identity, result["model"], method, result.get("reasoningEffort"))
    job.note(
        "policy",
        "已核对专用目录、模型和获准工具",
        "原生终端 · 联网搜索 · 工作目录可写"
        if job.native_tools
        else {"off": "终端关闭", "read": "终端只读", "write": "仅 outputs 可写"}[job.member["terminal"]],
    )
    return sid, params["developerInstructions"]


def run(job: Job, folder: Path, records: list):
    cancel = Cancellation(job)
    replies, pending = [], []

    def receive(method, params):
        if method.endswith("/requestApproval"):
            job.note("denied", "已拒绝额外权限", method)
            if method == "item/permissions/requestApproval":
                return {"permissions": {}, "scope": "turn"}
            return {"decision": "decline"}
        if not job.sent or params.get("threadId") != job.native:
            return
        if cancel.turn and params.get("turnId") and params["turnId"] != cancel.turn:
            return
        if method == "thread/tokenUsage/updated":
            job.usage = (params.get("tokenUsage") or {}).get("total")
        if method == "error" and params.get("willRetry"):
            job.note("warning", "Codex 正在重连模型服务", "由运行时重连，Spur 没有另发消息。")
        if method == "item/agentMessage/delta":
            pending.append(params.get("delta", ""))
            job.progress("".join(pending))
        if method not in ("item/started", "item/completed"):
            return
        item = params["item"]
        kind, done = item["type"], method == "item/completed"
        if kind == "agentMessage" and done:
            pending.clear()
            if item.get("phase") == "commentary":
                job.note("progress", "成员进展", item["text"])
            else:
                replies.append(item["text"])
        if kind == "commandExecution":
            if not done:
                job.note("command", "运行命令", item.get("command", ""))
            else:
                code = item.get("exitCode")
                status = f"退出码 {code}" if code is not None else item.get("status", "未确认")
                job.note("output", "命令回执 · " + status, item.get("aggregatedOutput") or "")
        if kind == "webSearch" and done:
            job.note("web", "Codex 网页搜索", item.get("query") or "")
        if kind == "fileChange" and done:
            job.note(
                "change",
                "文件操作 · " + item.get("status", "未确认"),
                "\n".join(c["path"] + "\n" + (c.get("diff") or "") for c in item.get("changes", [])),
            )
        if kind == "mcpToolCall" and done and item.get("status") == "failed":
            job.note(
                "warning",
                "Spur 工具没有完成调用",
                item.get("tool", "") if item.get("tool") in job.tools else "",
            )

    effort = job.requested_effort
    if not job.native_tools and not effort:
        effort = EFFORT if job.member["model"] == DEFAULT_MODELS["codex"] else "low"
    args, env, flags = command(
        job.paths,
        folder,
        "native" if job.native_tools else job.member["terminal"],
        Path(job.python) if job.python and job.member["terminal"] == "write" else None,
        effort=effort,
    )
    with Connection(args, folder, receive, env=env, timeout=TIMEOUT, on_tick=cancel) as rpc:
        sid, role = open_thread(job, rpc, folder, flags, effort)
        request = {
            "threadId": sid,
            "model": job.member["model"],
            **({"effort": effort} if effort else {}),
            "input": [{"type": "text", "text": prompt(job, records)}],
        }
        job.sending(role=role, prompt=request["input"][0]["text"])
        turn = rpc.call("turn/start", request)["turn"]
        cancel.turn = turn["id"]
        job.accepted(cancel.turn)
        final = rpc.wait_for(
            lambda m: (
                m.get("method") == "turn/completed"
                and m["params"]["threadId"] == sid
                and m["params"]["turn"]["id"] == cancel.turn
            )
        )["params"]["turn"]
    return outcome(final, "\n\n".join(replies))


def outcome(turn, text):
    if turn["status"] == "interrupted":
        return {"status": "cancelled", "error": "Codex 已中断本轮工作。"}
    if turn["status"] == "completed" and text.strip():
        return {"status": "done", "answer": text.strip()}
    error = str((turn.get("error") or {}).get("message", "")).lower()
    if any(s in error for s in ("timeout", "timed out", "stream disconnect", "network")):
        return {
            "status": "failed",
            "error": "Codex 连接模型服务超时。请先核对工作记录，再决定是否重新提问。",
        }
    return {"status": "failed", "error": "Codex 未交回完整答复，请展开工作记录核对。"}


def receipt(paths: Paths, previous: dict):
    """Read only the specific persisted turn, never start or resume a thread to reconcile."""
    folder = workspace(paths, previous["session_id"])
    expected = Path(previous["shared_cwd"]) if previous.get("shared_cwd") else folder
    args, env, _ = command(paths, folder, "off")
    with Connection(args, folder, env=env) as rpc:
        require(initialize(rpc, paths) == previous["identity"], "专用登录已改变，不能读取原会话。")
        thread = rpc.call("thread/read", {"threadId": previous["native_id"], "includeTurns": True})[
            "thread"
        ]
        require(
            thread["id"] == previous["native_id"] and Path(thread["cwd"]).resolve() == expected,
            "原会话与本次工作不符。",
        )
        turn = next((item for item in thread["turns"] if item["id"] == previous["native_turn"]), None)
        require(
            turn and turn["status"] in ("completed", "failed", "interrupted"),
            "原会话还没有可确认的回执。",
        )
        answer = "\n\n".join(
            i["text"]
            for i in turn["items"]
            if i["type"] == "agentMessage" and i.get("phase") != "commentary"
        )
        return outcome(turn, answer)
