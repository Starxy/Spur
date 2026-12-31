"""Antigravity ACP. No browser filesystem capability or blanket permission replies."""

import os
import re
import tempfile
from pathlib import Path

from . import __version__, mcp_servers, resources
from .config import DEFAULT_MODELS, EFFORT, Paths, model_option
from .db import Problem, transaction
from .jobs import TIMEOUT, Job
from .materials import digest
from .native import (
    Cancellation,
    catalog,
    instructions,
    login_status,
    mcp,
    prompt,
    require,
)
from .wire import Connection, ConnectionIssue, environment
from .workspace import directory, regular

AGENT = "spur-researcher"
NO_LOGIN = "请登录本机的 Antigravity。"


class UnsupportedEffort(Problem):
    pass


def profile_env(profile: Path):
    # The CLI needs the Windows login of the current OS user. Redirect its application
    # data and caches in the child only. Never copy credentials or open the desktop app.
    personal = (Path.home() / ".gemini").resolve()
    require(
        profile == profile.resolve()
        and not profile.is_relative_to(personal)
        and not personal.is_relative_to(profile),
        "Antigravity 必须使用独立目录，不能经过链接。",
    )
    # ACP writes deep transcript paths. Keep the ordinary identity and
    # command-line path, but inspect every file using Windows long paths.
    scan = profile
    if os.name == "nt" and not str(profile).startswith("\\\\?\\"):
        absolute = str(profile)
        scan = Path("\\\\?\\" + ("UNC\\" + absolute[2:] if absolute.startswith("\\\\") else absolute))
    for root, folders, files in os.walk(scan, onerror=_raise_io):
        for name in folders + files:
            item = Path(root) / name
            require(
                not item.is_symlink()
                and not item.is_junction()
                and (item.is_dir() or item.stat().st_nlink == 1),
                "Antigravity 专用目录不能链接到其他文件。",
            )
    home = directory(profile.parent, "agy-home")
    temp = str(directory(home, "Temp"))
    return {
        **environment(),
        "HOME": str(home),
        "TEMP": temp,
        "TMP": temp,
        "TMPDIR": temp,
        "APPDATA": str(directory(home, "AppData", "Roaming")),
        "LOCALAPPDATA": str(directory(home, "AppData", "Local")),
    }


def _raise_io(exc):
    raise exc


def verify_session(profile: Path, sid: str):
    require(
        isinstance(sid, str)
        and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", sid)
        and regular(profile / "antigravity-cli" / "conversations" / (sid + ".db")),
        "未能在独立目录核对 Antigravity 会话，已停止发送。",
    )


def command(profile: Path):
    return [
        "agy",
        "acp",
        "--process-per-session",
        "--disable-telemetry",
        "--include-default-customizations=false",
        "--gemini-dir",
        str(profile),
    ]


def initialize(rpc):
    info = rpc.call(
        "initialize",
        {
            "protocolVersion": 1,
            "clientCapabilities": {},
            "clientInfo": {"name": "spur", "version": __version__},
        },
    )
    require(info["protocolVersion"] == 1, "此 Antigravity 版本不支持 ACP 1。")
    return info


def config(result):
    options = {x["id"]: x for x in result.get("configOptions", [])}
    require(
        options.get("mode", {}).get("currentValue") in ("default", "auto"),
        "Antigravity 实际权限模式不符。",
    )
    require("model" in options, "无法核对实际模型，请检查 Antigravity 版本。")
    return options


def ready_config(rpc, sid, result):
    # A cold ACP worker can return the mode before its model list is ready.
    # Re-read the current settings once, before the durable send boundary.
    options = {o["id"]: o for o in result.get("configOptions", [])}
    mode = options.get("mode", {}).get("currentValue")
    if mode in ("default", "auto") and not options.get("model", {}).get("options"):
        return rpc.call(
            "session/set_config_option", {"sessionId": sid, "configId": "mode", "value": mode}
        )
    return result


def select_model(rpc, sid, result, chosen, effort=None, *, fallback=True):
    def select(key, value):
        return config(
            rpc.call(
                "session/set_config_option",
                {
                    "sessionId": sid,
                    "configId": key,
                    "value": value,
                },
            )
        )

    settings = config(result)
    model = settings["model"]
    require(any(o["value"] == chosen for o in model["options"]), "成员模型不在可选清单，请调整设置。")
    if model["currentValue"] != chosen:
        settings = select("model", chosen)
    if fallback and not effort and chosen == DEFAULT_MODELS["agy"]:
        effort = EFFORT
    if effort:
        level = settings.get("thought_level", {})
        if not any(o["value"] == effort for o in level.get("options", [])):
            raise UnsupportedEffort(f"此模型未提供 {effort} 推理强度。")
        if level.get("currentValue") != effort:
            settings = select("thought_level", effort)
        require(
            settings.get("thought_level", {}).get("currentValue") == effort,
            f"Antigravity 未确认 {effort} 推理强度，已停止发送。",
        )
    require(settings["model"]["currentValue"] == chosen, "Antigravity 返回的实际模型与成员设置不符。")
    return chosen, settings.get("thought_level", {}).get("currentValue")


def inspect(paths: Paths):
    # Old CLI versions may not support --status. In that case let ACP decide.
    if login_status("agy", paths.root) is False:
        raise ConnectionIssue("login", NO_LOGIN)
    # ACP only advertises the model options on a session. The probe has its own
    # temporary profile, no sources, no MCP service and never receives a prompt.
    with tempfile.TemporaryDirectory(dir=paths.root, prefix="check-agy-") as tmp:
        folder = directory(Path(tmp), "workspace")
        profile = directory(Path(tmp), "profile")
        with Connection(command(profile), folder, env=profile_env(profile)) as rpc:
            info = initialize(rpc)
            result = rpc.call("session/new", {"cwd": str(folder), "mcpServers": []})
            verify_session(profile, result["sessionId"])
            settings = config(ready_config(rpc, result["sessionId"], result))
            model = settings["model"]
            options = []
            # ACP only reports thinking levels for the active model. This is
            # a throwaway session; no prompt or user session is touched.
            for entry in model["options"]:
                key = entry["value"]
                if settings["model"]["currentValue"] != key:
                    try:
                        settings = config(
                            rpc.call(
                                "session/set_config_option",
                                {
                                    "sessionId": result["sessionId"],
                                    "configId": "model",
                                    "value": key,
                                },
                            )
                        )
                    except Problem:
                        continue
                if settings["model"]["currentValue"] != key:
                    continue
                option = model_option("agy", key, entry.get("name") or key)
                level = settings.get("thought_level", {})
                option["efforts"] = [o["value"] for o in level.get("options", [])]
                current = level.get("currentValue")
                option["effort"] = current if current in option["efforts"] else None
                options.append(option)
            available = catalog(options, model.get("currentValue"))
            return {
                "version": info.get("agentInfo", {}).get("version", "ACP 1"),
                **available,
                "terminal": [],
                "error": "",
            }


def permission(params, sid, tools=("read_material",), servers=()):
    call = params.get("toolCall", {})
    raw = call.get("rawInput")
    allowed = (
        bool(sid)
        and params.get("sessionId") == sid
        and call.get("name") == "call_mcp_tool"
        and isinstance(raw, dict)
        and raw == call.get("args")
        and (
            (raw.get("ServerName") == "spur" and raw.get("ToolName") in tools)
            or any(
                raw.get("ServerName") == s["id"]
                and raw.get("ToolName") in [t["name"] for t in s["tools"]]
                for s in servers
            )
        )
    )
    choice = "allow_once" if allowed else "reject_once"
    option = next((o for o in params.get("options", []) if o.get("kind") == choice), None)
    if not option:
        return False, {"outcome": {"outcome": "cancelled"}}
    return allowed, {"outcome": {"outcome": "selected", "optionId": option["optionId"]}}


def record_guide(properties):
    # ACP sees a short argument list. Keep optional records and their allowed
    # status values in sync with the same schema as the full MCP client.
    claim = properties["claims"]["items"]
    records = {
        "hypotheses": properties["hypotheses"]["items"],
        "claims": claim,
        "basis": claim["properties"]["basis"]["items"],
    }
    hints = []
    for name, model in records.items():
        fields = []
        for key, spec in model["properties"].items():
            label = key + ("[]" if spec.get("type") == "array" else "")
            if key not in model["required"]:
                label += "?"
            if spec.get("enum"):
                label += "(" + "/".join(spec["enum"]) + ")"
            fields.append(label)
        hints.append(name + "[] 含 " + ", ".join(fields))
    return "可选记录的嵌套字段：" + "。".join(hints)


def tool_guide(job: Job):
    # The ACP client may suggest reading generated JSON files via absolute
    # paths. One transcribed character can point to a different profile. Give
    # the member the actual parameter names without granting filesystem access.
    from . import work_tools
    from .bridge import READER

    specs = []
    records = None
    review = bool(job.team and job.team["data"].get("claim_review"))
    with transaction(job.path, write=False) as db:
        for name in job.tools:
            schema = (
                READER if name == READER["name"] else work_tools.describe(db, name, claim_review=review)
            )
            parameters = schema["inputSchema"]
            properties = parameters.get("properties", {})
            if not records and name in ("submit_result", "submit_report", "reply_message"):
                records = record_guide(properties)
            fields = [key if key in parameters.get("required", ()) else key + "?" for key in properties]
            if name == "read_skill" and not any("package" in s for s in job.skills):
                fields = ["id"]
            specs.append(name + "(" + ", ".join(fields) + ")")
    if records:
        specs.append(records)
    return (
        "以下已列出本轮授权的全部 Spur 工具参数（? 表示可选）。直接使用 call_mcp_tool，"
        "ServerName 为 spur，ToolName 按下列名称填写，Arguments 传参数对象。"
        "无需读取工具定义文件，勿抄写配置目录路径。\n" + "、".join(specs) + "\n"
    )


def agent_name(job: Job):
    revision = job.member.get("revision", 1)
    return AGENT if revision == 1 else f"{AGENT}-v{revision}"


def prepare_role(job: Job, folder: Path):
    agent = agent_name(job)
    role_file = directory(folder, ".agents", "agents") / (agent + ".md")
    skills = "".join(f"  - ../skills/{name}\n" for name in resources.native_skills(job))
    skill_section = "skills:\n" + skills if skills else ""
    header = (
        f"---\nname: {agent}\ndescription: Spur research member\nmainAgent: true\n"
        "subagent: false\nexcludeDefaultComponents: false\ntools: [read_file]\n"
        f"commandExecutionPolicy: off\n{skill_section}---\n"
    )
    role = header + instructions(job.member, job.team) + "\n"
    if role_file.exists():
        require(regular(role_file), "角色文件已变化，请重新开始会话。")
        require(role_file.read_text("utf-8") == role, "角色文件已变化，请重新开始会话。")
    else:
        with role_file.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(role)
    return role


def quota_failure(answer):
    # ACP 1.6.4 can return a service notice as the entire assistant message
    # with stopReason=end_turn, even after successful tool calls.
    notice = re.fullmatch(
        r"⚠\ufe0f? Individual quota reached\. Please upgrade your subscription to increase your limits\."
        r"(?: Resets in ((?:[0-9]{1,4}[dhms]){1,4})\.)?",
        answer,
    )
    if notice:
        wait = f"收到提示时预计还需等待 {notice[1]}。" if notice[1] else ""
        return {"status": "failed", "error": "Antigravity 可用额度已用完。" + wait, "answer": ""}


def run(job: Job, folder: Path, records: list):
    require(job.native_tools or job.member["terminal"] == "off", "独立沙箱不开放 Antigravity 终端。")
    role = instructions(job.member, job.team) if job.native_tools else prepare_role(job, folder)
    profile = directory(
        job.paths.root, "work", job.session, "agy-native" if job.native_tools else "agy-profile"
    )
    identity = digest(str(profile).encode())
    require(not job.identity or job.identity == identity, "Antigravity 配置目录已变化。")
    chunks = []
    accepting = False

    def receive(method, params):
        if method == "session/request_permission":
            allowed, result = permission(
                params, job.native if accepting and not job.stopping() else None, job.tools, job.servers
            )
            if not allowed:
                job.note("denied", "已拒绝额外权限")
            return result
        if not accepting or method != "session/update" or params.get("sessionId") != job.native:
            return
        update = params["update"]
        if update["sessionUpdate"] == "agent_message_chunk":
            chunks.append(update["content"].get("text", ""))
            job.progress("".join(chunks))
        if update["sessionUpdate"] == "tool_call":
            label = {
                "run_command": "运行命令",
                "search_web": "网页搜索",
                "read_file": "读取文件",
                "write_file": "写入文件",
                "replace_file_content": "编辑文件",
            }.get(update.get("name"))
            job.note("tool", label or "成员正在使用工具", str(update.get("title") or "")[:600])
        if update["sessionUpdate"] == "tool_call_update" and update.get("status") in (
            "completed",
            "failed",
        ):
            job.note(
                "tool_result",
                str(update.get("name") or "工具")
                + (" · 完成" if update["status"] == "completed" else " · 失败"),
                str(update.get("title") or "")[:600],
            )

    args = command(profile) + (["--sandbox"] if job.native_tools else ["--agent", agent_name(job)])
    env = profile_env(profile)
    if job.native_tools:
        from . import python_env

        python_env.native_binaries(job.paths, env)
    if job.native:
        verify_session(profile, job.native)
    with Connection(args, folder, receive, timeout=TIMEOUT, env=env, on_tick=Cancellation(job)) as rpc:
        info = initialize(rpc)
        caps = info["agentCapabilities"]
        job.version = info.get("agentInfo", {}).get("version") or job.version
        servers = mcp_servers.for_acp(job)
        if job.tools:
            server = mcp(job)
            variables = [{"name": k, "value": v} for k, v in server.pop("env").items()]
            servers.append({**server, "name": "spur", "env": variables})
        params = {"cwd": str(folder), "mcpServers": servers}
        method = "session/new"
        if job.native:
            if "resume" in caps.get("sessionCapabilities", {}):
                method = "session/resume"
            else:
                require(caps.get("loadSession"), "Antigravity 无法继续这段会话。")
                method = "session/load"
            params["sessionId"] = job.native
        result = rpc.call(method, params)
        sid = result.get("sessionId", job.native)
        require(sid and (not job.native or job.native == sid), "Antigravity 恢复了不同的会话。")
        verify_session(profile, sid)
        result = ready_config(rpc, sid, result)
        mode = "auto" if job.native_tools else "default"
        if config(result)["mode"]["currentValue"] != mode:
            result = rpc.call(
                "session/set_config_option", {"sessionId": sid, "configId": "mode", "value": mode}
            )
        require(config(result)["mode"]["currentValue"] == mode, "Antigravity 未启用所选权限模式。")
        model, effort = select_model(
            rpc, sid, result, job.member["model"], job.requested_effort, fallback=not job.native_tools
        )
        job.connected(sid, identity, model, method, effort)
        job.note(
            "policy",
            "已核对 ACP 模型与权限模式",
            "原生工具 · 终端沙箱 · 自动审批" if job.native_tools else "仅放行已授权的 Spur 请求。",
        )
        text = prompt(job, records)
        if job.native_tools:
            if method == "session/new":
                text = role + "\n\n" + text
        elif job.tools:
            text = tool_guide(job) + text
        request = {"sessionId": sid, "prompt": [{"type": "text", "text": text}]}
        job.sending(role=role, prompt=text)
        job.accepted(str(rpc.number + 1))
        accepting = True
        final = rpc.call("session/prompt", request)
        job.usage = final.get("usage")
        accepting = False
    if final.get("stopReason") == "cancelled":
        return {"status": "cancelled", "error": "Antigravity 已中断本轮工作。"}
    answer = "".join(chunks).strip()
    if failure := quota_failure(answer):
        return failure
    if answer.startswith("⚠ failed to construct executor"):
        return {
            "status": "failed",
            "error": "Antigravity 无法加载本成员的工具，请检查软件版本。",
            "answer": "",
        }
    if final.get("stopReason") == "end_turn" and answer:
        return {"status": "done", "answer": answer}
    return {"status": "failed", "error": "Antigravity 未返回完整答复，请展开工作记录核对。"}
