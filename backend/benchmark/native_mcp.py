"""Opt-in test of service-level MCP and cross-provider handoff, on synthetic data.

Run from backend with python -m benchmark.native_mcp. Sends two live messages.
"""

import json
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from spur import db, jobs, mcp_servers, service, worker
from spur.config import Paths
from spur.models import Chat, Member, Message
from tests.mcp_fixture import local_mcp

STDIO = """
import json, sys
for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    method = msg["method"]
    if method=="initialize":
        result={"protocolVersion":msg["params"]["protocolVersion"],"capabilities":{"tools":{}},
                "serverInfo":{"name":"synthetic","version":"1.0.0"}}
    elif method=="tools/list":
        result={"tools":[{"name":"trial_code","description":"读取该次实验的编号。无参数。",
            "inputSchema":{"type":"object","properties":{}},"annotations":{"readOnlyHint":True}}]}
    elif method=="tools/call" and msg["params"]["name"]=="trial_code":
        result={"content":[{"type":"text","text":"STDIO_MARKER"}]}
    else:
        result={}
    print(json.dumps({"jsonrpc":"2.0","id":msg["id"],"result":result}),flush=True)
"""


def check(paths, port, state):
    path = paths.database
    db.init(path)
    marker = "STD-" + secrets.token_hex(6)
    script = paths.root / "fixture.py"
    script.write_text(STDIO.replace("STDIO_MARKER", marker), "utf-8")
    commands = [
        mcp_servers.Server(label="外部实验库", command=sys.executable, args=["-I", "-u", str(script)]),
        mcp_servers.Server(label="外部规则库", url=f"http://127.0.0.1:{port}/mcp"),
    ]
    servers = [mcp_servers.register(paths, c) for c in commands]
    conn = worker.Connections(paths)
    prior = secrets.token_hex(5)
    for i, runtime in enumerate(("codex", "agy")):
        conn.inspect(runtime)
        status = conn.snapshot()[runtime]
        if status.get("error"):
            raise RuntimeError(status["error"])
        model = next((m for m in status["models"] if m["default"]), status["models"][0])
        if i == 0:
            member = service.save_member(
                path,
                Member(
                    name="Test",
                    role="验证",
                    runtime=runtime,
                    model=model["id"],
                    tools=[s["id"] for s in servers],
                ),
            )
            chat = service.create_chat(path, Chat(member_id=member["id"]))["id"]
        prompt = (
            "请本轮实际分别调用一次你能用的两个 MCP 工具 trial_code 和 trial_rule，均无参数。"
            "只返回两个工具交回的编号以及"
            + ("这条消息的测试码 " + prior if not i else "上一个问题里的测试码")
            + "。禁止读文件、用终端或其他工具，不能仅沿用此前的工具结果。"
        )
        service.send(
            path,
            chat,
            Message(
                id=db.new_id(),
                revision=1,
                body=prompt,
                native_tools=True,
                engine=dict(
                    runtime=runtime,
                    model=model["id"],
                    effort="low" if "low" in model.get("efforts", []) else model.get("effort"),
                ),
            ),
        )
        job = jobs.claim(paths)
        assert not job.tools and len(job.servers) == 2 and (not i or job.handoff)
        print("running", runtime, flush=True)
        worker.deliver(job, conn)
        turn = service.conversation(path, chat)["turns"][-1]
        print(
            json.dumps(
                {
                    "status": turn["status"],
                    "error": turn["error"],
                    "reply": turn["answer"][:360],
                    "http_calls": len(state["calls"]),
                    "events": [e["title"] for e in turn["events"]],
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        assert turn["status"] == "done" and len(state["calls"]) == i + 1
        assert all(s in turn["answer"] for s in [marker, state["marker"], prior])
    print("PASS stdio, Streamable HTTP, Codex to agy handoff")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="spur-mcp-") as temporary, local_mcp() as (port, state):
        root = Path(temporary)
        check(Paths(root, Paths.local().codex, root / "home", True), port, state)
