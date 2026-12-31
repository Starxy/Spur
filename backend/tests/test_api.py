import time
from unittest.mock import AsyncMock
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from spur.api import create_app
from spur.db import new_id
from spur.worker import Worker
from tests.simulator import SimulatedConnections

BASE = "http://127.0.0.1:8865"
HEADERS = {"X-Spur-Client": "v2"}
MEMBER = {
    "name": "小数",
    "role": "复核",
    "runtime": "codex",
    "model": "gpt-6.3-astra",
    "terminal": "write",
}


def make_client(paths):
    app = create_app(paths, worker=Worker(paths, SimulatedConnections(paths)))
    return TestClient(app, base_url=BASE, headers=HEADERS)


def test_login_requires_the_local_web_origin_and_a_disconnected_service(paths):
    conn = SimulatedConnections(paths)
    app = create_app(paths, worker=Worker(paths, conn), defaults=True)
    app.state.signin.start = AsyncMock(return_value=True)
    with TestClient(app, base_url=BASE, headers=HEADERS) as client:
        target = "/api/runtimes/agy/login"
        local = {"Origin": BASE}
        assert client.post(target).status_code == 403
        assert client.post(target, headers={"Origin": "https://example.org"}).status_code == 403
        assert client.post(target, headers=local).status_code == 409
        assert client.post("/api/runtimes/other/login", headers=local).status_code == 422
        app.state.signin.start.assert_not_called()
        conn.checks["agy"].update(state="login", models=[], error="未登录")
        assert client.post(target, headers=local).json() is True
        app.state.signin.start.assert_awaited_once_with("agy")


@pytest.fixture
def client(paths):
    with make_client(paths) as api:
        yield api


def create_chat(api):
    person = api.post("/api/members", json=MEMBER).json()
    new_chat = api.post("/api/chats", json={"member_id": person["id"]}).json()
    return "/api/chats/" + new_chat["id"]


def wait_for(api, url, state):
    for _ in range(120):
        t = api.get(url).json()["turns"][-1]
        if t["status"] == state:
            return t
        time.sleep(0.05)
    raise AssertionError(t)


def test_local_only(client):
    assert client.get("/api/state").status_code == 200
    for headers in (
        {"X-Spur-Client": ""},
        {"Origin": "https://other.example"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Host": "other.example"},
    ):
        assert client.get("/api/state", headers=headers).status_code == 403
    assert client.post("/api/members", json={**MEMBER, "runtime": "agy"}).status_code == 422
    assert client.post("/api/members", json={**MEMBER, "home": "C:/"}).status_code == 422
    assert client.get("/api/state").json()["members"] == []


def test_workbench_cannot_switch_execution_mode(client):
    chat = create_chat(client)
    member = client.get(chat).json()["member"]
    room = client.post(
        "/api/rooms",
        json={
            "kind": "project",
            "title": "核对",
            "lead_id": member["id"],
            "members": [{"member_id": member["id"], "revision": member["revision"]}],
        },
    ).json()
    url = "/api/rooms/" + room["id"]
    request = {"body": "核对", "revision": 1, "id": new_id(), "native_tools": False}
    assert client.post(chat + "/messages", json=request).status_code == 422
    for kind in ("message", "brief", "assign_task"):
        post = {**request, "kind": kind, "recipients": [member["id"]]}
        assert client.post(url + "/posts", json=post).status_code == 422
    assert not client.get(chat).json()["turns"] and not client.get(url).json()["posts"]
    request.pop("native_tools")
    assert client.post(chat + "/messages", json=request).status_code == 202
    assert wait_for(client, chat, "done")["native_tools"]
    assert (
        client.post(url + "/posts", json={**post, "native_tools": True, "id": new_id()}).status_code
        == 202
    )
    assert client.get(url).json()["posts"][0]["deliveries"][0]["native_tools"]


def test_api_restart_and_receipt(paths):
    with make_client(paths) as api:
        url = create_chat(api)
        file = api.post(
            "/api/materials", content=b"id\nQ48\n", headers={"x-spur-filename": quote("题号.csv")}
        ).json()
        assert api.get(url).json()["materials"] == []
        assert api.get("/api/materials/" + file["id"]).json()["text"] == "id\nQ48\n"
        added = api.put(url + "/access", json={"revision": 1, "materials": [file["id"]]}).json()
        request = {"body": "能批量建网吗？", "revision": 2, "id": new_id()}
        for _ in range(2):
            assert api.post(url + "/messages", json=request).status_code == 202
        result = wait_for(api, url, "done")
        assert result["id"] == request["id"] and "Q48" in result["answer"]
        assert "ticket_hash" not in result and "native_id" not in api.get(url).text
        assert [e["material_id"] for e in result["events"] if e["kind"] == "read"] == [file["id"]]
        output = api.get("/api/artifacts/" + result["artifacts"][0]["id"] + "/file")
        assert output.content.decode() == result["answer"]
    with make_client(paths) as api:
        assert len(api.get(url).json()["turns"]) == 1
        later = {"id": new_id(), "revision": 2, "body": "证据在哪里", "quote_id": request["id"]}
        api.post(url + "/messages", json=later)
        answer = wait_for(api, url, "done")
        assert answer["session_id"] == added["session_id"] and "已核对引用" in answer["answer"]
        assert any("继续使用原会话" in e["title"] for e in answer["events"])
        api.put(url + "/access", json={"revision": 2, "materials": []})
        assert (
            api.post(url + "/messages", json={**later, "id": new_id(), "revision": 3}).status_code == 404
        )
        assert api.post(url + "/messages", json=request).json()["status"] == "done"
        assert len(api.get(url).json()["turns"]) == 2


def test_interrupt_retry_and_unknown(client):
    url = create_chat(client)

    def send(text):
        request = {"body": text, "revision": 1, "id": new_id()}
        client.post(url + "/messages", json=request)
        return "/api/turns/" + request["id"]

    pending = send("模拟连接中断")
    wait_for(client, url, "blocked")
    assert client.post(pending + "/retry").status_code == 200
    wait_for(client, url, "done")
    slow = send("慢速")
    wait_for(client, url, "running")
    client.post(slow + "/stop")
    wait_for(client, url, "cancelled")
    unknown = send("模拟回执丢失")
    wait_for(client, url, "unknown")
    assert client.post(unknown + "/retry").status_code == 409
    assert client.post(unknown + "/close").json()["status"] == "closed"
    assert client.get(url).json()["revision"] == 2
