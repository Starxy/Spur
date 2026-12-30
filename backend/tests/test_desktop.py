import asyncio
import base64
import io
import json
import socket
import subprocess
import threading
import time
from unittest.mock import AsyncMock, Mock
from urllib.parse import quote

import httpx2
import pytest
import uvicorn
from filelock import FileLock

from spur import desktop
from spur.__main__ import Server, login, login_command, running
from spur.api import create_app
from spur.db import Problem, encode, new_id
from spur.worker import Worker
from tests.simulator import SimulatedConnections
from tests.test_api import HEADERS, MEMBER, create_chat, wait_for


def call(index, path, method="GET", body=None, **extra):
    packet = {"id": index, "op": "api", "path": "/api/" + path, "method": method, **extra}
    if body is not None:
        data = body if isinstance(body, bytes) else encode(body).encode()
        packet["data"] = base64.b64encode(data).decode()
    return packet


def desktop_round(paths, *messages, run=asyncio.run, takeover=None):
    source = io.BytesIO(b"".join(encode(m).encode() + b"\n" for m in messages))
    results = io.BytesIO()
    worker = Worker(paths, SimulatedConnections(paths))
    run(desktop.serve(paths, source, results, worker=worker, takeover=takeover))
    ready, *rest = map(json.loads, results.getvalue().splitlines())
    assert ready == {"event": "ready"}
    assert running(paths) is None
    assert not (paths.root / "server.json").exists()
    replies = {}
    for item in rest:
        if "data" in item:
            data = base64.b64decode(item["data"])
            item["data"] = json.loads(data) if item["type"] == "application/json" else data
        replies[item["id"]] = item
    assert len(replies) == len(messages)
    return replies


def test_no_network_database_survives_desktop_close(paths, monkeypatch):
    def forbidden(*args):
        pytest.fail("desktop should not connect or serve")

    # Windows creates a private socketpair when initialising the event loop.
    with asyncio.Runner() as loop:
        monkeypatch.setattr(socket.socket, "connect", forbidden)
        monkeypatch.setattr(socket.socket, "listen", forbidden)
        reply = desktop_round(paths, call(1, "members", "POST", MEMBER), run=loop.run)
        person = reply[1]["data"]["id"]
        results = desktop_round(paths, call(4, "state"), {"id": 2, "op": "activity"}, run=loop.run)
    assert results[4]["data"]["members"][0]["id"] == person
    assert results[2]["active"] == 0


def test_login_runs_only_the_dedicated_provider_command(paths, monkeypatch):
    monkeypatch.setattr("spur.__main__.executable", lambda name: name)

    def pretend(command, *, cwd, env, creationflags):
        assert command == ["codex", "-c", 'cli_auth_credentials_store="file"', "login"]
        assert cwd == paths.root and env["CODEX_HOME"] == str(paths.codex)
        assert "OPENAI_API_KEY" not in env
        assert creationflags == getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setattr(subprocess, "run", pretend)
    assert login(paths, console=True) == 0
    assert paths.codex.is_dir()


def test_login_only_accepts_known_providers_and_keeps_profiles_separate(paths, monkeypatch):
    monkeypatch.setattr("spur.__main__.executable", lambda name: name)
    monkeypatch.setenv("CODEX_HOME", "private-codex")
    monkeypatch.setenv("GEMINI_API_KEY", "private-google")
    args, env = login_command(paths, "agy")
    assert args == ["agy", "login"]
    assert "CODEX_HOME" not in env and "GEMINI_API_KEY" not in env
    assert not paths.codex.exists()
    with pytest.raises(Problem):
        login_command(paths, "agy --status")


@pytest.mark.parametrize("name", ["codex", "agy"])
def test_desktop_signin_checks_the_selected_runtime_automatically(paths, monkeypatch, name):
    monkeypatch.setattr("spur.__main__.executable", lambda name: name)
    proc = Mock(returncode=0, wait=AsyncMock(return_value=0))
    spawn = AsyncMock(return_value=proc)
    recheck = AsyncMock()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(desktop, "request", recheck)
    signin = desktop.BrowserLogin(paths, None)
    reply = asyncio.run(desktop.dispatch(paths, None, {"op": "login", "name": name}, signin))
    assert reply == {"value": True}
    assert spawn.call_args.args == tuple(login_command(paths, name)[0])
    options = spawn.call_args.kwargs
    assert options["cwd"] == paths.root
    assert all(options[k] == subprocess.DEVNULL for k in ("stdin", "stdout", "stderr"))
    assert options["creationflags"] == getattr(subprocess, "CREATE_NO_WINDOW", 0)
    recheck.assert_awaited_once_with(None, {"method": "POST", "path": f"/api/runtimes/{name}/check"})


def test_desktop_signin_never_overlaps_work_and_can_be_cancelled(paths, monkeypatch):
    monkeypatch.setattr("spur.__main__.executable", lambda name: name)
    monkeypatch.setattr(desktop, "request", AsyncMock())
    monkeypatch.setattr(desktop, "active", lambda _: 1)
    started = asyncio.Event()
    proc = Mock(returncode=None)

    async def wait():
        started.set()
        if not proc.kill.called:
            await asyncio.Event().wait()
        return -1

    proc.wait = wait
    spawn = AsyncMock(return_value=proc)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)

    async def exercise():
        signin = desktop.BrowserLogin(paths, None)
        with pytest.raises(Problem, match="任务"):
            await signin.start("codex")
        spawn.assert_not_called()
        monkeypatch.setattr(desktop, "active", lambda _: 0)
        task = asyncio.create_task(signin.start("codex"))
        await asyncio.wait_for(started.wait(), timeout=2)
        with pytest.raises(Problem, match="取消"):
            await signin.start("agy")
        await desktop.dispatch(paths, None, {"op": "cancel_login"}, signin)
        assert not await task
        proc.kill.assert_called_once_with()
        assert signin.current is None
        proc.wait = AsyncMock(return_value=1)
        proc.returncode = 1
        with pytest.raises(Problem, match="未完成"):
            await signin.start("agy")

    asyncio.run(exercise())


def test_upload_download_and_concurrent_responses(paths):
    data = "原样保存\r\n不同列,数据\n".encode()
    replies = desktop_round(paths, call(1, "materials", "POST", data, filename=quote("数据.csv")))
    saved = replies[1]["data"]
    requests = [call(i, "state") for i in range(20)]
    requests.append(call(21, f"materials/{saved['id']}/file"))
    replies = desktop_round(paths, *requests)
    assert replies[21]["data"] == data
    assert all(replies[i]["data"]["materials"][0]["name"] == "数据.csv" for i in range(20))


def test_private_channel_filters_routes_and_keeps_validation(paths):
    result = desktop_round(
        paths,
        call(1, "state", "TRACE"),
        call(2, "../index.html"),
        call(3, "members", "POST", {}),
        {"op": "shutdown", "id": 4},
        {**call(5, ""), "path": "https://example.org/api/state"},
        {**call(6, "state"), "data": ">"},
        call(7, "state"),
    )
    assert [result[i]["status"] for i in range(1, 8)] == [400, 400, 422, 400, 400, 400, 200]


def test_legacy_only_hands_over_the_confirmed_idle_instance(paths, monkeypatch):
    marker = paths.root / "server.json"
    instance = new_id()
    marker.write_text(encode({"instance": instance, "port": 8865}))
    stopped = []
    monkeypatch.setattr(desktop, "stop", lambda _, info: stopped.append(info["instance"]))
    with FileLock(paths.root / "workbench.lock"):
        assert desktop.acquire(paths, None) == {"instance": instance, "event": "occupied", "active": 0}
        assert desktop.acquire(paths, new_id())["event"] == "occupied"
        monkeypatch.setattr(desktop, "active", lambda _: 3)
        assert desktop.acquire(paths, instance)["active"] == 3
        assert not stopped
        monkeypatch.setattr(desktop, "active", lambda _: 0)
        assert desktop.acquire(paths, instance) is None
        assert stopped == [instance]
        marker.write_text(encode({"desktop": True, "instance": instance}))
        with pytest.raises(Problem, match="托盘"):
            desktop.acquire(paths, instance)
        assert stopped == [instance]


def test_confirmed_handover_keeps_a_real_server_conversation_once(paths):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        app = create_app(paths, port, worker=Worker(paths, SimulatedConnections(paths)))
        server = Server(uvicorn.Config(app, access_log=False, log_level="error", ws="none"), paths.root)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if (paths.root / "server.json").exists():
                    break
                time.sleep(0.02)
            with httpx2.Client(
                base_url=f"http://127.0.0.1:{port}", headers=HEADERS, trust_env=False
            ) as api:
                url = create_chat(api)
                payload = {"id": new_id(), "revision": 1, "body": "核对样本"}
                api.post(url + "/messages", json=payload).raise_for_status()
                answer = wait_for(api, url, "done")
                offer = desktop.acquire(paths, None)
                assert offer["active"] == 0 and offer["event"] == "occupied"
                assert api.get(url).status_code == 200
            replies = desktop_round(
                paths, call(1, url.removeprefix("/api/")), takeover=offer["instance"]
            )
            assert replies[1]["data"]["turns"] == [answer]
            assert desktop.notices(paths) == {
                "decision": 0,
                "report": 0,
                "problem": "",
                "reply": answer["updated_at"],
            }
            assert not server.signal.exists()
        finally:
            server.should_exit = True
            thread.join(timeout=6)
        assert not thread.is_alive()


def test_handover_backs_up_the_old_database_including_wal_before_upgrading(paths):
    import sqlite3
    from contextlib import closing

    from spur.db import SCHEMA_VERSION

    with closing(sqlite3.connect(paths.database)) as conn:
        conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute("CREATE TABLE sample(note TEXT)")
        conn.execute("INSERT INTO sample VALUES ('合成记录')")
        conn.execute("PRAGMA user_version=13")
        conn.commit()
        desktop_round(paths, call(1, "state"))
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    backups = list((paths.root / "backups").glob("*.sqlite3"))
    assert len(backups) == 1
    with closing(sqlite3.connect(backups[0])) as copy:
        assert copy.execute("SELECT note FROM sample").fetchone()[0] == "合成记录"
        assert copy.execute("PRAGMA user_version").fetchone()[0] == 13
        assert copy.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    desktop_round(paths, call(1, "state"))
    assert list((paths.root / "backups").iterdir()) == backups


def test_backup_failure_leaves_source_version_unchanged(paths):
    from spur.db import transaction

    with transaction(paths.database) as db:
        db.execute("PRAGMA user_version=13")
    (paths.root / "backups").write_text("a file, not a directory")
    with pytest.raises(Problem, match="无法备份"):
        desktop_round(paths, call(1, "state"))
    with transaction(paths.database, write=False) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 13
    assert not (paths.root / "server.json").exists()
