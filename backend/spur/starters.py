"""Curated, standalone Agent Skills folders. Never load personal configuration."""

from functools import cache
from pathlib import Path

from . import skill_packages
from .db import Problem

METHODS = Path(__file__).with_name("methods")

# Keys are stable across releases and independent of translated titles.
STARTERS = {
    "frame": ("frame-question", "从现象和分歧中挑出值得追问、会改变研究方向的问题。"),
    "hypotheses": ("rival-hypotheses", "提出能解释同一现象的不同机制，找出预测分叉的条件。"),
    "sources": ("trace-evidence", "追到原始观察，厘清来源重叠、反证和已有工作的边界。"),
    "critique": ("challenge-idea", "独立评价想法，找出最强反例与能保住核心价值的改法。"),
    "synthesize": ("synthesize-reviews", "比较独立意见，保留少数观点，提出有取舍的下一版假设。"),
}


def package(key, root=METHODS):
    data = STARTERS.get(key)
    if not data:
        raise Problem("未找到这份技能包。")
    return skill_packages.load(root / data[0])


@cache
def by_checksum():
    """Label only byte-identical versions, never a personal edit with the same slug."""
    return {package(key).checksum: key for key in STARTERS}


@cache
def catalog():
    """Describe the same packages for the desktop catalog and web templates."""
    entries = {}
    for key, (slug, description) in STARTERS.items():
        bundle = package(key)
        entries[key] = {
            "name": bundle.method.name,
            "slug": slug,
            "description": description,
            "category": "research",
            "scripts": sum(f.startswith("scripts/") and f.endswith(".py") for f in bundle.files),
        }
    return entries
