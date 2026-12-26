"""A12 · Exercise migrations, local bootstrap and database constraints."""

import os
import subprocess
import sys

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from .database import ROOT, fresh_database, migrate

TABLES = {
    "project", "project_member", "artifact_revision", "artifact_grant",
    "task", "task_input", "request_receipt", "outbox_event", "alembic_version",
    "attempt", "event_consumption", "coverage_result",
}
from .support import assert_one_task, submit, upload_inputs


def command(db, *args, environment="development"):
    env = {**os.environ, "SPUR_DATABASE_URL": db.url.render_as_string(hide_password=False)}
    env.pop("SPUR_DEV_TOKEN", None)
    env.pop("SPUR_TEST_DATABASE_URL", None)
    env["SPUR_ENV"] = environment
    return subprocess.run(
        [sys.executable, "-m", *args], cwd=ROOT, env=env, timeout=20,
        capture_output=True, encoding="utf-8", errors="replace",
    )


def test_a12_empty_database_round_trip_and_repeatable_local_seed():
    env = {k: v for k, v in os.environ.items() if not k.startswith("SPUR_")}
    preview = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=ROOT, env=env, capture_output=True, timeout=15, check=True,
    )
    assert preview.stdout.count(b"CREATE TABLE ") == len(TABLES)
    with fresh_database() as db:
        assert not inspect(db).get_table_names()
        for _ in range(2):
            upgraded = command(db, "alembic", "upgrade", "head")
            assert upgraded.returncode == 0, upgraded.stderr
            assert set(inspect(db).get_table_names()) == TABLES
        with db.connect() as conn:
            assert conn.exec_driver_sql("SELECT count(*) FROM project").scalar() == 0
            assert conn.exec_driver_sql("SELECT count(*) FROM project_member").scalar() == 0

        seed = ("spur.seed_dev", "--project", "R17")
        assert command(db, *seed, environment="production").returncode != 0
        assert command(db, "spur.seed_dev", "--project", "R18").returncode != 0
        with db.connect() as conn:
            assert conn.exec_driver_sql("SELECT count(*) FROM project").scalar() == 0
        result = command(db, *seed)
        assert result.returncode == 0, result.stderr
        with db.begin() as conn:
            assert conn.exec_driver_sql(
                "SELECT project_id, principal_id, enabled, can_analyze, can_register FROM project_member"
            ).all() == [("R17", "student", True, True, True)]
            conn.exec_driver_sql("UPDATE project SET name='edited', policy_revision=2")
            conn.exec_driver_sql("UPDATE project_member SET enabled=false, revision=2")
        assert command(db, *seed).returncode == 0
        with db.connect() as conn:
            assert conn.exec_driver_sql("SELECT name, policy_revision FROM project").all() == [
                ("edited", 2)
            ]
            assert conn.exec_driver_sql("SELECT enabled, revision FROM project_member").all() == [
                (False, 2)
            ]

        migrate(db, "base")
        assert set(inspect(db).get_table_names()) == {"alembic_version"}
        migrate(db)
        assert set(inspect(db).get_table_names()) == TABLES
        with db.begin() as conn:
            conn.exec_driver_sql("INSERT INTO project (id,name) VALUES ('R20','ordinary')")
        assert command(db, *seed).returncode != 0
        with db.connect() as conn:
            assert conn.exec_driver_sql("SELECT id FROM project").all() == [("R20",)]


def test_a12_constraints_protect_scope_receipts_and_complete_ready_tasks(client, db):
    inputs = upload_inputs(client)
    receipt = submit(client, inputs).json()
    task = receipt["taskId"]

    def rejects(sql, params=(), *, state="23514"):
        with pytest.raises(IntegrityError) as error, db.begin() as conn:
            conn.exec_driver_sql(sql, params)
        assert error.value.orig.sqlstate == state

    rejects("UPDATE artifact_revision SET size_bytes=1")
    rejects("UPDATE artifact_revision SET sha256='invalid'")
    rejects("UPDATE task SET state='Running'")
    rejects("UPDATE task SET revision=0")
    rejects("UPDATE task SET rule_revision='coverage/v2'")
    rejects("UPDATE request_receipt SET task_id=%s WHERE status_code=201", (task,))
    rejects("UPDATE request_receipt SET status_code=201 WHERE status_code=202")
    rejects("UPDATE request_receipt SET task_id='gone' WHERE status_code=202", state="23503")
    rejects("UPDATE task_input SET rev=%s WHERE slot='log'", (inputs["expected"],), state="23503")
    rejects("UPDATE artifact_grant SET project_id='R18'", state="23503")
    rejects("INSERT INTO request_receipt SELECT * FROM request_receipt", state="23505")
    rejects("""
        INSERT INTO outbox_event (project_id, event_id, type, task_id, task_revision, cause_id)
        SELECT project_id, 'repeat', type, task_id, task_revision, cause_id FROM outbox_event
    """, state="23505")
    rejects("DELETE FROM task_input WHERE slot='log'")
    rejects("""
        INSERT INTO task (project_id, id, kind, question, rule_revision, requested_by, basis, state, revision)
        SELECT project_id, 'incomplete', kind, question, rule_revision, requested_by, basis, state, revision
        FROM task
    """)
    assert client.get(receipt["statusUrl"]).json()["inputs"] == inputs


def test_pending_intake_survives_upgrade(client, db):
    from spur.tasks.queue import CoverageQueue

    inputs = upload_inputs(client)
    receipt = submit(client, inputs).json()
    before = client.get(receipt["statusUrl"]).json()
    migrate(db, "0001_intake", downgrade=True)
    try:
        assert_one_task(db, receipt["taskId"])
        with db.connect() as conn:
            assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0001_intake"
            assert conn.exec_driver_sql("SELECT count(*) FROM artifact_revision").scalar() == 3
    finally:
        migrate(db)
    assert submit(client, inputs).json() == receipt
    assert client.get(receipt["statusUrl"]).json() == before
    assert_one_task(db, receipt["taskId"])
    assert CoverageQueue(db).claim().task_id == receipt["taskId"]
