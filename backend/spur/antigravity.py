"""Antigravity ACP. No browser filesystem capability or blanket permission replies."""

import os
import re
import tempfile
from pathlib import Path

from . import resources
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
    previous_instructions,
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
        "未能在独立目录核对 Antigravity 会话，已停止投递。",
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
            "clientInfo": {"name": "spur", "version": "0.1.0"},
        },
    )
    require(info["protocolVersion"] == 1, "此 Antigravity 版本不支持 ACP 1。")
    return info


def config(result):
    options = {x["id"]: x for x in result.get("configOptions", [])}
    require(options.get("mode", {}).get("currentValue") == "default", "Antigravity 实际权限模式不符。")
    require("model" in options, "无法核对实际模型，请检查 Antigravity 版本。")
    return options


def select_model(rpc, sid, result, chosen):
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
    if chosen == DEFAULT_MODELS["agy"]:
        level = settings.get("thought_level", {})
        if not any(o["value"] == EFFORT for o in level.get("options", [])):
            raise UnsupportedEffort("此模型未提供 high 推理强度。")
        if level.get("currentValue") != EFFORT:
            settings = select("thought_level", EFFORT)
        require(
            settings.get("thought_level", {}).get("currentValue") == EFFORT,
            "Antigravity 未确认 high 推理强度，已停止投递。",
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
            model = config(result)["model"]
            options = [
                model_option("agy", o["value"], o.get("name") or o["value"]) for o in model["options"]
            ]
            available = catalog(options, model.get("currentValue"))
            if available["suggested"] == DEFAULT_MODELS["agy"]:
                try:
                    select_model(rpc, result["sessionId"], result, available["suggested"])
                except UnsupportedEffort:
                    available = catalog(
                        [o for o in options if not o["default"]], model.get("currentValue")
                    )
            return {
                "version": info.get("agentInfo", {}).get("version", "ACP 1"),
                **available,
                "terminal": [],
                "error": "",
            }


def permission(params, sid, tools=("read_material",)):
    call = params.get("toolCall", {})
    raw = call.get("rawInput")
    allowed = (
        bool(sid)
        and params.get("sessionId") == sid
        and call.get("name") == "call_mcp_tool"
        and isinstance(raw, dict)
        and raw == call.get("args")
        and raw.get("ServerName") == "spur"
        and raw.get("ToolName") in tools
    )
    choice = "allow_once" if allowed else "reject_once"
    option = next((o for o in params.get("options", []) if o.get("kind") == choice), None)
    if not option:
        return False, {"outcome": {"outcome": "cancelled"}}
    return allowed, {"outcome": {"outcome": "selected", "optionId": option["optionId"]}}


def tool_guide(job: Job):
    # The ACP client may suggest reading generated JSON files via absolute
    # paths. One transcribed character can point to a different profile. Give
    # the member the actual parameter names without granting filesystem access.
    from . import work_tools
    from .bridge import READER

    specs = []
    with transaction(job.path, write=False) as db:
        for name in job.tools:
            schema = READER if name == READER["name"] else work_tools.describe(db, name)
            parameters = schema["inputSchema"]
            fields = [
                key if key in parameters.get("required", ()) else key + "?"
                for key in parameters.get("properties", {})
            ]
            if name == "read_skill" and not any("package" in s for s in job.skills):
                fields = ["id"]
            specs.append(name + "(" + ", ".join(fields) + ")")
    return (
        "以下已列出本轮授权的全部 Spur 工具参数（? 表示可选）。直接使用 call_mcp_tool，"
        "ServerName 为 spur，ToolName 按下列名称填写，Arguments 传参数对象。"
        "无需读取工具定义文件，勿抄写配置目录路径。\n" + "、".join(specs) + "\n"
    )


def prepare_role(job: Job, folder: Path):
    role_file = directory(folder, ".agents", "agents") / (AGENT + ".md")
    skills = "".join(
        f"  - ../skills/{resources.skill_name(key)}\n" for key in resources.native_skills(job)
    )
    skill_section = "skills:\n" + skills if skills else ""
    header = (
        f"---\nname: {AGENT}\ndescription: Spur research member\nmainAgent: true\n"
        "subagent: false\nexcludeDefaultComponents: false\ntools: [read_file]\n"
        f"commandExecutionPolicy: off\n{skill_section}---\n"
    )
    role = header + instructions(job.member, job.team) + "\n"
    if role_file.exists():
        require(regular(role_file), "角色文件已变化，请重新开始会话。")
        saved = role_file.read_text("utf-8")
        if saved != role:
            require(
                any(
                    saved == header + previous_instructions(job.member, job.team, legacy=legacy) + "\n"
                    for legacy in (False, True)
                ),
                "角色文件已变化，请重新开始会话。",
            )
            return saved
    else:
        with role_file.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(role)
    return role


def run(job: Job, folder: Path, records: list):
    require(job.member["terminal"] == "off", "Antigravity 不开放原生终端。")
    role = prepare_role(job, folder)
    profile = directory(folder.parent, "agy-profile")
    identity = digest(str(profile).encode())
    require(not job.identity or job.identity == identity, "Antigravity 配置目录已变化。")
    chunks = []
    accepting = False

    def receive(method, params):
        if method == "session/request_permission":
            allowed, result = permission(
                params, job.native if accepting and not job.stopping() else None, job.tools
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
            job.note("tool", "成员正在使用工具", str(update.get("title") or "")[:240])

    args = [*command(profile), "--agent", AGENT]
    env = profile_env(profile)
    if job.native:
        verify_session(profile, job.native)
    with Connection(args, folder, receive, timeout=TIMEOUT, env=env, on_tick=Cancellation(job)) as rpc:
        info = initialize(rpc)
        caps = info["agentCapabilities"]
        job.version = info.get("agentInfo", {}).get("version") or job.version
        server = mcp(job)
        env = [{"name": k, "value": v} for k, v in server.pop("env").items()]
        params = {"cwd": str(folder), "mcpServers": [{**server, "name": "spur", "env": env}]}
        method = "session/new"
        if job.native:
            if "resume" in caps.get("sessionCapabilities", {}):
                method = "session/resume"
            else:
                require(caps.get("loadSession"), "Antigravity 不支持接续此会话。")
                method = "session/load"
            params["sessionId"] = job.native
        result = rpc.call(method, params)
        sid = result.get("sessionId", job.native)
        require(sid and (not job.native or job.native == sid), "Antigravity 恢复了不同的会话。")
        verify_session(profile, sid)
        model, effort = select_model(rpc, sid, result, job.member["model"])
        job.connected(sid, identity, model, method, effort)
        job.note("policy", "已核对 ACP 模型与默认权限模式", "只允许当前授权的 Spur 工具。")
        text = tool_guide(job) + prompt(job, records)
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
    if answer.startswith("⚠ failed to construct executor"):
        return {
            "status": "failed",
            "error": "Antigravity 无法加载本成员的工具，请检查软件版本。",
            "answer": "",
        }
    if final.get("stopReason") == "end_turn" and answer:
        return {"status": "done", "answer": answer}
    return {"status": "failed", "error": "Antigravity 未交回完整答复，请展开工作记录核对。"}
