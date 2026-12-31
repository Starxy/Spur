"""Pinned upstream skills. Spur metadata lives outside the original folders."""

import tomllib
from functools import cache
from pathlib import Path

from . import skill_packages
from .db import Problem

METHODS = Path(__file__).with_name("methods")
LOCK = tomllib.loads(Path(__file__).with_name("upstream.toml").read_text("utf-8"))
STARTERS = LOCK["skills"]
BY_CHECKSUM = {item["sha256"]: key for key, item in STARTERS.items()}


def package(key, root=METHODS):
    spec = STARTERS.get(key)
    if not spec:
        raise Problem("未找到这份技能包。")
    bundle = skill_packages.load(root / spec["slug"])
    if bundle.ignored or bundle.checksum != spec["sha256"]:
        raise Problem(f"内置技能 {bundle.slug} 的文件与上游清单不符，请核对安装包。")
    return bundle


def group(keys, *, related=False):
    """Resolve CCFA's reciprocal preflight once, retaining the declared order."""
    result = list(dict.fromkeys(keys))
    for key in result:
        spec = STARTERS[key]
        for other in (*spec.get("requires", ()), *(spec.get("related", ()) if related else ())):
            if other not in result:
                result.append(other)
    return tuple(result)


def dependencies(key, *, related=False):
    return [STARTERS[k]["slug"] for k in group((key,), related=related) if k != key]


def metadata(checksum):
    """Only a complete pinned bundle receives the upstream attribution and links."""
    key = BY_CHECKSUM.get(checksum)
    if not key:
        return {}
    spec = STARTERS[key]
    source = LOCK["sources"][spec["source"]]
    return {
        "starter": key,
        "category": "research",
        "display_name": spec["title"],
        "short_description": spec["description"],
        "upstream": source["repo"] + "@" + source["commit"][:12],
        "required_slugs": dependencies(key),
        "related_slugs": dependencies(key, related=True),
    }


@cache
def catalog():
    """Keep localized labels out of SKILL.md, saved snapshots and exported ZIPs."""
    entries = {}
    for key, spec in STARTERS.items():
        bundle = package(key)
        entries[key] = {
            "name": bundle.method.name,
            "title": spec["title"],
            "slug": bundle.slug,
            "description": spec["description"],
            "dependencies": dependencies(key),
            "category": "research",
            "scripts": sum(f.startswith("scripts/") and f.endswith(".py") for f in bundle.files),
        }
    return entries
