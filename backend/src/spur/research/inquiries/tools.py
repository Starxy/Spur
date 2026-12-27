"""Deterministic reads over a versioned in-memory document set, never paths or SQL."""

import re
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field

from spur.research import Model
from spur.research.inquiries.sources import Document
from spur.validation import Question

FieldName = Annotated[Question, Field(max_length=64)]
MAX_ROWS = 16


class Query(Model):
    source: str


class Read(Query):
    tool: Literal["read"]
    start: int = Field(ge=1)


class Search(Query):
    tool: Literal["search"]
    term: Annotated[Question, Field(max_length=80)]


class Compare(Query):
    tool: Literal["compare"]
    columns: list[FieldName] = Field(min_length=2, max_length=2)


class Summarize(Query):
    tool: Literal["summarize"]
    column: FieldName
    groupBy: str = Field(max_length=64)


class Count(Query):
    tool: Literal["count"]
    column: FieldName


class Ratio(Query):
    tool: Literal["ratio"]
    numerator: FieldName
    denominator: FieldName
    groupBy: str = Field(max_length=64)


Call = Read | Search | Compare | Summarize | Count | Ratio

DESCRIPTIONS = {
    "read": "从指定行 start（首行为 1）读一段原文，适合短文或查看样本。",
    "search": "逐行查找一个原文中可能出现的字词或编号 term，返回匹配的原行。",
    "compare": "从同一表格选两个数值列放入 columns。程序按表头顺序逐行算右列减左列，列出增、减、持平和缺失。",
    "summarize": "统计数值列 column 的有效数、总和、均值、最小值和最大值。比较不同对象或类别时，groupBy 必须选区分对象的列名。只有求全表总计时才填空串。",
    "count": "统计 column 列中每个不同取值出现多少次，包括空白。可核对重复与类别分布。",
    "ratio": "按 groupBy 分组（空串为整表），算分子列 numerator 合计占分母列 denominator 合计的百分比，同时给出分子均值。只计两列都有数且分母为正的行。",
}


def number(value: str) -> Decimal | None:
    raw = value.strip()
    if len(raw) > 32 or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,2})?", raw):
        return None
    return Decimal(raw)


def numeric_fields(doc):
    return [name for i, name in enumerate(doc.columns) if any(number(cells[i]) is not None for _, cells in doc.rows)]


def excerpt(doc, call):
    lines = doc.lines
    start = call.start if isinstance(call, Read) else 1
    if start > len(lines):
        raise ValueError("line not in source")
    term = call.term.casefold() if isinstance(call, Search) else ""
    matches = [(i, line) for i, line in enumerate(lines, 1) if i >= start and term in line.casefold()]
    rows, remaining = [], 1350
    for index, line in matches[:MAX_ROWS]:
        if remaining <= 0:
            break
        offset = max(0, line.casefold().find(term) - 80)
        snippet = line[offset:offset + remaining]
        row = {"line": index, "text": snippet}
        if snippet != line:
            row["truncated"] = True
        rows.append(row)
        remaining -= len(snippet)
    return {"matches" if term else "available": len(matches)}, rows, len(matches) - len(rows)


def column(doc, field):
    if field not in doc.columns:
        raise ValueError("unknown column")
    return doc.columns.index(field)


def compare(doc: Document, call: Compare):
    before, after = (column(doc, name) for name in call.columns)
    if before == after:
        raise ValueError("same column")
    pairs, skipped, rows = [], [], []
    total_before = total_after = Decimal(0)
    for line, cells in doc.rows:
        a, b = number(cells[before]), number(cells[after])
        if a is None or b is None:
            skipped.append(line)
        else:
            pairs.append(b - a)
            total_before += a
            total_after += b
        if len(rows) < MAX_ROWS:
            rows.append({"line": line, "label": cells[0][:48], "before": cells[before][:40],
                         "after": cells[after][:40], "change": float(b - a) if a is not None and b is not None else None})
            if len(cells[0]) > 48 or len(cells[before]) > 40 or len(cells[after]) > 40:
                rows[-1]["truncated"] = True
    facts = {
        "direction": f"右列「{call.columns[1]}」减左列「{call.columns[0]}」。负数表示右列更小。",
        "pairs": len(pairs), "skipped": len(skipped), "skippedLines": skipped[:MAX_ROWS],
        "increased": sum(d > 0 for d in pairs), "decreased": sum(d < 0 for d in pairs),
        "unchanged": pairs.count(0), "meanChange": float(sum(pairs) / len(pairs)) if pairs else None,
        "meanBefore": float(total_before / len(pairs)) if pairs else None,
        "meanAfter": float(total_after / len(pairs)) if pairs else None,
    }
    return facts, rows, len(doc.rows) - len(rows)


def grouped(doc: Document, call: Summarize | Count | Ratio):
    target = column(doc, call.numerator if isinstance(call, Ratio) else call.column)
    denominator = column(doc, call.denominator) if isinstance(call, Ratio) else None
    if target == denominator:
        raise ValueError("same column")
    count_only = isinstance(call, Count)
    by = target if count_only else column(doc, call.groupBy) if call.groupBy else None
    groups = {}
    skipped = []
    for line, cells in doc.rows:
        key = cells[by] if by is not None else None
        group = groups.setdefault(key, [])
        value = 1 if count_only else number(cells[target])
        weight = number(cells[denominator]) if denominator is not None else 1
        if value is None or weight is None or weight <= 0:
            skipped.append(line)
        else:
            group.append((line, value, weight))
    rows = []
    for key, items in groups.items():
        values = [i[1] for i in items]
        row = {"group": key[:80] if key else key, "count": len(items),
               "lines": [i[0] for i in items[:MAX_ROWS]]}
        if key and len(key) > 80:
            row["truncated"] = True
        if isinstance(call, Ratio):
            top, base = sum(values), sum(i[2] for i in items)
            row.update({
                "numeratorSum": float(top) if items else None, "denominatorSum": float(base) if items else None,
                "mean": float(top / len(items)) if items else None,
                "percent": float(100 * top / base) if items else None,
            })
        elif not count_only:
            row.update({
                "sum": float(sum(values)) if values else None,
                "mean": float(sum(values) / len(values)) if values else None,
                "min": float(min(values)) if values else None, "max": float(max(values)) if values else None,
            })
        rows.append(row)
    facts = {"total": len(doc.rows), "groups": len(rows), "skipped": len(skipped), "skippedLines": skipped[:MAX_ROWS]}
    if isinstance(call, Ratio):
        facts["formula"] = "percent 是有效行的分子合计除以分母合计再乘一百，mean 为这些行的分子均值。"
    if count_only:
        rows.sort(key=lambda r: -r["count"])
        facts["blank"] = sum(not cells[target].strip() for _, cells in doc.rows)
    elif by is None:
        # A whole-table mean is not evidence about any one group. Make the
        # possible grouping columns visible without synthesizing group names.
        facts["distinct"] = {
            name: len({cells[index] for _, cells in doc.rows})
            for index, name in enumerate(doc.columns) if index not in (target, denominator)
        }
        facts["scope"] = "整表汇总，未分组。distinct 是各列不同取值的数量。此结果不能归给其中一个对象。"
    return facts, rows[:MAX_ROWS], max(0, len(rows) - MAX_ROWS)


def observe(docs: dict[str, Document], call: Call, index: int):
    doc = docs.get(call.source)
    if not doc:
        raise ValueError("unknown material")
    if isinstance(call, (Read, Search)):
        facts, rows, omitted = excerpt(doc, call)
    elif isinstance(call, Compare):
        # The model selects a pair, never the sign convention. Preserve the
        # original request separately and expose the actual order in the evidence.
        call = call.model_copy(update={"columns": sorted(call.columns, key=lambda name: column(doc, name))})
        facts, rows, omitted = compare(doc, call)
    elif isinstance(call, (Summarize, Count, Ratio)):
        facts, rows, omitted = grouped(doc, call)
    else:
        raise ValueError("unknown tool")
    return {
        "id": f"E{index}", "query": call.model_dump(), "facts": facts, "rows": rows, "omitted": omitted,
    }
