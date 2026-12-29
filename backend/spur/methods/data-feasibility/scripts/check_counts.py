"""Check aggregate coverage for two measurements on one population."""

import csv
import hashlib
import io
import json
import re
from itertools import pairwise
from pathlib import Path

HEADER = ["endpoint", "pool", "a", "b", "both", "eligible", "events"]


def evaluate(row):
    missing = []
    numbers = {}
    for key in HEADER[1:]:
        value = row[key].strip()
        if not value:
            missing.append(key)
        elif re.fullmatch("[0-9]{1,15}", value):
            numbers[key] = int(value)
        else:
            raise ValueError(f"{key} 应为非负人数或空白")
    problems = []
    for side in ("a", "b"):
        order = ["events", "eligible", "both", side, "pool"]
        present = [key for key in order if key in numbers]
        for small, large in pairwise(present):
            if numbers[small] > numbers[large] and (error := f"{small} > {large}") not in problems:
                problems.append(error)
    bounds = None
    if {"a", "b", "pool"} <= numbers.keys():
        lower = max(0, numbers["a"] + numbers["b"] - numbers["pool"])
        upper = min(numbers["a"], numbers["b"])
        if lower <= upper:
            bounds = [lower, upper]
            if numbers.get("both", lower) < lower:
                problems.append("both < a + b − pool")
    return {"numbers": numbers, "bounds": bounds, "missing": missing, "problems": problems}


def audit():
    found = []
    for path in sorted(Path("inputs").iterdir()):
        if path.suffix.lower() != ".csv":
            continue
        data = path.read_bytes()
        table = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if table.fieldnames == HEADER:
            found.append((path.name, hashlib.sha256(data).hexdigest(), table))
    if len(found) != 1:
        raise ValueError("需要唯一一张与模板表头完全一致的 CSV")
    name, digest, table = found[0]
    rows = []
    seen = set()
    for row in table:
        key = row["endpoint"].strip()
        if None in row or None in row.values() or not key or key in seen:
            raise ValueError(f"第 {table.line_num} 行列数不符、终点缺失或重复")
        seen.add(key)
        rows.append({"endpoint": key, "line": table.line_num, **evaluate(row)})
    if not rows:
        raise ValueError("缺少数据行")
    return {"file": name, "sha256": digest, "rows": rows}


if __name__ == "__main__":
    try:
        result = audit()
    except (ValueError, OSError, csv.Error) as exc:
        raise SystemExit(f"无法复算。{exc}") from None
    Path("outputs/counts-check.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
    )
    print(
        json.dumps(
            {
                "endpoints": len(result["rows"]),
                "invalid": sum(bool(r["problems"]) for r in result["rows"]),
                "incomplete": sum(bool(r["missing"]) for r in result["rows"]),
            }
        )
    )
