"""A read-only CPython standard library for the existing Windows sandbox.

Build from the interpreter used to install Spur. Do not mount its installation,
the user's site-packages, or the backend virtual environment in the sandbox.
"""

import json
import os
import shutil
import socket
import sys
import tempfile
import zipfile
from contextlib import suppress
from pathlib import Path

from filelock import FileLock

from .db import Problem
from .materials import digest
from .workspace import directory, regular

VERSION = f"{sys.version_info.major}{sys.version_info.minor}"
STEM = f"python{VERSION}"
BRAINSTORM_LAUNCHER = Path(__file__).with_name("brainstorm_windows.py")
EXCLUDED = {
    "site-packages",
    "test",
    "idlelib",
    "tkinter",
    "venv",
    "ensurepip",
    "turtledemo",
    "lib2to3",
    "__pycache__",
}


def build(folder, base):
    names = ["python.exe", "python3.dll", STEM + ".dll", "vcruntime140.dll", "vcruntime140_1.dll"]
    sources = [base / name for name in names if (base / name).is_file()]
    sources.extend(
        item
        for item in (base / "DLLs").iterdir()
        if item.suffix.lower() in {".dll", ".pyd"}
        and not item.name.startswith(("_test", "_tk", "tk", "tcl", "winsound"))
    )
    for src in sources:
        if not regular(src):
            raise Problem("Python 运行文件不能使用链接。")
        (folder / src.name).write_bytes(src.read_bytes())
    with zipfile.ZipFile(
        folder / (STEM + ".zip"), "w", zipfile.ZIP_DEFLATED, compresslevel=1
    ) as archive:
        for root, dirs, files in os.walk(base / "Lib"):
            dirs[:] = [d for d in dirs if d not in EXCLUDED and not Path(root, d).is_junction()]
            for name in files:
                if not name.endswith(".py"):
                    continue
                file = Path(root, name)
                if not regular(file):
                    raise Problem("Python 标准库不能使用链接。")
                archive.write(file, file.relative_to(base / "Lib").as_posix())
    (folder / (STEM + "._pth")).write_text(f"{STEM}.zip\n.\n", "ascii")
    checksums = {p.name: digest(p.read_bytes()) for p in folder.iterdir()}
    (folder / "manifest.json").write_text(json.dumps(checksums), encoding="utf-8")


def verify(folder):
    manifest = folder / "manifest.json"
    if not regular(manifest):
        raise Problem("实验环境缺少文件清单。")
    try:
        checksums = json.loads(manifest.read_bytes())
    except ValueError as exc:
        raise Problem("实验环境校验清单损坏。") from exc
    files = set(folder.iterdir()) - {manifest}
    if (
        not isinstance(checksums, dict)
        or "python.exe" not in checksums
        or {p.name for p in files} != set(checksums)
        or any(not regular(p) or digest(p.read_bytes()) != checksums[p.name] for p in files)
    ):
        raise Problem("实验环境文件发生变化，请检查本机专用环境。")
    return folder / "python.exe"


def prepare(paths):
    if os.name != "nt" or VERSION != "312":
        raise Problem("Python 实验需要 Windows 和 Python 3.12。")
    root = directory(paths.root, "environments")
    version = ".".join(map(str, sys.version_info[:3]))
    target = root / f"python-{version}-v1"
    with FileLock(root / "python.lock", timeout=45):
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=root, prefix="prepare-") as temp:
                folder = directory(Path(temp), "python")
                build(folder, Path(sys.base_prefix).resolve())
                folder.rename(target)
        if target.resolve() != target.absolute():
            raise Problem("实验环境不得经过链接。")
        return verify(target)


def native_binaries(paths, env):
    """Locate tool installations without making every Windows PATH entry readable."""
    if os.name != "nt":
        return []
    directories = []
    path = env.get("PATH", "")
    python = shutil.which("python.exe", path=path)
    folder = Path(python).resolve().parent if python else None
    if (
        folder
        and (folder / "python3.dll").is_file()
        and (folder / "Lib/encodings/__init__.py").is_file()
        and not any(
            p.is_relative_to(folder) for p in (Path.home(), paths.root, paths.codex, paths.skills)
        )
    ):
        directories.append(folder)
    else:
        # An app execution alias or an arbitrary shim is not a CPython install.
        # Keep the rest of the native tools available if the fallback is unavailable.
        with suppress(Problem, OSError):
            directories.append(prepare(paths).parent)
    # Scoop exposes a shared shims folder. Mount only uv's own installation.
    uv = shutil.which("uv.exe", path=path)
    if uv and Path(uv).parent.name.casefold() == "shims":
        tool = Path(uv).parent.parent / "apps" / "uv" / "current"
        if (tool / "uv.exe").is_file() and tool.resolve().parent == tool.parent.resolve():
            directories.append(tool.resolve())
    if directories:
        env["PATH"] = os.pathsep.join([*(str(p) for p in directories), path])
    return directories


def command(exe, script, *, skill_args=None, brainstorm=False):
    command = [str(exe), "-I", "-B", "-S", "-X", "utf8"]
    if skill_args is None:
        return [*command, str(script)]
    if brainstorm and os.name == "nt":
        return [*command, "-c", BRAINSTORM_LAUNCHER.read_text("utf-8"), str(script), *skill_args]
    # Isolated Python ignores the script directory. Allow imports only from
    # this frozen helper directory in addition to the bundled standard library.
    bootstrap = (
        "import runpy,sys,os; sys.argv=sys.argv[1:]; "
        "sys.path.append(os.path.dirname(sys.argv[0])); "
        "runpy.run_path(sys.argv[0],run_name='__main__')"
    )
    return [*command, "-c", bootstrap, str(script), *skill_args]


def probe(rpc, folder, exe):
    script = folder / "experiment.py"
    # Use a fresh listener owned by this check, never a port belonging to another app.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        script.write_text(
            "import os, socket\nfrom pathlib import Path\nfrom statistics import fmean\n"
            "if any(k in os.environ for k in ('SPUR_TICKET','SPUR_DB','SPUR_EXEC_HOME','CODEX_HOME','OPENAI_API_KEY','HTTPS_PROXY')): raise RuntimeError()\n"
            "try: Path('../outside.txt').read_bytes()\n"
            "except OSError: pass\nelse: raise RuntimeError()\n"
            "try: Path('root.txt').write_text('x')\n"
            "except OSError: pass\nelse: raise RuntimeError()\n"
            f"try: socket.create_connection(('127.0.0.1', {port}), timeout=1.5).close()\n"
            "except OSError: pass\nelse: raise RuntimeError()\n"
            "Path('outputs/check.txt').write_text(str(fmean([1, 2, 3])))\n",
            "utf-8",
        )
        result = rpc.call(
            "command/exec",
            {
                "command": command(exe, script),
                "cwd": str(folder),
                "timeoutMs": 15000,
                "outputBytesCap": 512,
            },
        )
    if result["exitCode"] != 0 or (folder / "outputs/check.txt").read_bytes() != b"2.0":
        raise Problem("Python 环境未通过读写、隔离与本机连接限制自检。")
