"""An optional, local MCP provider follows the same permissions as built-in tools."""

import json

import pytest

from spur.research import extensions, toolbox

from .test_agent_loops import call, conclude, delegate, report, start_order
from .test_executor import receiver
from .test_inquiries import new_study, run_team, state, submit, team
from .test_research import desk, edit, snapshot

IMAGE = "sha256:" + "a" * 64
SPEC = {
    "name": "word_count", "title": "统计字数", "description": "返回文本中的字符个数。",
    "inputSchema": {"type": "object", "required": ["text"], "properties": {
        "text": {"type": "string", "maxLength": 100}
    }},
}


def test_stdio_protocol_and_fingerprint_are_specific_to_a_tool_and_frozen_image():
    outbound = []
    replies = iter([
        {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}},
        {"tools": [SPEC]}, {"content": [{"type": "text", "text": "2"}]},
    ])

    def exchange(message):
        outbound.append(message)
        if "id" in message:
            return {"id": message["id"], "jsonrpc": "2.0", "result": next(replies)}

    provider = extensions.register(IMAGE, SPEC)
    assert provider.id != extensions.register(IMAGE, SPEC | {"description": "含空格。"}).id
    assert provider.id != extensions.register("sha256:" + "b" * 64, SPEC).id
    assert extensions.session(exchange, provider, {"text": "午间"}) == "2"
    assert [m["method"] for m in outbound] == [
        "initialize", "notifications/initialized", "tools/list", "tools/call",
    ]
    assert outbound[-1]["params"] == {"name": "word_count", "arguments": {"text": "午间"}}


def test_rejects_mutable_images_remote_schemas_or_changed_tool_definitions():
    with pytest.raises(ValueError):
        extensions.register("some/image:latest", SPEC)
    with pytest.raises(ValueError):
        extensions.register(IMAGE, SPEC | {"inputSchema": {"$ref": "https://example.invalid/schema"}})
    tool = extensions.register(IMAGE, SPEC)
    for invalid in ({"text": 2}, {"text": "Q" * 101}, {"text": "Q", "executable": "run"}):
        with pytest.raises(ValueError):
            tool.validate(invalid)
    messages = []

    def changed(message):
        messages.append(message["method"])
        if "id" in message:
            reply = ({"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}}
                     if message["method"] == "initialize" else {"tools": [SPEC | {"description": "changed"}]})
            return {"id": message["id"], "jsonrpc": "2.0", "result": reply}

    with pytest.raises(ValueError):
        extensions.session(changed, tool, {"text": "Q"})
    assert "tools/call" not in messages


def test_explicit_grant_runs_the_extension_once_without_passing_study_materials(
    desk, db, receiver, monkeypatch, tmp_path,
):
    file = tmp_path / "mcp.json"
    file.write_text(json.dumps([{"image": IMAGE, "tools": [SPEC]}]), encoding="utf-8")
    provider, = extensions.load(file).values()
    monkeypatch.setitem(toolbox.EXTENSIONS, provider.id, provider)
    monkeypatch.setitem(toolbox.CATALOG, provider.id, toolbox.extension_entry(provider))
    calls = []

    def query(image, tool, params):
        calls.append((image, tool, params))
        return "字符数 2"

    monkeypatch.setattr(extensions, "request", query)
    study = new_study(desk)
    board = snapshot(desk, study)
    assert any(t["id"] == provider.id for t in board["toolbox"]["tools"])
    assert all(provider.id not in names for names in board["toolbox"]["presets"].values())
    submit(desk, study, start_order(scopes={"data": [provider.id]}), 422)
    actor = next(a for a in board["agents"] if a["id"] == "data")
    edit(desk, {"type": "agent", "revision": 1, "agent": actor | {"tools": [provider.id]}}, study)
    submit(desk, study, start_order(revision=2))
    actions = iter([delegate(), call(provider.id, arguments={"text": "午间"}),
                    {"move": report("E1")["move"] | {"finding": "共 2 个字符。"}},
                    {"move": conclude("E1")["move"] | {"summary": "共 2 个字符。"}}])
    team(receiver, lambda _: next(actions))
    run_team(db, 4)
    run = state(desk, study)
    assert run["state"] == "answered"
    assert calls == [(IMAGE, provider, {"text": "午间"})]
    observation = run["turns"][1]["observation"]
    assert not observation["sources"] and observation["facts"]["stdout"] == "字符数 2"
    assert observation["facts"]["imageName"] == IMAGE
    assert json.loads(json.dumps(run))["scopes"]["data"] == [provider.id]
