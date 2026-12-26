"""A11 · Integrity and recovery against a real disposable database."""

import re
from contextlib import contextmanager

from .database import isolated_server
from .support import BASE, assert_failure, assert_one_task, example, submit, upload, upload_inputs


def test_a11_checksum_mismatch_fails_closed_and_logs_only_cause(client, db, token, caplog):
    inputs = upload_inputs(client)
    receipt = submit(client, inputs).json()
    rev = inputs["expected"]
    content = f"{BASE}/artifacts/{rev}/content"
    with db.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE artifact_revision SET sha256=repeat('0',64) WHERE rev=%s", (rev,)
        )
    client.headers["X-Request-Id"] = "client-supplied"
    errors = [
        assert_failure(response, 503, "unavailable")
        for response in (
            client.get(content), client.get(receipt["statusUrl"]), upload(client),
            submit(client, inputs), submit(client, inputs, key="new-attempt"),
        )
    ]
    ids = {error["requestId"] for error in errors}
    assert len(ids) == len(errors) and "client-supplied" not in ids
    assert all(trace in caplog.text for trace in ids)
    assert "artifact_integrity" in caplog.text
    assert token not in caplog.text
    assert db.url.password not in caplog.text
    assert example("create")["question"] not in caplog.text
    assert "D04" not in caplog.text
    with db.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE artifact_revision SET sha256=%s WHERE rev=%s",
            (example("artifact")["sha256"], rev),
        )
    assert submit(client, inputs).json() == receipt
    assert client.get(content).status_code == 200
    assert_one_task(db, receipt["taskId"])


@contextmanager
def unavailable(db):
    """Refuse new sessions and terminate existing ones only in our random database."""
    name = db.url.database
    assert re.fullmatch(r"spur_test_[a-f0-9]{32}", name)
    admin = isolated_server()
    db.dispose()
    try:
        with admin.connect() as control:
            assert control.exec_driver_sql("SHOW data_directory").scalar().startswith(
                "/tmp/pg_virtualenv."
            )
            control.exec_driver_sql(f"ALTER DATABASE {name} ALLOW_CONNECTIONS false")
            try:
                control.exec_driver_sql(
                    """SELECT pg_terminate_backend(pid, 2000) FROM pg_stat_activity
                       WHERE datname=%s AND backend_type='client backend'""",
                    (name,),
                )
                yield
            finally:
                control.exec_driver_sql(f"ALTER DATABASE {name} ALLOW_CONNECTIONS true")
    finally:
        admin.dispose()


def test_a11_database_unavailable_recovery_uses_original_key(client, db, token, caplog):
    inputs = upload_inputs(client)
    with unavailable(db):
        failure = assert_failure(submit(client, inputs), 503, "unavailable")
        assert_failure(upload(client), 503, "unavailable")
        assert_failure(client.get(BASE + "/tasks/unknown"), 503, "unavailable")
    assert failure["requestId"] in caplog.text and "database" in caplog.text
    assert db.url.password not in caplog.text and token not in caplog.text
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM task").scalar() == 0
    recovered = submit(client, inputs)
    assert recovered.status_code == 202
    assert_one_task(db, recovered.json()["taskId"])
