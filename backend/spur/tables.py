"""Feasibility checks on immutable, already authorized research tables."""

import csv
import io
from collections import Counter
from decimal import Decimal, InvalidOperation
from itertools import islice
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
    measurements: list[Column] = Field(
        default_factory=list,
        max_length=4,
        description="仅在多表按键对齐时检查结果列。各表同名传一个列名，否则按 ids 顺序各传一个列名。",
    )
    missing: list[Column] = Field(
        default_factory=list,
        max_length=8,
        description='用数组传最多 8 个额外缺失标记，如 ["NA"]。空白已计为缺失，不要传空字符串。',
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


def profile(item, keys, missing, offset, measurement):
    suffix = Path(item["name"]).suffix.lower()
    if suffix not in (".csv", ".tsv"):
        raise Problem("请仅选择带表头的 CSV 或 TSV 原件。")
    text = item["data"].decode("utf-8-sig")
    stream = io.StringIO(text, newline="")
    reader = csv.reader(
        stream,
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
    if measurement and (measurement not in header or measurement in keys):
        raise Problem(f"{item['name']} 的结果列应存在且不能用作匹配键，请核对列名。")
    outcome = header.index(measurement) if measurement else None
    indices = [header.index(k) for k in keys]
    columns = [{"name": name, "missing": 0, "numeric": 0} for name in header[offset : offset + COLUMNS]]
    counts = Counter()
    positions = {}
    values = {}
    line = reader.line_num + 1
    start = stream.tell()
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
                if counts[key] <= 2:
                    end = stream.tell()
                    while end > start and text[end - 1] in "\r\n":
                        end -= 1
                    point = (total, line, start, end - start)
                    if counts[key] == 1:
                        positions[key] = (point,)
                    else:
                        positions[key] += (point,)
                if counts[key] == 1 and outcome is not None:
                    observed = row[outcome]
                    if not observed.strip() or observed in missing:
                        values[key] = "missing"
                    elif not numeric(observed):
                        values[key] = "nonnumeric"
        line = reader.line_num + 1
        start = stream.tell()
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
    return result, counts, positions, values


def examples(positions, counts, common, unique, values):
    # Keep a second location for a duplicate. A CSV record can span several
    # physical lines. Do not copy the underlying cell data into the prompt.
    found = {}
    for name, include in (
        ("unmatched", lambda k: k not in common),
        ("repeated", lambda k: counts[k] > 1),
        ("missing", lambda k: k in unique and values.get(k) == "missing"),
        ("nonnumeric", lambda k: k in unique and values.get(k) == "nonnumeric"),
    ):
        locations = (p for k, p in positions.items() if include(k))
        sample = [
            {"row": row, "line": line, "offset": start, "length": length}
            for points in islice(locations, 3)
            for row, line, start, length in (points if name == "repeated" else points[:1])
        ]
        if sample:
            found[name] = sample
    return found


def inspect(form, sources):
    keys, right = form.keys, form.right_keys
    if len(set(keys)) != len(keys) or len(set(right)) != len(right):
        raise Problem("联合键不能重复选择同一列。")
    if right and (len(form.ids) != 2 or len(right) != len(keys)):
        raise Problem("right_keys 只用于两张表，列数和顺序需要对应 keys。")
    measures = form.measurements
    if measures and (not keys or len(form.ids) < 2 or len(measures) not in (1, len(form.ids))):
        raise Problem("多表对齐需要 keys。结果列同名时传一个列名，或按 ids 顺序为每张表各传一个。")
    if len(measures) == 1:
        measures = measures * len(form.ids)
    result = {
        "scope": [],
        "missing": form.missing,
        "limits": "统计当前版本全部数据行，空白和指定缺失值不参与键匹配。键按原文精确匹配，保留大小写、空格与前导零。"
        "数值仅统计能解析为有限十进制数的非缺失值。编号匹配不能证明对象身份、单位或比较条件相同。",
    }
    sets = []
    locations = []
    problems = []
    try:
        for i, item in enumerate(sources):
            summary, counts, positions, values = profile(
                item,
                right if i and right else keys,
                set(form.missing),
                form.column_offset,
                measures[i] if measures else None,
            )
            result["scope"].append(summary)
            sets.append(counts)
            locations.append(positions)
            problems.append(values)
    except (csv.Error, UnicodeError) as exc:
        raise Problem("无法完整解析 CSV 或 TSV，请检查引号、编码与字段长度。") from exc
    if keys and len(sets) > 1:
        common = set.intersection(*(set(counts) for counts in sets))
        unique = {key for key in common if all(counts[key] == 1 for counts in sets)}
        result["alignment"] = {
            "common_keys": len(common),
            "one_to_one_keys": len(unique),
            "repeated_common_keys": len(common) - len(unique),
            "same_nonempty_key_set": bool(common) and all(len(counts) == len(common) for counts in sets),
        }
        result["limits"] += (
            "每类最多示例三个键，重复键列前两处。row 从首条数据起算，line 是含表头的原文行号，均从 1 开始。"
            "用原件 id 和示例的 offset、length 调用 read_material 核对原文。"
        )
        for summary, positions, counts, values in zip(
            result["scope"], locations, sets, problems, strict=True
        ):
            summary["key_summary"]["outside_intersection"] = summary["key_summary"]["distinct"] - len(
                common
            )
            summary["examples"] = examples(positions, counts, common, unique, values)
        if measures:
            missing = sum(any(v.get(k) == "missing" for v in problems) for k in unique)
            finite = sum(all(k not in v for v in problems) for k in unique)
            result["measurements"] = {
                "columns": measures,
                "nonmissing_keys": len(unique) - missing,
                "finite_keys": finite,
                "missing_keys": missing,
                "nonnumeric_keys": len(unique) - missing - finite,
            }
            result["limits"] += (
                "结果列只核对一一对应的键。任一表缺失即归为缺失组，余下各组再检查是否全为有限数值。"
            )
    return result
