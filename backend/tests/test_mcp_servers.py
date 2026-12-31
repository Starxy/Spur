"""Native MCP services never become individual Spur bridge tools."""

import json
import sys
from dataclasses import replace

import pytest
from pydantic import ValidationError

from spur import bridge, jobs, mcp_servers, service
from spur.db import Problem, new_id
from spur.mcp_servers import Server
from spur.models import Chat, Member, Message

from .mcp_fixture import local_mcp
from .test_turn_engines import finish


def queue(paths, grants):
    path = paths.database
    member = service.save_member(
        path, Member(name="Chen", role="数据", runtime="codex", model="test", tools=grants)
    )
    chat = service.create_chat(path, Chat(member_id=member["id"]))["id"]
    return chat


def take(paths, chat, native=True):
    service.send(
        paths.database, chat, Message(id=new_id(), revision=1, body="hello", native_tools=native)
    )
    return jobs.claim(paths)


@pytest.mark.parametrize("stream", [True, False])
def test_http_service_discovery_assignment_and_disable(paths, stream):
    with local_mcp() as (port, state):
        state["stream"] = stream
        form = Server(label="Data", url=f"http://127.0.0.1:{port}/mcp")
        item = mcp_servers.register(paths, form)
        key = item["id"]
        assert item["enabled"] and [t["name"] for t in item["tools"]] == ["trial_rule", "write_rule"]
        assert not state["calls"]
        assert mcp_servers.refresh(paths, key)["label"] == "Data"
        assert service.overview(paths.database)["servers"][0]["id"] == key
        assert all(t["id"] != key for t in service.overview(paths.database)["tools"])
        chat = queue(paths, [key])
        job = take(paths, chat)
        assert job.servers[0]["id"] == key and job.tools == []
        assert not bridge.handle(job.path, job.ticket, "tools/list", {})["tools"]
        assert mcp_servers.for_codex(job)[key]["url"] == form.url
        assert mcp_servers.for_acp(job) == [
            {"type": "http", "name": key, "url": form.url, "headers": []}
        ]
        finish(job)
        with pytest.raises(Problem, match="分配"):
            mcp_servers.remove(paths, key)
        mcp_servers.enable(paths, key, False)
        job = take(paths, chat)
        assert not job.servers
        finish(job)
        mcp_servers.enable(paths, key, True)
        job = take(paths, chat, False)
        assert not job.servers and key not in job.tools


def test_desktop_stdio_is_direct_and_never_runs_on_web(paths, tmp_path):
    script = tmp_path / "my server.py"
    script.write_text(
        """
import sys,json
for line in sys.stdin:
    msg=json.loads(line)
    if msg["method"]=="initialize":
        result={"protocolVersion":"2025-06-18","capabilities":{"tools":{}}}
    elif msg["method"]=="tools/list":
        result={"tools":[{"name":"lookup","inputSchema":{"type":"object"}}]}
        if not msg["params"].get("cursor"):
            result={"tools":[{"name":"first_page","inputSchema":{"type":"object"}}],"nextCursor":"next"}
    else:
        continue
    print(json.dumps({"jsonrpc":"2.0","id":msg["id"],"result":result}),flush=True)
""",
        encoding="utf-8",
    )
    form = Server(label="Local", command=sys.executable, args=["-u", str(script)])
    with pytest.raises(Problem, match="桌面版"):
        mcp_servers.register(paths, form)
    desktop = replace(paths, desktop=True)
    item = mcp_servers.register(desktop, form)
    assert [t["name"] for t in item["tools"]] == ["first_page", "lookup"]
    key = item["id"]
    assert "args" not in json.dumps(service.overview(paths.database)["servers"])
    with pytest.raises(Problem, match="桌面版"):
        mcp_servers.refresh(paths, key)
    chat = queue(desktop, [key])
    job = take(desktop, chat)
    assert mcp_servers.for_acp(job)[0]["args"] == form.args
    assert set(mcp_servers.for_codex(job)[key]["enabled_tools"]) == {"first_page", "lookup"}
    finish(job)
    assert take(paths, chat).servers == []


@pytest.mark.parametrize(
    "config",
    [
        {"url": "file:///data"},
        {"url": "http://remote.example/mcp"},
        {"url": "https://a:b@remote.example/mcp"},
        {"url": "https://remote.example/mcp?key=123"},
        {"url": "https://remote.example/mcp", "command": "python"},
        {"args": ["arg"]},
        {},
    ],
)
def test_server_input_does_not_accept_ambiguous_config_or_credentials(config):
    with pytest.raises(ValidationError):
        Server(label="Service", **config)


def test_unassigned_service_can_be_forgotten(paths):
    with local_mcp() as (port, _):
        item = mcp_servers.register(paths, Server(label="svc", url=f"http://127.0.0.1:{port}/mcp"))
        job = take(paths, queue(paths, []))
        assert not job.servers
        mcp_servers.remove(paths, item["id"])
        assert service.overview(paths.database)["servers"] == []
