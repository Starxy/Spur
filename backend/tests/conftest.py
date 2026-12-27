"""Start a local HTTP service and reset only its disposable test database."""

import os
import secrets
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from spur.main import create_app
from spur.projects.development import Identity

from .contract import validate_response
from .database import fresh_database, migrate


@pytest.fixture(autouse=True)
def isolate_test_models(monkeypatch):
    # The opt-in live_ scripts were written for loopback. Never send fixtures
    # to a configured network service by inheriting production defaults.
    monkeypatch.setenv("SPUR_MODEL_PROVIDER", "ollama")
    monkeypatch.setenv("SPUR_MODEL_API_KEY", "")


def pytest_sessionstart(session):
    if not session.config.option.collectonly and not os.getenv("SPUR_TEST_DATABASE_URL"):
        raise pytest.UsageError(
            "SPUR_TEST_DATABASE_URL is required. Use python scripts/run_tests.py for a fresh cluster."
        )


@pytest.fixture(scope="session")
def database():
    try:
        with fresh_database() as engine:
            migrate(engine)
            yield engine
    except SQLAlchemyError:
        pytest.fail("Could not set up or remove the isolated PostgreSQL test database.")


@pytest.fixture
def db(database):
    with database.begin() as conn:
        conn.exec_driver_sql("TRUNCATE project CASCADE")
        conn.execute(text("""
            INSERT INTO project (id, name, synthetic)
            VALUES ('R17','R17',true), ('R18','R18',true)
        """))
        conn.exec_driver_sql("""
            INSERT INTO project_member (
                project_id, principal_id, enabled, can_register, can_analyze, can_view_tasks
            )
            VALUES ('R17', 'student', true, true, true, false),
                   ('R17', 'peer', true, true, true, false),
                   ('R17', 'metadata', true, false, false, true),
                   ('R17', 'reader', true, false, false, true),
                   ('R17', 'removed', false, true, true, true),
                   ('R18', 'student', true, true, true, false),
                   ('R18', 'second', true, true, true, false)
        """)
    return database


@pytest.fixture(scope="session")
def token():
    return secrets.token_urlsafe(32)


@pytest.fixture(scope="session")
def tokens(token):
    others = ("peer", "metadata", "reader", "removed", "second", "disabled", "outsider")
    return {"student": token} | {person: secrets.token_urlsafe(32) for person in others}


@pytest.fixture(scope="session")
def application(database, tokens):
    identities = {
        credential: Identity(person, frozenset({"R17", "R18"}), enabled=person != "disabled")
        for person, credential in tokens.items()
    }
    with pytest.MonkeyPatch.context() as env:
        env.setenv("SPUR_ENV", "development")
        yield create_app(database.url.render_as_string(hide_password=False), identities)


@pytest.fixture(scope="session")
def server(application):
    config = uvicorn.Config(
        application, host="127.0.0.1", access_log=False, log_config=None, proxy_headers=False
    )
    worker = uvicorn.Server(config)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        worker_thread = threading.Thread(target=worker.run, kwargs={"sockets": [sock]}, daemon=True)
        worker_thread.start()
        try:
            deadline = time.monotonic() + 10
            while not worker.started:
                if not worker_thread.is_alive() or time.monotonic() > deadline:
                    pytest.fail("Uvicorn startup failed")
                time.sleep(0.01)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            worker.should_exit = True
            worker_thread.join(timeout=10)
            assert not worker_thread.is_alive()


@pytest.fixture
def client(db, server, token):
    with httpx.Client(
        base_url=server, headers={"Authorization": f"Bearer {token}"}, trust_env=False,
        event_hooks={"response": [validate_response]},
    ) as client:
        yield client
