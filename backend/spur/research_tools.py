"""Read-only research tools use the same per-turn material grants as read_material."""

import json

from pydantic import ValidationError

from . import literature, tables
from .db import Problem, event, rows
from .materials import original

TOOLS = {
    "search_literature": (
        "跨文献检索",
        "检索获准的 PDF、文字、BibTeX 原文、Zotero 导出的 CSL JSON 或 RIS。保留各版本和原文位置，不联网。",
        literature.Search,
        literature.search,
    ),
    "inspect_tables": (
        "核对数据表",
        "检查 CSV、TSV 表头、缺失和数值列，按指定键对齐至多四份样本表。只统计，不改写原件。",
        tables.Inspect,
        tables.inspect,
    ),
}


def describe(tool):
    _, description, model, _ = TOOLS[tool]
    return {
        "name": tool,
        "description": description,
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        "inputSchema": model.model_json_schema(),
    }


def sources(db, identity, ids):
    scope = json.loads(identity["materials_json"])
    current = {
        row["material_id"]
        for row in rows(db, "SELECT material_id FROM grants WHERE chat_id=?", (identity["chat_id"],))
    }
    if not ids:
        ids = scope
    if not ids:
        raise Problem("本轮没有获准材料，请先向研究者索取所需原件。")
    if len(set(ids)) != len(ids) or set(ids) - (set(scope) & current):
        raise Problem("只能选择本轮仍获授权的材料版本，不能重复选择。")
    return (original(db, key) for key in ids)


def invoke(db, identity, tool, args):
    label, _, model, run = TOOLS[tool]
    try:
        form = model.model_validate(args)
    except ValidationError as exc:
        fields = "、".join(str(err["loc"][0]) for err in exc.errors() if err["loc"])
        raise Problem(f"请核对{label}的参数和范围。{fields[:200]}") from exc
    result = run(form, sources(db, identity, form.ids))
    returned = {hit["id"] for hit in result.get("results", [])}
    for source in result["scope"]:
        if tool == "inspect_tables":
            detail = f"{source['rows']} 条数据，{source['column_count']} 列"
            if "key_summary" in source:
                keys = source["key_summary"]
                detail += f"。按 {'、'.join(keys['keys'])} 核对，{keys['distinct']} 个不同键"
            if "alignment" in result:
                detail += f"，共用 {result['alignment']['common_keys']} 个"
            returned.add(source["id"])
        else:
            detail = source.get("skipped") or f"命中 {source['matched']} / {source['searched']} 项"
            detail += f"。检索词 {'、'.join(form.terms)}"
        event(
            db,
            identity["id"],
            "read" if source["id"] in returned else "search",
            label + " · " + source["name"],
            f"{detail}。SHA-256 {source['sha256']}",
            source["id"],
        )
    return result
