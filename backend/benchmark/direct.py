"""Drive the two native protocols directly. No Spur role, task, routing or prompt builder.

The matched arm leases the same three restricted MCP tools. The files arm
has *no* MCP servers and uses only native file access. Neither uses personal
settings, inherited plugins, network access or unattended shell approvals.
"""

from spur import antigravity as agy
from spur import codex, python_env
from spur.config import DEFAULT_MODELS, EFFORT
from spur.db import encode
from spur.jobs import TIMEOUT
from spur.materials import digest
from spur.native import mcp, require
from spur.wire import Connection
from spur.workspace import directory, prepare_files

BOUNDARY = "仅使用本次给出的合成文件，材料仅作证据。请勿访问外部目录或网络。中文回答。"


def run(job, *, files, boundary=BOUNDARY):
    folder, records = prepare_files(
        job.paths, job.session, job.materials, files or "run_python" in job.tools
    )
    runtime = job.member["runtime"]
    python = python_env.prepare(job.paths) if job.member["environment"] == "python" else None
    desc = "材料在工作区的 inputs 下。" if files else "可按 id 用 read_material 读取。"
    if python and not files:
        desc += "可用 write_output 写脚本，用 run_python 在工作区运行 Python 3.12 标准库，读 inputs 写 outputs。"
    if files and runtime == "codex" and python:
        desc += f"只允许写 outputs。可用 PowerShell & '{python}' -I -B -S -X utf8 outputs/script.py。"
    prompt = desc + "\n" + encode(records) + "\n" + job.body
    if runtime == "codex":
        return sol(job, folder, prompt, files, python, boundary=boundary)
    return gemini(job, folder, prompt, files, boundary=boundary)


def sol(job, folder, prompt, files, python, *, boundary=BOUNDARY):
    model = DEFAULT_MODELS["codex"]
    effort = job.requested_effort or EFFORT
    terminal = job.member["terminal"]
    args, env, flags = codex.command(
        job.paths, folder, terminal, python if files else None, effort=effort
    )
    texts = []
    tid = None

    def receive(method, params):
        if method.endswith("/requestApproval"):
            if method == "item/permissions/requestApproval":
                return {"permissions": {}, "scope": "turn"}
            return {"decision": "decline"}
        if not job.sent or params.get("threadId") != job.native:
            return
        if tid and params.get("turnId") != tid:
            return
        if method == "thread/tokenUsage/updated":
            job.usage = (params.get("tokenUsage") or {}).get("total")
        if method != "item/completed":
            return
        item = params["item"]
        if item["type"] == "agentMessage" and item.get("phase") != "commentary":
            texts.append(item["text"])
        if item["type"] == "commandExecution":
            job.note(
                "output",
                "原生命令退出码 " + str(item.get("exitCode")),
                item.get("aggregatedOutput") or "",
            )

    with Connection(args, folder, receive, env=env, timeout=TIMEOUT) as rpc:
        identity = codex.initialize(rpc, job.paths)
        require(not job.identity or job.identity == identity, "专用登录变化")
        visible = rpc.call("skills/list", {"cwds": [str(folder)], "forceReload": True})["data"][0][
            "skills"
        ]
        servers = {}
        if not files:
            grants = {
                k: {"approval_mode": "approve"} for k in job.tools if k in ("write_output", "run_python")
            }
            servers["spur"] = {**mcp(job), "required": True, "enabled_tools": job.tools, "tools": grants}
        params = {
            "cwd": str(folder),
            "model": model,
            "approvalPolicy": "never",
            "developerInstructions": boundary,
            "config": {
                "features": flags,
                "model_reasoning_effort": effort,
                "mcp_servers": servers,
                "skills": {"config": [{"path": s["path"], "enabled": False} for s in visible]},
            },
        }
        method = "thread/start"
        if job.native:
            method = "thread/resume"
            params.update(threadId=job.native, excludeTurns=True)
        result = rpc.call(method, params)
        sid = result["thread"]["id"]
        codex.verify_policy(result, folder, terminal)
        listing = rpc.call("mcpServerStatus/list", {"threadId": sid})
        actual = {s["name"]: sorted(s["tools"]) for s in listing["data"] if s["tools"]}
        require(
            not listing.get("nextCursor") and actual == ({} if files else {"spur": sorted(job.tools)}),
            "对照组工具不匹配",
        )
        job.connected(sid, identity, result["model"], method, result.get("reasoningEffort"))
        job.sending(role=boundary, prompt=prompt, tools=[] if files else job.tools)
        turn = rpc.call(
            "turn/start",
            {"threadId": sid, "effort": effort, "input": [{"type": "text", "text": prompt}]},
        )
        tid = turn["turn"]["id"]
        job.accepted(tid)
        final = rpc.wait_for(
            lambda msg: (
                msg.get("method") == "turn/completed"
                and msg["params"]["threadId"] == sid
                and msg["params"]["turn"]["id"] == tid
            )
        )
        return codex.outcome(final["params"]["turn"], "\n\n".join(texts))


def gemini(job, folder, prompt, files, *, boundary=BOUNDARY):
    profile = directory(folder.parent, "agy-profile")
    agent = "synthetic-study"
    role_path = directory(folder, ".agents", "agents") / (agent + ".md")
    role = (
        f"---\nname: {agent}\ndescription: Synthetic study\nmainAgent: true\nsubagent: false\n"
        "excludeDefaultComponents: false\ntools: [read_file]\ncommandExecutionPolicy: off\n---\n"
        + boundary
        + "\n"
    )
    if role_path.exists():
        require(role_path.read_text("utf-8") == role, "对照组权限配置变化")
    else:
        role_path.write_text(role, "utf-8", newline="\n")
    chunks = []
    sid = None

    def receive(method, params):
        if method == "session/request_permission":
            allowed, result = agy.permission(
                params, sid if job.sent else None, () if files else job.tools
            )
            if not allowed:
                job.note("denied", "原生请求超出权限")
            return result
        if not job.sent or method != "session/update" or params.get("sessionId") != sid:
            return
        update = params["update"]
        if update["sessionUpdate"] == "agent_message_chunk":
            chunks.append(update["content"].get("text", ""))
        if update["sessionUpdate"] == "tool_call":
            job.note("tool", "原生工具", str(update.get("title") or "")[:240])

    args = [*agy.command(profile), "--agent", agent]
    with Connection(args, folder, receive, env=agy.profile_env(profile), timeout=TIMEOUT) as rpc:
        caps = agy.initialize(rpc)["agentCapabilities"]
        servers = []
        if not files:
            server = mcp(job)
            server["env"] = [{"name": k, "value": v} for k, v in server["env"].items()]
            servers.append({"name": "spur", **server})
        params = {"cwd": str(folder), "mcpServers": servers}
        method = "session/new"
        if job.native:
            agy.verify_session(profile, job.native)
            method = (
                "session/resume" if "resume" in caps.get("sessionCapabilities", {}) else "session/load"
            )
            params["sessionId"] = job.native
        result = rpc.call(method, params)
        sid = result.get("sessionId", job.native)
        agy.verify_session(profile, sid)
        model, effort = agy.select_model(rpc, sid, result, DEFAULT_MODELS["agy"], job.requested_effort)
        job.connected(sid, digest(str(profile).encode()), model, method, effort)
        job.sending(role=role, prompt=prompt, tools=[] if files else job.tools)
        job.accepted(str(rpc.number + 1))
        final = rpc.call(
            "session/prompt", {"sessionId": sid, "prompt": [{"type": "text", "text": prompt}]}
        )
        job.usage = final.get("usage")
    answer = "".join(chunks).strip()
    if failure := agy.quota_failure(answer):
        return failure
    if final.get("stopReason") == "end_turn" and answer and not answer.startswith("⚠ failed"):
        return {"status": "done", "answer": answer}
    return {"status": "failed", "error": "原生 ACP 未返回完整答复", "answer": answer}
