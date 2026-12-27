"""Start the local synthetic R17 workbench with its own PostgreSQL 16 data."""

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from sqlalchemy import URL

from run_tests import ROOT, verify_loopback
from spur.workbench import create_workbench

DIST = ROOT.parent / "frontend/dist"
STOP = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "Spur" / "stop-r17"


def worker_environment(base):
    """Keep the isolated database and pass the same local tool settings as the web app."""
    env = base.copy()
    for key in ("SPUR_MCP_CATALOG", "SPUR_CLI_CATALOG", "SPUR_SKILLS_DIR"):
        if value := os.getenv(key):
            env[key] = str(Path(value).resolve())
    if image := os.getenv("SPUR_ANALYSIS_IMAGE"):
        env["SPUR_ANALYSIS_IMAGE"] = image
    for key in ("SPUR_MODEL_PROVIDER", "SPUR_MODEL_BASE_URL", "SPUR_MODEL_NAME", "SPUR_MODEL_API_KEY"):
        if key in os.environ:
            env[key] = os.environ[key]
    return env


@contextmanager
def local_database(env, profile="r17"):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    script = Path(__file__).with_name("local_postgres.py").read_text(encoding="utf-8")
    linux = ["wsl.exe", "-d", "Ubuntu", "--exec"] if os.name == "nt" else []
    with subprocess.Popen(
        [*linux, "python3", "-c", script, str(port), profile], env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    ) as process:
        try:
            line = process.stdout.readline()
            if not line:
                raise SystemExit("Could not start the private PostgreSQL 16 cluster.")
            user, password, directory = json.loads(line)
            url = URL.create(
                "postgresql+psycopg", username=user, password=password, host="127.0.0.1",
                port=port, database="postgres",
            )
            verify_loopback(url, directory)
            yield url.render_as_string(hide_password=False)
        finally:
            process.communicate(timeout=40)


def stop_time(path):
    return path.stat().st_mtime_ns if path.exists() else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true", help="Isolate the demo database, assets and stop signal.")
    modes.add_argument("--profile", help="Use a separate local workbench and data directory.")
    parser.add_argument("--stop", action="store_true")
    args = parser.parse_args()
    if args.profile is not None and not re.fullmatch("[a-z0-9][a-z0-9-]{0,23}", args.profile):
        parser.error("Invalid workbench profile name.")
    profile = f"work-{args.profile}" if args.profile else "trials" if args.demo else "r17"
    stop = STOP.with_name(f"stop-{profile}")
    dist = DIST if profile == "r17" else ROOT.parent / "frontend/build" / profile
    if args.stop:
        stop.parent.mkdir(exist_ok=True, parents=True)
        stop.touch()
        return
    if not (dist / "index.html").is_file():
        raise SystemExit("Run npm run build in frontend/ first.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", args.port))
    os.environ["SPUR_ENV"] = "development"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PG", "SPUR_"))}
    started = stop_time(stop)
    with local_database(env, profile) as url:
        env.update(SPUR_ENV="development", SPUR_DATABASE_URL=url, PYTHONPATH=str(ROOT / "src"))
        for action in [("alembic", "upgrade", "head"), ("spur.seed_dev", "--project", "R17")]:
            subprocess.run([sys.executable, "-m", *action], cwd=ROOT, env=env, check=True, timeout=45)
        app = create_workbench(url, args.port, dist)
        server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False,
        ))
        worker = subprocess.Popen(
            [sys.executable, "-m", "spur.worker", "--accept-reports", "--team-reviews"],
            cwd=ROOT, env=worker_environment(env), stdin=subprocess.DEVNULL,
        )
        finished = threading.Event()

        def supervise():
            while not finished.wait(0.5):
                if stop_time(stop) != started or worker.poll() is not None:
                    server.should_exit = True
                    return

        try:
            threading.Thread(target=supervise, daemon=True).start()
            server.run()
            if worker.poll() is not None:
                raise SystemExit("The local report worker stopped unexpectedly.")
        finally:
            finished.set()
            if worker.poll() is None:
                worker.terminate()
            worker.wait(timeout=10)


if __name__ == "__main__":
    main()
