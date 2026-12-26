"""A12 · Local identities, startup and the test database must fail closed."""

import asyncio

import httpx
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from .database import fresh_database, isolated_server, migrate
from spur.main import create_app
from .service import running_service
from .support import BASE, assert_failure, upload


def test_a12_test_connection_is_explicit_and_distinct(monkeypatch, database):
    monkeypatch.delenv("SPUR_TEST_DATABASE_URL")
    monkeypatch.setenv("SPUR_DATABASE_URL", database.url.render_as_string(hide_password=False))
    with pytest.raises(RuntimeError, match="SPUR_TEST_DATABASE_URL"):
        isolated_server()
    monkeypatch.setenv(
        "SPUR_TEST_DATABASE_URL", database.url.set(host="localhost").render_as_string(hide_password=False)
    )
    with pytest.raises(RuntimeError, match="separate"):
        isolated_server()
    for url in (
        "sqlite://", "postgresql+psycopg://localhost:5432/postgres",
        "postgresql+psycopg://db.invalid:5433/postgres",
        "postgresql+psycopg://127.0.0.1:9999/test?host=elsewhere",
    ):
        monkeypatch.setenv("SPUR_TEST_DATABASE_URL", url)
        with pytest.raises(RuntimeError):
            isolated_server()


async def startup_fails():
    signals = []
    messages = iter([{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}])

    async def receive():
        return next(messages)

    async def send(message):
        signals.append(message["type"])

    with pytest.raises((RuntimeError, SQLAlchemyError)):
        await create_app()({"type": "lifespan"}, receive, send)
    assert signals == ["lifespan.startup.failed"]


def test_a12_refuses_missing_identity_unavailable_or_stale_database(monkeypatch, token):
    with fresh_database() as fresh:
        monkeypatch.setenv("SPUR_ENV", "development")
        monkeypatch.setenv("SPUR_DEV_TOKEN", token)
        monkeypatch.delenv("SPUR_DATABASE_URL", raising=False)
        asyncio.run(startup_fails())
        monkeypatch.setenv(
            "SPUR_DATABASE_URL", fresh.url.set(database="unavailable").render_as_string(hide_password=False)
        )
        asyncio.run(startup_fails())
        monkeypatch.setenv("SPUR_DATABASE_URL", fresh.url.render_as_string(hide_password=False))
        asyncio.run(startup_fails())
        assert not inspect(fresh).get_table_names()
        migrate(fresh)
        monkeypatch.setenv("SPUR_ENV", "production")
        asyncio.run(startup_fails())
        monkeypatch.setenv("SPUR_ENV", "development")
        monkeypatch.delenv("SPUR_DEV_TOKEN")
        asyncio.run(startup_fails())
        monkeypatch.setenv("SPUR_DEV_TOKEN", token)
        with fresh.begin() as conn:
            conn.exec_driver_sql("UPDATE alembic_version SET version_num='outdated'")
        asyncio.run(startup_fails())


def test_a12_seed_identity_cannot_bind_to_an_existing_ordinary_project(db, token):
    with db.begin() as conn:
        conn.exec_driver_sql("TRUNCATE project CASCADE")
        conn.exec_driver_sql("INSERT INTO project (id, name) VALUES ('R17','ordinary')")
        conn.exec_driver_sql("""
            INSERT INTO project_member (project_id, principal_id, can_register)
            VALUES ('R17', 'student', true)
        """)
    with running_service(db, token) as client:
        assert_failure(upload(client), 404, "not_found")


def test_a12_dev_identity_rejected_for_nonlocal_clients(application, server, db, token):
    async def remote():
        transport = httpx.ASGITransport(app=application, client=("192.0.2.10", 2000))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            return await client.get(
                BASE + "/tasks/unknown", headers={"Authorization": f"Bearer {token}"}
            )

    assert_failure(asyncio.run(remote()), 401, "unauthenticated")
