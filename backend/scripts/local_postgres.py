"""Linux child for the local workbench. One private cluster, never a system database."""

import fcntl
import json
import os
import re
import secrets
import stat
import subprocess
import sys
from pathlib import Path


def main():
    if not stat.S_ISFIFO(os.fstat(sys.stdout.fileno()).st_mode):
        raise SystemExit("Run this helper through scripts/workbench.py.")
    if os.getuid() == 0:
        raise SystemExit("Use an ordinary Ubuntu user for the R17 workbench.")
    os.umask(0o077)
    port = int(sys.argv[1])
    if len(sys.argv) != 3 or not re.fullmatch("r17|trials|work-[a-z0-9][a-z0-9-]{0,23}", sys.argv[2]):
        raise SystemExit("Invalid local workbench profile.")
    profile = sys.argv[2] + "-demo"
    home = Path.home() / ".local/share/spur" / profile
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if home.is_symlink() or home.stat().st_uid != os.getuid() or home.stat().st_mode & 0o077:
        raise SystemExit("The R17 directory must be private to the current user.")
    lock = (home / "workbench.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("The R17 workbench is already running.")
    pg = Path("/usr/lib/postgresql/16/bin")
    data = home / "data"
    secret = home / "cluster.key"
    user = "spur_demo"
    if not data.exists() and not secret.exists():
        with secret.open("x") as output:
            output.write(secrets.token_urlsafe(36))
    if not secret.is_file() or secret.is_symlink() or secret.stat().st_mode & 0o077:
        raise SystemExit("Missing or unsafe private R17 database key.")
    if not data.exists():
        subprocess.run([
            pg / "initdb", "-D", data, "-U", user, "-E", "UTF8", "--locale=C.UTF-8",
            "--auth=scram-sha-256", f"--pwfile={secret}",
        ], check=True, stdout=subprocess.DEVNULL)
    if data.is_symlink() or (data / "PG_VERSION").read_text().strip() != "16":
        raise SystemExit("Refusing an unknown R17 cluster.")
    options = (
        f"-h 127.0.0.1 -p {port} -k '' -c log_min_error_statement=panic "
        "-c log_parameter_max_length_on_error=0 -c shared_buffers=32MB"
    )
    control = [pg / "pg_ctl", "-D", data, "-w", "-t", "30"]
    subprocess.run(
        [*control, "-l", home / "postgres.log", "-o", options, "start"],
        stdout=subprocess.DEVNULL, check=True,
    )
    try:
        # Anonymous parent pipe. Nothing here belongs in terminal output or argv.
        print(json.dumps([user, secret.read_text(), str(data)]), flush=True)
        sys.stdin.readline()
    finally:
        subprocess.run([*control, "-m", "fast", "stop"], stdout=subprocess.DEVNULL, check=True)


if __name__ == "__main__":
    main()
