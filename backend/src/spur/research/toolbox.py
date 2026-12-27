"""Shared tool catalogue. A missing selection uses the preset. An empty one grants nothing."""

import os
from dataclasses import dataclass
from typing import Annotated

from pydantic import AfterValidator, Field

from spur.research import extensions, skills


@dataclass(frozen=True)
class Tool:
    label: str
    category: str
    description: str
    access: str = "本轮材料"
    produces: tuple[str, ...] = ()


CATALOG = {
    "read_skill": Tool("查阅方法", "研究方法", "按需读取已登记的技能说明。方法不提供数据，也不增加工具权限。", "只读说明"),
    "read": Tool("阅读原文", "材料与文献", "按行查看原文与位置。整张表完整返回时附小类别列的精确计数。"),
    "search": Tool("跨文件查找", "材料与文献", "查找同一编号、术语或原句在多份材料中的出现位置。"),
    "retrieve": Tool("检索相关段落", "材料与文献", "按问题和关键词给原文段落排序，查看命中词和上下文。"),
    "literature": Tool("检索公开文献", "材料与文献", "向 Europe PMC 发送检索词，取回题名、摘要和文献标识。", "联网查询"),
    "paper": Tool("阅读开放全文", "材料与文献", "从本轮检索到的开放论文中按关键词查阅正文段落。保留 PMCID 和段落位置。", "联网查询"),
    "inspect": Tool("检查数据结构", "数据分析", "一次核对多表的行数、列、缺失、唯一性和低基数列的频次分布。"),
    "align": Tool("按键对齐表格", "数据分析", "按共同标识符比对两张表，列出缺项、重复、取值变化和原行。"),
    "sql": Tool("SQL 查询", "数据分析", "在内存中关联表格、筛选样本、分组统计或计算窗口指标。"),
    "python": Tool("Python 分析", "数据分析", "用 pandas、SciPy、NetworkX 等分析数据和绘图，按版本保存代码、表格与笔记。", "离线容器", ("table", "plot")),
    "test_rule": Tool("检验逐条规则", "数据分析", "用同一 Python 函数检查原件复跑、换号、倒序和位置轮换。仅用于编号和顺序不影响判断的任务。", "五次离线计算", ("table", "checked_rule")),
    "analysis_job": Tool("后台 Python 计算", "数据分析", "将耗时分析排入独立队列，最多运行 120 秒。结果交回提交人，停止研究会取消计算。", "离线容器", ("table", "plot")),
    "diff": Tool("比较版本", "证据与复核", "逐段比较两份文本的新增、删除和改写，回到各自的原文。"),
    "annotate": Tool("逐条标注", "证据与复核", "对已读行或段落分别给出判断和限制，附原文生成表格。适合一次性的语义判断。", "本轮成果", ("table",)),
    "relations": Tool("整理候选关系", "证据与复核", "根据已读原行或开放论文段落标注关系和条件，生成带出处的候选表。", "本轮成果", ("table",)),
    "paths": Tool("检查关系路径", "证据与复核", "在候选关系中查找有向路径，同时标出同名对象属性不一致的连接。", "本轮成果", ("table",)),
    "recall": Tool("查阅团队证据", "证据与复核", "按证据编号取回本轮已查结果，复核同伴的依据和分析代码。", "本轮成果"),
}

def extension_entry(tool):
    return Tool(tool.label, "本机扩展", tool.description, "离线 MCP" if tool.argv is None else "离线 CLI")


EXTENSIONS = extensions.load(os.getenv("SPUR_MCP_CATALOG"))
EXTENSIONS.update(extensions.load_cli(os.getenv("SPUR_CLI_CATALOG")))
CATALOG.update({key: extension_entry(tool) for key, tool in EXTENSIONS.items()})
NETWORK = frozenset({"literature", "paper"})
COMMON = ["read", "search", "retrieve", "recall"]
PRESETS = {
    "lead": [*COMMON, "read_skill", "inspect", "align", "sql", "annotate", "paths"],
    "papers": [*COMMON, "read_skill", "diff", "annotate", "relations", "paths", "literature", "paper"],
    "data": [*COMMON, "read_skill", "inspect", "align", "sql", "diff", "python", "annotate", "test_rule"],
    "stats": [*COMMON, "read_skill", "inspect", "align", "sql", "python", "analysis_job", "annotate", "test_rule", "paths"],
    "review": [*COMMON, "read_skill", "diff", "align", "sql", "annotate", "relations", "paths"],
    "custom": COMMON,
}


def validate_names(names: list[str]) -> list[str]:
    if len(names) != len(set(names)) or not set(names) <= CATALOG.keys():
        raise ValueError("invalid tool selection")
    return names


ToolSelection = Annotated[list[str], Field(max_length=64), AfterValidator(validate_names)]


def selection(agent: dict) -> list[str]:
    override = agent.get("tools")
    if override is None:
        return PRESETS.get(agent["id"], COMMON)
    # A removed extension must never be resolved by name to a different version.
    return validate_names([k for k in override if k in CATALOG or not k.startswith(("mcp_", "cli_"))])


def catalog():
    return {
        "tools": [{"id": key, "label": spec.label, "description": spec.description,
                   "category": spec.category, "access": spec.access, "online": key in NETWORK,
                   "produces": list(spec.produces)}
                  for key, spec in CATALOG.items()],
        "presets": PRESETS,
        "skills": [s.card() for s in skills.LIBRARY.values()],
    }
