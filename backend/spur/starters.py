"""Curated, standalone Agent Skills folders. Never load personal configuration."""

from functools import cache
from pathlib import Path

from . import skill_packages
from .db import Problem

METHODS = Path(__file__).with_name("methods")

# Keys are stable across releases and independent of translated titles.
STARTERS = {
    "synthesis": ("research-synthesis", "制定检索方案，辨别文献版本，核对主张、独立证据与反例。"),
    "design": ("research-design", "把问题转成可证伪的假设，评估数据可行性并设计验证方案。"),
    "analysis": ("analysis-reproduction", "审计数据与样本，核对统计口径，按实验条件复跑并解释差异。"),
    "revision": ("manuscript-revision", "从论证、证据和版本差异入手修订稿件，逐条回复审稿意见。"),
    "reporting": ("research-briefing", "组织组会或阶段汇报，说明进展、证据、分歧与下一步决定。"),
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
    """Describe all restorable folders, including the ones without a web template."""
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
