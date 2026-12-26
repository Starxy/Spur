"""M1-01 · 通过 HTTP 和另一条数据库连接核对受理结果。"""

from .support import BASE, example, upload_inputs


def test_a01_accept_and_retrieve_by_receipt(client, db):
    inputs = upload_inputs(client)
    response = client.post(
        BASE + "/analyses",
        headers={"Idempotency-Key": "check-b-001"},
        json=example("create") | {"inputs": inputs},
    )
    assert response.status_code == 202, response.text
    task_id = response.json()["taskId"]
    assert response.json() == {"taskId": task_id, "statusUrl": f"{BASE}/tasks/{task_id}"}

    result = client.get(response.json()["statusUrl"])
    assert result.status_code == 200
    assert result.json() == example("ready") | {"taskId": task_id, "inputs": inputs}

    with db.connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT status_code, count(*) FROM request_receipt GROUP BY 1 ORDER BY 1"
        ).all() == [(201, 3), (202, 1)]
        assert conn.exec_driver_sql("SELECT count(*) FROM artifact_revision").scalar() == 3
        assert conn.exec_driver_sql("SELECT id, state FROM task").all() == [(task_id, "Ready")]
        assert dict(conn.exec_driver_sql("SELECT slot, rev FROM task_input").all()) == inputs
        assert conn.exec_driver_sql("SELECT type, task_id, task_revision FROM outbox_event").all() == [
            ("TaskReady", task_id, 1)
        ]
