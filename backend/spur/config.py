"""Paths used only by the V2 process. Never set global environment variables."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Paths:
    root: Path
    codex: Path
    home: Path | None = None
    desktop: bool = False

    @classmethod
    def local(cls):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
        root = base / "SpurV2"
        # Keep the dedicated login created before V2, without moving or copying credentials.
        previous = base / "Spur" / "runtime-prototype" / "codex-profile"
        profile = root / "codex-profile"
        if not profile.exists() and previous.is_dir():
            profile = previous
        return cls(root, profile, Path.home() / ".spur")

    @property
    def skills(self) -> Path:
        # Synthetic profiles and benchmarks never default to a personal directory.
        return (self.home or self.root / "home") / "skills"

    @property
    def database(self) -> Path:
        return self.root / "workbench.sqlite3"

    def prepare(self):
        if self.root.absolute() != self.root.resolve():
            raise RuntimeError("V2 数据目录不能经过符号链接或联接点。")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)


FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "dist"
PORT = 8865
DEFAULT_MODELS = {"codex": "gpt-6.2-sol", "agy": "gemini-4-hydrogen"}
EFFORT = "high"


def model_option(runtime, key, name):
    default = key == DEFAULT_MODELS[runtime]
    return {"id": key, "name": name, "default": default, "effort": EFFORT if default else None}
