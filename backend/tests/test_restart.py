"""A02 · Exercise the real Uvicorn import path and a complete process restart."""

import shutil

from .service import running_service
from .support import BASE, R17, example, upload_inputs


def test_a02_reopen_after_process_exit_and_local_edits(db, token, tmp_path):
    shutil.copytree(R17 / "inputs", tmp_path / "inputs")
    with running_service(db, token) as client:
        inputs = upload_inputs(client, tmp_path)
        response = client.post(
            BASE + "/analyses",
            headers={"Idempotency-Key": "check-b-001"},
            json=example("create") | {"inputs": inputs},
        )
        assert response.status_code == 202
        receipt = response.json()

    for name in ("E1.csv", "P1.csv", "L1.txt"):
        (tmp_path / "inputs" / name).write_bytes(b"changed\n")

    with running_service(db, token) as client:
        for _ in range(2):
            current = client.get(receipt["statusUrl"])
            assert current.status_code == 200
            assert current.json() == example("ready") | {
                "taskId": receipt["taskId"], "inputs": inputs
            }
        for kind, rev in current.json()["inputs"].items():
            name = example("create")["inputs"][kind] + (".txt" if kind == "log" else ".csv")
            content = client.get(f"{BASE}/artifacts/{rev}/content")
            assert content.status_code == 200
            assert content.content == (R17 / "inputs" / name).read_bytes()
            assert content.headers["content-type"] == "application/octet-stream"
            assert content.headers["content-disposition"] == "attachment"
            assert content.headers["cache-control"] == "no-store"

    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM task").scalar() == 1
        assert conn.exec_driver_sql("SELECT count(*) FROM outbox_event").scalar() == 1
