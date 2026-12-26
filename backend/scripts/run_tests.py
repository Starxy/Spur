"""Run pytest against an ephemeral PostgreSQL 16, using WSL Ubuntu on Windows."""

import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import URL, create_engine
from sqlalchemy.exc import OperationalError

ROOT = Path(__file__).resolve().parents[1]

# This part runs in the temporary Linux environment. Keep credentials in an
# anonymous pipe. Never put them in command arguments, files or console output.
CHILD = """
import json, os, subprocess, sys
env = os.environ
directory = subprocess.check_output(
    ["psql", "-XAtqc", "SHOW data_directory"], text=True, timeout=10
).strip()
if (not directory.startswith("/tmp/pg_virtualenv.") or env["PGHOST"] != "localhost"
        or env["PGVERSION"] != "16" or not env.get("PGPASSWORD")):
    sys.exit(1)
print("SPUR_TEST " + json.dumps([
    env["PGPORT"], env["PGUSER"], env["PGPASSWORD"], env.get("PGDATABASE", "postgres"), directory
]), flush=True)
sys.stdin.readline()
"""


def verify_loopback(url, directory):
    """WSL forwarding can appear a moment after the server is ready in Linux."""
    engine = create_engine(url, connect_args={"connect_timeout": 2})
    try:
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            try:
                with engine.connect() as conn:
                    if conn.exec_driver_sql("SHOW data_directory").scalar_one() != directory:
                        raise RuntimeError("Refusing a different database server")
                    return
            except OperationalError:
                time.sleep(0.2)
        raise RuntimeError("Temporary PostgreSQL is unreachable on loopback")
    finally:
        engine.dispose()


@contextmanager
def isolated_postgres(env):
    linux = ["wsl.exe", "-d", "Ubuntu", "--exec"] if os.name == "nt" else []
    user = subprocess.check_output([*linux, "id", "-u"], env=env, stderr=subprocess.DEVNULL)
    if user.strip() == b"0":
        raise RuntimeError("Run pg_virtualenv as an ordinary user")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = [
        *linux, "env", f"PGPORT={port}", "pg_virtualenv", "-t", "-v", "16",
        "-o", "listen_addresses=localhost", "python3", "-c", CHILD,
    ]
    with subprocess.Popen(
        command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as server:
        try:
            for line in server.stdout:
                if line.startswith(b"SPUR_TEST "):
                    actual, user, password, name, directory = json.loads(line.split(b" ", 1)[1])
                    break
            else:
                raise RuntimeError("Could not start PostgreSQL 16 with pg_virtualenv")
            if int(actual) != port or port == 5432:
                raise RuntimeError("Unexpected PostgreSQL port")
            url = URL.create(
                "postgresql+psycopg", username=user, password=password,
                host="127.0.0.1", port=port, database=name,
            )
            verify_loopback(url, directory)
            yield url
        finally:
            # EOF releases the child. pg_virtualenv then stops and removes its own cluster.
            server.communicate(timeout=30)
            if server.returncode:
                raise RuntimeError("pg_virtualenv exited unsuccessfully")


def main():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PG", "SPUR_"))}
    env["PYTHONPATH"] = str(ROOT / "src")
    with isolated_postgres(env) as url:
        env["SPUR_TEST_DATABASE_URL"] = url.render_as_string(hide_password=False)
        result = subprocess.run(
            [sys.executable, "-m", "pytest", *sys.argv[1:]], cwd=ROOT, env=env,
        )
        return result.returncode


if __name__ == "__main__":
    sys.exit(main())
