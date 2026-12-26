"""R17 requests and observations shared across acceptance scenarios."""

import json
import re
from pathlib import Path

R17 = Path(__file__).resolve().parents[2] / "docs/examples/r17"
BASE = "/api/v1/projects/R17"


def example(name):
    return json.loads((R17 / f"api/{name}.json").read_text(encoding="utf-8"))


def upload_inputs(client, samples=R17):
    hashes = json.loads((R17 / "file-digests.json").read_text(encoding="utf-8"))
    inputs = {}
    for kind, alias in example("create")["inputs"].items():
        name = alias + (".txt" if kind == "log" else ".csv")
        path = f"inputs/{name}"
        data = (samples / path).read_bytes()
        response = client.post(
            BASE + "/artifacts",
            headers={"Idempotency-Key": f"upload-{alias.lower()}"},
            data={"kind": kind, "source": f"fixture-{alias}"},
            files={"file": (name, data)},
        )
        assert response.status_code == 201, response.text
        receipt = response.json()
        assert receipt == {
            "rev": receipt["rev"],
            "kind": kind,
            "source": f"fixture-{alias}",
            "sizeBytes": hashes[path]["bytes"],
            "sha256": hashes[path]["sha256"],
        }
        inputs[kind] = receipt["rev"]
    return inputs


def upload(client, key="upload-e1", name="E1.csv", data=None, source="fixture-E1", kind="expected"):
    if data is None:
        data = (R17 / "inputs/E1.csv").read_bytes()
    return client.post(
        BASE + "/artifacts",
        headers={"Idempotency-Key": key},
        data={"kind": kind, "source": source},
        files={"file": (name, data)},
    )


def assert_failure(response, status, code):
    assert response.status_code == status, response.text
    error = response.json()
    assert set(error) == {"code", "message", "requestId"}
    assert error["code"] == code
    assert error["message"].strip()
    assert re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", error["requestId"])
    return error


def submit(client, inputs, key="check-b-001", **changes):
    return client.post(
        BASE + "/analyses",
        headers={"Idempotency-Key": key},
        json=example("create") | {"inputs": inputs} | changes,
        timeout=20,
    )


def assert_one_task(db, task_id):
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT id FROM task").scalars().all() == [task_id]
        assert conn.exec_driver_sql("SELECT count(*) FROM task_input").scalar() == 3
        assert conn.exec_driver_sql(
            "SELECT task_id FROM request_receipt WHERE status_code=202"
        ).scalars().all() == [task_id]
        assert conn.exec_driver_sql(
            "SELECT task_id FROM outbox_event WHERE type='TaskReady'"
        ).scalars().all() == [task_id]
