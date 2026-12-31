"""Read-only research tools use the same per-turn material grants as read_material."""

import json

from pydantic import ValidationError

from . import library, literature, tables
from .db import Problem, encode, event, new_id, now, one, rows
from .materials import digest, original

TOOLS = {
    "search_library": (
        "资料检索",
        "跨本次课题委托的附件和资料集查找原文。省略 terms 可翻阅授权目录。用结果 id 和 start 查阅原件。",
        library.Search,
        library.search,
    ),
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


def authorized(db, identity, ids):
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
    return ids


def parse(label, model, args):
    """Give actionable hints from a trusted model, never echo argument data."""
    try:
        return model.model_validate(args)
    except ValidationError as exc:
        fields = {err["loc"][0] for err in exc.errors(include_input=False) if err["loc"]}
        hints = [
            f"{key} 需要调整。{field.description or ''}"
            for key, field in model.model_fields.items()
            if key in fields
        ]
        if fields - model.model_fields.keys():
            hints.append(
                "请去掉工具定义中没有的参数。可用字段为 " + "、".join(model.model_fields) + "。"
            )
        raise Problem(f"{label}未执行。" + "".join(hints)[:400]) from exc


def evaluate(db, identity, tool, args):
    label, _, model, run = TOOLS[tool]
    form = parse(label, model, args)
    if tool == "search_library":
        return form, run(db, form, authorized(db, identity, form.ids))
    # An unqualified literature query retains its original, bounded scope.
    # A library edition may be requested explicitly after locating it.
    ids = form.ids
    if not ids and (extra := set(json.loads(identity["member_json"]).get("library", ()))):
        ids = [key for key in json.loads(identity["materials_json"]) if key not in extra]
        if not ids:
            raise Problem("本轮只有资料集。请先用 search_library 检索，再通过 ids 指定版本。")
    ids = authorized(db, identity, ids)
    return form, run(form, (original(db, key) for key in ids))


def summary(tool, form, result):
    items = result["scope"]
    if tool == "search_library":
        if not form.terms:
            return f"授权目录 · {len(items)} 份"
        return f"检索 {len(items)} 份，命中 {result['total_hits']} 份 · " + "、".join(form.terms)[:96]
    if tool == "search_literature":
        skipped = sum("skipped" in s for s in items)
        coverage = f"检索 {len(items) - skipped} 份，命中 {result['total_hits']} 项"
        if skipped:
            coverage += f"，跳过 {skipped} 份"
        return coverage + " · " + "、".join(form.terms)[:96]
    if info := result.get("alignment"):
        text = f"{len(items)} 张表共用 {info['common_keys']} 个键，其中 {info['one_to_one_keys']} 个一一对应"
        if values := result.get("measurements"):
            text += f"，{values['finite_keys']} 组数值齐全"
        return text
    return f"{len(items)} 张表，共 {sum(s['rows'] for s in items)} 条记录"


def record(db, identity, tool, form, result):
    authorized(db, identity, [s["id"] for s in result["scope"]])
    payload = encode({"tool": tool, "query": form.model_dump(), "result": result})
    checksum = digest(payload.encode())
    previous = db.execute(
        "SELECT id FROM research_runs WHERE turn_id=? AND tool=? AND sha256=?",
        (identity["id"], tool, checksum),
    ).fetchone()
    returned_result = dict(result)
    if tool == "search_library":
        returned_result.pop("scope")
    if previous:
        return {**returned_result, "receipt": previous["id"]}
    key = new_id()
    db.execute(
        "INSERT INTO research_runs VALUES(?,?,?,?,?,?,?)",
        (key, identity["id"], tool, summary(tool, form, result), payload, checksum, now()),
    )
    label = TOOLS[tool][0]
    if tool == "search_library":
        event(db, identity["id"], "search", label, summary(tool, form, result))
        for hit in result["results"]:
            if hit["field"] == "text":
                event(
                    db,
                    identity["id"],
                    "read",
                    label + " · " + hit["name"],
                    f"第 {hit['line']} 行 · offset {hit['start']} · SHA-256 {hit['sha256']}",
                    hit["id"],
                )
        return {**returned_result, "receipt": key}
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
    return {**result, "receipt": key}


def detail(db, key):
    saved = one(db, "SELECT * FROM research_runs WHERE id=?", (key,))
    payload = saved.pop("payload_json")
    if digest(payload.encode()) != saved["sha256"]:
        raise Problem("研究记录校验失败，请核对当次工作。")
    return {**saved, **json.loads(payload)}
