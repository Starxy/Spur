"""A second Uvicorn process, using the same committed database as the test client."""

import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager

import httpx
import pytest

from .contract import validate_response
from .database import ROOT


def command(db, *args, environment="development"):
    """Run a local CLI only against this test's disposable database."""
    env = {**os.environ, "SPUR_DATABASE_URL": db.url.render_as_string(hide_password=False)}
    env.pop("SPUR_DEV_TOKEN", None)
    env.pop("SPUR_TEST_DATABASE_URL", None)
    env["SPUR_ENV"] = environment
    return subprocess.run(
        [sys.executable, "-m", *args], cwd=ROOT, env=env, timeout=20,
        capture_output=True, encoding="utf-8", errors="replace",
    )


@contextmanager
def running_service(db, token):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        **os.environ,
        "SPUR_ENV": "development",
        "SPUR_DEV_TOKEN": token,
        "SPUR_DATABASE_URL": db.url.render_as_string(hide_password=False),
    }
    env.pop("SPUR_TEST_DATABASE_URL", None)
    process = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn", "spur.main:app", "--host", "127.0.0.1",
            "--port", str(port), "--no-access-log", "--no-proxy-headers",
        ],
        env=env,
        stdin=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 15
        while True:
            if process.poll() is not None or time.monotonic() > deadline:
                pytest.fail("Uvicorn did not start")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                    break
            except OSError:
                time.sleep(0.02)
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            headers={"Authorization": f"Bearer {token}"},
            event_hooks={"response": [validate_response]},
            trust_env=False,
        ) as client:
            yield client
    finally:
        process.terminate()
        process.wait(timeout=10)
