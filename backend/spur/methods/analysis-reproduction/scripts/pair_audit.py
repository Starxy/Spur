"""Recount exact, complete matches across approved input tables. Standard library only."""

import csv
import hashlib
import io
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path


def read_table(spec, missing):
    requested, keys, value = spec["file"], spec["keys"], spec["value"]
    if (
        not isinstance(keys, list)
        or not 1 <= len(keys) <= 8
        or not all(isinstance(k, str) and k for k in [*keys, value])
        or len(set([*keys, value])) != len(keys) + 1
    ):
        raise ValueError("检查每张表的 keys 和 value 列名，不能重复。")
    matches = [
        p
        for p in Path("inputs").iterdir()
        if requested in (p.name, re.sub(r"^[a-f0-9]{32}_", "", p.name))
    ]
    if len(matches) != 1 or matches[0].suffix.lower() not in (".csv", ".tsv"):
        raise ValueError(f"未唯一找到 CSV 或 TSV 输入版本 {requested}")
    path = matches[0]
    raw = path.read_bytes()
    sep = "\t" if path.suffix.lower() == ".tsv" else ","
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter=sep, strict=True)
    header = next(reader, [])
    if not header or len(set(header)) != len(header) or not set([*keys, value]) <= set(header):
        raise ValueError(f"{requested} 表头不符或有重复列")
    indices = [header.index(k) for k in keys]
    col = header.index(value)
    groups = defaultdict(list)
    incomplete = []
    count = 0
    for row in reader:
        if not row:
            continue
        if len(row) != len(header):
            raise ValueError(f"{requested} 第 {reader.line_num} 行列数与表头不符")
        count += 1
        key = tuple(row[k].strip() for k in indices)
        if any(k in missing for k in key):
            incomplete.append(reader.line_num)
        else:
            groups[key].append((reader.line_num, row[col].strip()))
    info = {
        "file": path.name,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "rows": count,
        "incomplete_rows": len(incomplete),
        "incomplete_examples": incomplete[:10],
        "keys": len(groups),
        "duplicate_keys": sum(len(rows) > 1 for rows in groups.values()),
    }
    return groups, info


def finite(value):
    try:
        return math.isfinite(float(value))
    except (ValueError, OverflowError):
        return False


def audit(config):
    tables = config["tables"]
    miss = config.get("missing", [])
    if not isinstance(tables, list) or not 2 <= len(tables) <= 4:
        raise ValueError("需要 2 至 4 张表")
    if not isinstance(miss, list) or not all(isinstance(m, str) for m in miss):
        raise ValueError("missing 需要字符串数组")
    missing = {"", *miss}
    groups, sources = zip(*(read_table(t, missing) for t in tables), strict=True)
    if (
        len({item["file"] for item in sources}) != len(sources)
        or len({len(t["keys"]) for t in tables}) != 1
    ):
        raise ValueError("请指定不同的输入版本和相同数量的键列")
    keys = sorted(set().union(*(g.keys() for g in groups)))
    counts = Counter()
    examples = defaultdict(list)
    for key in keys:
        rows = [g.get(key, []) for g in groups]
        if not all(rows):
            reason = "unmatched"
        elif any(len(r) > 1 for r in rows):
            reason = "duplicate"
        elif any(r[0][1] in missing for r in rows):
            reason = "missing"
        elif not all(finite(r[0][1]) for r in rows):
            reason = "invalid"
        else:
            reason = "valid"
        counts[reason] += 1
        if len(examples[reason]) < 10:
            examples[reason].append({"key": key, "lines": [[n for n, _ in r[:10]] for r in rows]})
    common = len(keys) - counts["unmatched"]
    return {
        "union": len(keys),
        "common": common,
        "one_to_one": common - counts["duplicate"],
        "valid": counts["valid"],
        "by_reason": dict(counts),
        "examples": examples,
        "sources": sources,
        "config": config,
    }


if __name__ == "__main__":
    try:
        result = audit(json.loads(Path("outputs/pairing.json").read_text(encoding="utf-8-sig")))
    except (ValueError, OSError, KeyError, TypeError, csv.Error) as error:
        raise SystemExit(f"无法复算，请检查 pairing.json 和输入表格。{error}") from None
    Path("outputs/pair-audit.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
    )
    print(json.dumps({k: result[k] for k in ("union", "common", "one_to_one", "valid", "by_reason")}))
