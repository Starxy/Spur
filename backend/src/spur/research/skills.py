"""Read-only, versioned method notes. No permission is obtained from Markdown."""

import os
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str
    digest: str

    def card(self):
        return {"name": self.name, "description": self.description, "digest": self.digest}


def load(directory):
    root = Path(directory).resolve(strict=True)
    skills = {}
    for file in sorted(root.glob("*/SKILL.md")):
        if (file.is_symlink() or file.parent.is_symlink() or not file.resolve().is_relative_to(root)
                or not file.is_file() or file.stat().st_size > 16384):
            raise ValueError("方法说明必须是技能目录内的普通文件，最大 16 KiB。")
        content = file.read_bytes()
        text = content.decode("utf-8-sig").replace("\r\n", "\n")
        header, sep, body = text[4:].partition("\n---\n")
        if not text.startswith("---\n") or not sep or not body.strip() or len(body.strip()) > 2400 or "\0" in text:
            raise ValueError("请提供 YAML 头和最多 2400 字的方法说明。")
        meta = yaml.safe_load(header)
        name = file.parent.name
        if (not isinstance(meta, dict) or meta.get("name") != name or len(name) > 64
                or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)
                or not isinstance(meta.get("description"), str) or not 1 <= len(meta["description"].strip()) <= 300):
            raise ValueError("技能名称应与目录相同，并提供不超过 300 字的说明。")
        if len(skills) >= 16:
            raise ValueError("单个目录最多允许 16 份方法说明。")
        skills[name] = Skill(name, meta["description"].strip(), body.strip(), sha256(content).hexdigest())
    return skills


LIBRARY = load(Path(__file__).with_name("methods"))
if directory := os.getenv("SPUR_SKILLS_DIR"):
    extra = load(directory)
    if extra.keys() & LIBRARY.keys():
        raise ValueError("外部方法不能覆盖内置方法。")
    LIBRARY.update(extra)


def versions():
    return {k: s.digest for k, s in LIBRARY.items()}


def unread(observations):
    read = {obs["query"]["name"] for obs in observations.values() if obs["query"]["tool"] == "read_skill"}
    return {k: s.description for k, s in LIBRARY.items() if k not in read}
