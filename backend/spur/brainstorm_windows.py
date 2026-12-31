"""Windows launcher for the pinned scientific-brainstorming CLIs, outside their package."""

import os
import runpy
import stat
import sys
from pathlib import Path


def private_mode(fd, mode):
    # Windows files inherit their ACL from Spur's private outputs directory.
    # Match the native chmod used by hypothesis-generation, without pretending
    # Windows exposes Unix mode bits. Only accept the newly created output.
    info = os.fstat(fd)
    if mode != 0o600 or info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
        raise PermissionError("Expected a regular, private output file")
    root = Path.cwd() / "outputs"
    if root.resolve() == root:
        for path in root.iterdir():
            if os.path.samestat(info, path.lstat()):
                os.chmod(path, mode)
                return
    raise PermissionError("Write the JSON file directly under outputs/")


if __name__ == "__main__":
    if os.name == "nt" and not hasattr(os, "fchmod"):
        os.fchmod = private_mode
    sys.argv = sys.argv[1:]
    sys.path.append(str(Path(sys.argv[0]).resolve().parent))
    runpy.run_path(sys.argv[0], run_name="__main__")
