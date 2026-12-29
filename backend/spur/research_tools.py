"""Read-only research tools use the same per-turn material grants as read_material."""

import json

from pydantic import ValidationError

from . import literature
from .db import Problem, event, rows
from .materials import original

TOOLS = {
    "search_literature": (
        "跨文献检索",
        "检索获准的 PDF、文字、BibTeX 原文、Zotero 导出的 CSL JSON 或 RIS。保留各版本和原文位置，不联网。",
        literature.Search,
        literature.search,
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
    returned = {hit["id"] for hit in result["results"]}
    for source in result["scope"]:
        detail = source.get("skipped") or f"命中 {source['matched']} / {source['searched']} 项"
        event(
            db,
            identity["id"],
            "read" if source["id"] in returned else "search",
            label + " · " + source["name"],
            f"{detail}。检索词 {'、'.join(form.terms)}。SHA-256 {source['sha256']}",
            source["id"],
        )
    return result
