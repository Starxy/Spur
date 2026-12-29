import asyncio
import base64
import io
import json
import socket
from urllib.parse import quote

import pytest
from filelock import FileLock

from spur import desktop
from spur.__main__ import running
from spur.db import Problem, encode, new_id
from spur.worker import Worker
from tests.simulator import SimulatedConnections
from tests.test_api import MEMBER


def call(index, path, method="GET", body=None, **extra):
    packet = {"id": index, "op": "api", "path": "/api/" + path, "method": method, **extra}
    if body is not None:
        data = body if isinstance(body, bytes) else encode(body).encode()
        packet["data"] = base64.b64encode(data).decode()
    return packet


def desktop_round(paths, *messages, run=asyncio.run):
    source = io.BytesIO(b"".join(encode(m).encode() + b"\n" for m in messages))
    results = io.BytesIO()
    worker = Worker(paths, SimulatedConnections(paths))
    run(desktop.serve(paths, source, results, worker=worker))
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
