"""Offline, unprivileged containers, with a hard deadline for the entire stdio exchange."""

import os
import subprocess
from concurrent.futures import Future
from contextlib import suppress
from threading import Thread
from time import monotonic
from uuid import uuid4

DOCKER = ["wsl.exe", "-d", "Ubuntu", "--cd", "/", "--", "docker"] if os.name == "nt" else ["docker"]


def run(image, args, exchange, setup_error, *, seconds=25, cancelled=None):
    name = "spur-analysis-" + uuid4().hex
    env = {k: v for k, v in os.environ.items() if not k.startswith("SPUR_")}
    cpu = "12:15" if seconds <= 25 else "90:95"
    command = [*DOCKER, "run", "--pull=never", "--rm", "--name", name, "--interactive", "--network=none",
               "--read-only", "--user=65534:65534", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--cpus=1", "--pids-limit=24", "--memory=640m", "--memory-swap=640m", "--ulimit=cpu=" + cpu,
               "--tmpfs=/tmp:rw,noexec,nosuid,size=64m", "--workdir=/tmp", "--log-driver=none",
               "-e", "MPLBACKEND=Agg", "-e", "MPLCONFIGDIR=/tmp", "-e", "OPENBLAS_NUM_THREADS=1",
               "-e", "OMP_NUM_THREADS=1", image, *args]
    result = Future()

    def communicate():
        try:
            result.set_result(exchange(process.stdin, process.stdout))
        except Exception as exc:
            result.set_exception(exc)
        finally:
            with suppress(OSError):
                process.stdin.close()

    try:
        with subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as process:
            done = False
            thread = Thread(target=communicate, daemon=True)
            thread.start()
            deadline = monotonic() + seconds
            try:
                while process.poll() is None:
                    if cancelled and cancelled():
                        raise ValueError("已停止本次计算。")
                    if monotonic() > deadline:
                        raise ValueError("工具运行超时，请缩小计算规模。")
                    if result.done() and result.exception():
                        result.result()
                    try:
                        process.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        pass
                done = True
                if process.returncode in (125, 126, 127):
                    raise ValueError(setup_error)
                if process.returncode:
                    raise ValueError("工具未能正常退出，请核对参数与资源用量。")
                return result.result(timeout=3)
            finally:
                if not done:
                    process.kill()
                    with suppress(OSError, subprocess.SubprocessError):
                        subprocess.run([*DOCKER, "rm", "--force", name], env=env, capture_output=True, timeout=5)
                thread.join(timeout=3)
    except (OSError, subprocess.SubprocessError):
        raise ValueError(setup_error) from None
