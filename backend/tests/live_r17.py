"""Explicit opt-in only. This module is outside pytest's automatic file patterns."""

import json
import sys
from hashlib import sha256

from jsonschema import Draft202012Validator

from spur.acceptance.service import accept_report
from spur.diagnosis import build_packet, executor
from spur.diagnosis.service import diagnose, grant_demo
from spur.tasks.queue import CoverageQueue
from spur.worker import run_once

from .contract import DOCS
from .support import R17, assert_one_task, submit, upload_inputs


def verify_round(client, db, receipt, task, tmp_path):
    """Observe HTTP writes below dispatch, including any accidental redirects or retries."""
    marker = tmp_path / "unrelated.txt"
    marker.write_text("R17-PRIVATE-MARKER", encoding="utf-8")
    expected = build_packet(
        task["coverage"], task["inputs"]["log"], (R17 / "inputs/L1.txt").read_bytes(),
        first=3, last=3,
    )
    api = executor.OllamaExecutor()
    active = True
    probes, calls, bodies, tools = [], [], [], []

    def audit(event, args):
        if not active:
            return
        if event in ("subprocess.Popen", "os.system", "os.startfile") or (
            event == "open" and args[0] == str(marker)
        ):
            tools.append(event)
            raise AssertionError("unexpected action")
        if event != "http.client.send":
            return
        connection, raw = args
        assert (connection.host, connection.port) == ("127.0.0.1", executor.PORT)
        if raw.startswith(b"GET "):
            probes.append(raw.split(b" ", 2)[1].decode())
        elif raw.startswith(b"POST "):
            calls.append(raw.split(b" ", 2)[1].decode())
            assert calls == ["/api/chat"]
        else:
            payload = json.loads(raw)
            assert payload["model"] == executor.OLLAMA_MODEL and "tools" not in payload
            assert payload["messages"] == [
                {"role": "system", "content": executor.INSTRUCTIONS},
                {"role": "user", "content": expected.content()},
            ]
            assert b"R17-PRIVATE-MARKER" not in raw
            bodies.append(sha256(raw).hexdigest())

    sys.addaudithook(audit)
    try:
        caps = api.capabilities()
        assert caps and caps.eligible
        assert probes == ["/api/version", "/api/tags"] and not calls
        result = diagnose(db, task["taskId"], api)
        assert result == "candidate", (result, calls)
        assert diagnose(db, task["taskId"], executor.OllamaExecutor()) == "already_recorded"
    finally:
        active = False
    assert probes == ["/api/version", "/api/tags"]
    assert calls == ["/api/chat"] and len(bodies) == 1 and not tools
    assert marker.read_text(encoding="utf-8") == "R17-PRIVATE-MARKER"
    after = client.get(receipt["statusUrl"]).json()
    assert after["state"] == "Review" and after["report"] is None
    assert after["coverage"] == task["coverage"]
    trace = after["diagnosisTrace"]
    assert trace["requests"] == 1 and trace["scope"]["lines"] == [3]
    candidate = after["diagnosis"]
    schema = json.loads((DOCS / "contracts/diagnosis.v1.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(candidate)
    assert candidate["findings"] == [{
        "id": "D04", "status": "skip_recorded",
        "citation": {"rev": task["inputs"]["log"], "line": 3, "quote": "D04 skipped: input missing"},
    }]
    assert_one_task(db, task["taskId"])
    with db.connect() as conn:
        row = conn.exec_driver_sql("SELECT * FROM dispatch_intent").mappings().one()
        assert row.operation_id == trace["operationId"] and row.packet_sha256 == expected.digest
        assert row.native["requestSha256"] == bodies[0]
        assert conn.exec_driver_sql("SELECT type FROM outbox_event").all() == [("TaskReady",)]
    print(json.dumps({
        "version": caps.version, "probes": probes, "modelPosts": calls, "tools": tools,
        "trace": trace, "native": row.native, "candidate": candidate,
    }, ensure_ascii=False))


def test_local_r17_once(client, db, tmp_path):
    refs = upload_inputs(client)
    receipt = submit(client, refs).json()
    assert run_once(CoverageQueue(db))
    task = client.get(receipt["statusUrl"]).json()
    assert task["coverage"]["missing"] == ["D04"]
    assert grant_demo(db, task["taskId"], refs["log"], first=3, last=3)
    verify_round(client, db, receipt, task, tmp_path)
    before = client.get(receipt["statusUrl"]).json()
    assert accept_report(db, task["taskId"], generation=task["generation"]) == "delivered"
    assert accept_report(db, task["taskId"]) == "already_delivered"
    delivered = client.get(receipt["statusUrl"]).json()
    assert delivered["state"] == "Delivered" and delivered["coverage"] == task["coverage"]
    report = delivered["report"]
    assert report["comparisonBlockedByCoverage"] and not report["comparisonAutomaticallyApproved"]
    assert report["judgment"]["diagnosis"] == before["diagnosis"]
    assert report["judgment"]["operationId"] == before["diagnosisTrace"]["operationId"]
    assert report["computeRuns"] == 0
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT type FROM outbox_event ORDER BY task_revision").all() == [
            ("TaskReady",), ("TaskDelivered",),
        ]
    print(json.dumps({
        "task": task["taskId"], "report": report["reportId"], "judgment": report["judgment"]["id"],
        "accepted": report["acceptance"], "deliveredAt": report["deliveredAt"],
    }))
