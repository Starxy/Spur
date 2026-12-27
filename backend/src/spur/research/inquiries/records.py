"""Data supplied by a tool and judgments supplied by a caller have different provenance."""

import json
import math
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from spur.research import Model
from spur.research.inquiries import graph, sandbox, tables
from spur.validation import Identifier, Question


class Mark(Model):
    source: Identifier
    line: int = Field(ge=1)
    excerpt: Annotated[Question, Field(max_length=400)]
    label: Annotated[Question, Field(max_length=64)]
    note: Annotated[Question, Field(max_length=240)]


class Annotate(Model):
    tool: Literal["annotate"]
    items: list[Mark] = Field(min_length=1, max_length=16)


def annotate(query, seen):
    passages = graph.passages(seen)
    rows, used = [], set()
    for mark in query["items"]:
        key = mark["source"], mark["line"]
        if key not in passages:
            raise ValueError("标注位置未完整查阅。请先查阅原行或正文段落。")
        original = passages[key]
        if mark["excerpt"] not in original["quote"]:
            raise ValueError("引文与标注位置的原文不符。请逐字摘录该处的依据。")
        if key in used:
            raise ValueError("同一位置请合并为一条标注。")
        used.add(key)
        rows.append({**mark, **original})
    return graph.table_result("逐条标注.csv", {
        "source": "材料", "line": "原行或正文段号", "basis": "依据", "quote": "原文",
        "excerpt": "摘录", "label": "模型标注", "note": "判断依据与限制",
        **({"sha256": "论文版本 SHA-256"} if any("sha256" in row for row in rows) else {}),
    }, {"count": len(rows), "kind": "模型逐条标注，不能证明方法可复用"}, rows)


def _records(docs, key):
    for source, doc in docs.items():
        if doc.columns:
            if key not in doc.columns:
                raise ValueError(f"{source} 中没有指定的标识列。")
            records = ((line, dict(zip(doc.columns, cells, strict=True))) for line, cells in doc.rows)
        else:
            if key != "prefix":
                raise ValueError("纯文本请用 prefix 作键，每行由标识符、空格和正文组成。")
            records = ((n, dict(zip(("prefix", "text"), text.split(maxsplit=1))))
                       for n, text in enumerate(doc.lines, 1) if text.strip())
        keys = set()
        for line, row in records:
            if not doc.columns and "text" not in row:
                raise ValueError(f"{source} 第 {line} 行缺少标识或正文。")
            if not row[key].strip() or row[key] in keys or len(row[key]) > 96:
                raise ValueError(f"{source} 第 {line} 行标识为空、重复或过长。请选唯一键。")
            keys.add(row[key])
            yield source, line, row
        if not keys:
            raise ValueError(f"{source} 没有数据行。")


def _run_rule(code, rows):
    payload = json.dumps({"code": code, "rows": rows}, ensure_ascii=False).encode()
    try:
        reply = json.loads(sandbox.run_container(payload, cell=Path(__file__).with_name("rule_cell.py"), seconds=12))
        if not isinstance(reply, dict):
            raise TypeError
        if isinstance(reply.get("error"), str):
            raise ValueError("规则执行出错。请核对 transform(row) 和列名。" + reply["error"][:300].replace("\0", ""))
        values = reply["values"]
        if not isinstance(values, list) or len(values) != len(rows):
            raise TypeError
        for value in values:
            if (type(value) not in (str, bool, int, float) or len(str(value)) > 120 or "\0" in str(value)
                    or isinstance(value, float) and not math.isfinite(value)):
                raise TypeError
            str(value).encode()
        missing = reply["missing"]
        if not isinstance(missing, list) or len(missing) > 64:
            raise TypeError
        for pair in missing:
            if not isinstance(pair, list) or len(pair) != 2:
                raise TypeError
            index, field = pair
            if (type(index) is not int or not 0 <= index < len(rows) or not isinstance(field, str)
                    or len(field) > 64 or "\0" in field or field in rows[index]):
                raise TypeError
            field.encode()
        return values, missing
    except (json.JSONDecodeError, UnicodeError, RecursionError, KeyError, TypeError):
        raise ValueError("每条记录应返回一个不超过 120 字的标量，限文本、布尔值或有限数值。") from None


def output_counts(results):
    """Count observed rule outputs per source. Don't conflate booleans and integers."""
    groups = defaultdict(Counter)
    if len({type(row["value"]) for row in results}) != 1:
        return []
    for row in results:
        value = row["value"]
        label = ("是" if value else "否") if isinstance(value, bool) else str(value)
        groups[row["source"]][label] += 1
    return tables.distribution([
        {"source": source, "column": "规则输出", "rows": counts.total(), "uniqueKey": False,
         "blank": counts.get("", 0),
         "frequencies": [{"value": v, "count": n} for v, n in counts.items() if v]}
        for source, counts in groups.items()
    ])


def test_rule(docs, query):
    """Keep the correspondence between variants outside the model's process."""
    key, code = query["key"], query["code"]
    items = list(_records(docs, key))
    if not 2 <= len(items) <= 256:
        raise ValueError("每次规则检验需 2 至 256 条记录。")
    rows = [row for _, _, row in items]
    used = {r[key] for r in rows}
    aliases = {}
    for row in rows:
        value = row[key]
        if value not in aliases:
            alias = sha256(value.encode()).hexdigest()[:20]
            while alias in used:
                alias += "_"
            aliases[value] = alias
            used.add(alias)
    gaps = set()

    def run(order, *, rename=False):
        batch = [rows[i] for i in order]
        if rename:
            batch = [row | {key: aliases[row[key]]} for row in batch]
        values, missing = _run_rule(code, batch)
        for position, field in missing:
            gaps.add((items[order[position]][0], field))
        original = [None] * len(rows)
        for i, value in zip(order, values, strict=True):
            original[i] = value
        return original

    indices = list(range(len(rows)))
    base = run(indices)
    trials = {
        "renamed": run(indices, rename=True),
        "reordered": run(indices[::-1]),
        # A reversal leaves a middle record fixed and cannot reveal symmetric position lookups.
        "rotated": run(indices[1:] + indices[:1]),
        "repeated": run(indices),
    }

    def changed(left, right):
        return type(left) is not type(right) or left != right

    examples = []
    counts = dict.fromkeys(trials, 0)
    for i, (source, line, row) in enumerate(items):
        mismatches = [test for test, trial in trials.items()
                      if changed(base[i], trial[i])]
        for test in mismatches:
            counts[test] += 1
        if mismatches:
            examples.append({"source": source, "line": line, "key": row[key], "changed": mismatches})
    facts = {"tested": len(rows), "distinct": len({(type(v), v) for v in base}), "imageName": sandbox.IMAGE, **counts}
    facts["scope"] = ("tested 是实际检验的记录数。renamed、reordered、rotated、repeated 分别表示"
                      "换号、倒序、轮换和复跑后输出改变的记录数。0 表示该项检验未发现差异。")
    if examples:
        issue = ("原始输入重复运行的输出不一致，无法把差异归于编号或顺序。" if counts["repeated"]
                 else "相同内容换号、倒序或轮换位置后，部分输出不一致。请检查标识或顺序的影响。")
        return {"facts": facts, "rows": examples[:12], "omitted": max(0, len(examples) - 12),
                "error": issue + "未采纳分类表。"}
    facts["limit"] = ("所有输出相同，无法检验区分能力。" if facts["distinct"] == 1
                      else "本批材料通过原件复跑、换号、倒序和位置轮换。仍需在独立样本上核对结果是否正确。")
    if gaps:
        facts["missingReads"] = [{"source": source, "field": field} for source, field in sorted(gaps)[:12]]
        fields = "、".join(f"{item['source']} 的“{item['field']}”" for item in facts["missingReads"])
        facts["limit"] = f"规则读取了原件没有的字段，包括{fields}。请核实缺值处理。暂存结果表，未认定规则检验完成。"
    results = [{"source": s, "line": n, "key": row[key], "value": v}
               for (s, n, row), v in zip(items, base, strict=True)]
    if not gaps and facts["distinct"] > 1 and (counts_by_source := output_counts(results)):
        facts["distribution"] = counts_by_source
    output = graph.table_result("逐条计算.csv", {"source": "材料", "line": "行号", "key": "原标识", "value": "规则输出"},
                                facts, results)
    if not output.get("outputs"):
        raise ValueError("结果表超过 32 KiB，请减少输出长度或记录数量。")
    return output
