"""Feasibility checks on immutable, already authorized research tables."""

import csv
import io
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated

from pydantic import Field

from .db import Problem
from .models import Id, Input

Column = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[^\x00-\x1f]+$")]
COLUMNS = 16


class Inspect(Input):
    ids: list[Id] = Field(min_length=1, max_length=4, description="按顺序列出一至四份 CSV/TSV 版本 id。")
    keys: list[Column] = Field(
        default_factory=list,
        max_length=4,
        description="按原文匹配的联合键列，如 subject、visit。省略时只查表结构。",
    )
    right_keys: list[Column] = Field(
        default_factory=list, max_length=4, description="只有两张表且列名不同时使用，顺序对应 keys。"
    )
    missing: list[Column] = Field(
        default_factory=list,
        max_length=8,
        description="另计缺失的原文，如 NA。空白单元格始终按缺失处理。",
    )
    column_offset: int = Field(
        default=0, ge=0, le=1024, description="只对列摘要分页，键对齐始终覆盖全部记录。"
    )


def numeric(text):
    if len(text) > 64 or "_" in text:
        return False
    try:
        return Decimal(text).is_finite()
    except InvalidOperation:
        return False


def profile(item, keys, missing, offset):
    suffix = Path(item["name"]).suffix.lower()
    if suffix not in (".csv", ".tsv"):
        raise Problem("请仅选择带表头的 CSV 或 TSV 原件。")
    reader = csv.reader(
        io.StringIO(item["data"].decode("utf-8-sig"), newline=""),
        delimiter="," if suffix == ".csv" else "\t",
        strict=True,
    )
    header = next(reader, [])
    if not header or len(header) > 1024 or any(not col.strip() or len(col) > 128 for col in header):
        raise Problem(f"{item['name']} 的表头需有 1 至 1024 个非空列名，每个最多 128 字。")
    if len(header) != len(set(header)):
        raise Problem(f"{item['name']} 有重复列名，无法确认要核对的列。")
    if any(k not in header for k in keys):
        raise Problem(f"{item['name']} 缺少指定键列，请先省略 keys 查表头。")
    indices = [header.index(k) for k in keys]
    columns = [{"name": name, "missing": 0, "numeric": 0} for name in header[offset : offset + COLUMNS]]
    counts = Counter()
    total = incomplete = padded = 0
    for total, row in enumerate(reader, 1):
        if total > 100000 or len(row) != len(header):
            raise Problem(f"{item['name']} 第 {total} 条数据行列不齐或超过十万行，已停止核对。")
        for i, stats in enumerate(columns, offset):
            value = row[i]
            if not value.strip() or value in missing:
                stats["missing"] += 1
            elif numeric(value):
                stats["numeric"] += 1
        if keys:
            key = tuple(row[i] for i in indices)
            if any(not part.strip() or part in missing for part in key):
                incomplete += 1
            else:
                padded += int(any(part != part.strip() for part in key))
                counts[key] += 1
    result = {
        "id": item["id"],
        "name": item["name"],
        "sha256": item["sha256"],
        "rows": total,
        "column_count": len(header),
        "columns": columns,
        "next_column_offset": offset + COLUMNS if offset + COLUMNS < len(header) else None,
    }
    if keys:
        result["key_summary"] = {
            "keys": keys,
            "missing_rows": incomplete,
            "padded_rows": padded,
            "distinct": len(counts),
            "repeated_keys": sum(n > 1 for n in counts.values()),
            "extra_rows": sum(counts.values()) - len(counts),
        }
    return result, counts


def inspect(form, sources):
    keys, right = form.keys, form.right_keys
    if len(set(keys)) != len(keys) or len(set(right)) != len(right):
        raise Problem("联合键不能重复选择同一列。")
    if right and (len(form.ids) != 2 or len(right) != len(keys)):
        raise Problem("right_keys 只用于两张表，列数和顺序需要对应 keys。")
    result = {
        "scope": [],
        "missing": form.missing,
        "limits": "统计当前版本全部数据行，空白和指定缺失值不参与键匹配。键按原文精确匹配，保留大小写、空格与前导零。"
        "numeric 只统计能解析为有限十进制数的非缺失值。编号匹配不能证明对象身份、单位或比较条件相同。",
    }
    sets = []
    try:
        for i, item in enumerate(sources):
            summary, counts = profile(
                item, right if i and right else keys, set(form.missing), form.column_offset
            )
            result["scope"].append(summary)
            sets.append(counts)
    except (csv.Error, UnicodeError) as exc:
        raise Problem("无法完整解析 CSV 或 TSV，请检查引号、编码与字段长度。") from exc
    if keys and len(sets) > 1:
        common = set.intersection(*(set(counts) for counts in sets))
        alone = sum(all(counts[key] == 1 for counts in sets) for key in common)
        result["alignment"] = {
            "common_keys": len(common),
            "one_to_one_keys": alone,
            "repeated_common_keys": len(common) - alone,
            "same_nonempty_key_set": bool(common) and all(len(counts) == len(common) for counts in sets),
        }
        for summary in result["scope"]:
            summary["key_summary"]["outside_intersection"] = summary["key_summary"]["distinct"] - len(
                common
            )
    return result
