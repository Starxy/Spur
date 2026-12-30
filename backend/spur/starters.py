"""Curated, standalone Agent Skills folders. Never load personal configuration."""

from functools import cache
from pathlib import Path

from . import skill_packages
from .db import Problem

# Keys are stable across releases and independent of translated titles.
STARTERS = {
    "office": (
        "office-delivery",
        "整理可编辑的 Word 报告与 Excel 工作簿，按原类型保留编号、数值和空值。",
    ),
    "decide": ("decision-matrix", "先筛硬条件，再比较多项指标，明确缺值和需要权衡的方案。"),
    "deliver": ("check-delivery", "交回前按清单核对文件、行数、字数和字面要求，列出遗漏。"),
    "summary": ("summarize-table", "逐组计算合计和均值，分别列出缺失、无效与无法分组的行。"),
    "compare": ("compare-revisions", "标出两份文件的改动位置，区分措辞、数值和适用范围的变化。"),
    "schedule": ("work-schedule", "按工作日和任务依赖计算最早交期，找出不能延迟的环节。"),
    "evidence": (
        "evidence-budget",
        "固定每篇的摘录预算，逐篇对比新增和丢失的证据，定位需要回查的原句。",
    ),
    "question": ("research-question", "比较两种竞争解释，提出可改变建议的最小验证。"),
    "map": ("evidence-map", "从最接近的先例和反例判断研究空白，分清文献版本与独立数据来源。"),
    "feasibility": ("data-feasibility", "核对资源、权限和字段，复算两种测量的共同人数及事件数。"),
    "protocol": ("study-protocol", "选择主问题与最小对照，设计验证、评价指标和停止条件。"),
    "quantity": ("quantity-check", "核对推导中各项的单位和幂次，换算到目标单位后复查符号和界限。"),
    "contrast": ("prediction-contrast", "按分辨率和预算比较观测条件，列出能区分的假设对和盲区。"),
    "literature": ("literature-evidence", "合并多份题录，找出摘要不同的版本，逐项核对独立证据。"),
    "claim": ("claim-evidence", "判断论文原文能否回答具体问题，定位直接依据、反例和必需的限定。"),
    "coverage": ("sample-coverage", "对齐不同表格中的同次观测，定位未配对、重复和无效的读数。"),
    "brief": ("meeting-brief", "梳理判据、分歧、前次决定与本次证据的变化。"),
    "experiment": ("experiment-replay", "按数据划分和随机种子比较多次运行，检查改善的方向和幅度。"),
    "writing": ("manuscript-review", "把每条审稿意见对应到原句、证据和可替换的正文。"),
}

GENERAL = {"decide", "deliver", "summary", "compare", "schedule", "office"}

# Exact packages shipped before the terminology update (6ffc044). Only use
# this map to present the catalog, never to install, run or grant a version.
PREVIOUS = {
    "4d457b632ad052de854b6b69337c769152feca415a351ad71a0d2bf5ce8a3fa7": "evidence",
    "9207b71a84e4a77d72ce1e18af38c8614a8a16fba1ae5d54927c3134c11c2f55": "map",
    "a33e69040767b815f678edcd31694515065e51ccaa3e83e259b666851ce926b7": "feasibility",
    "1b86db794e3b8840bf6e748afb84c5c453581e4acba259c9ade1dcc1ad21aa86": "brief",
}


def package(key):
    if key not in STARTERS:
        raise Problem("未找到这份技能包。")
    return skill_packages.load(Path(__file__).with_name("methods") / STARTERS[key][0])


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
            "category": "general" if key in GENERAL else "research",
            "scripts": sum(f.startswith("scripts/") and f.endswith(".py") for f in bundle.files),
        }
    return entries
