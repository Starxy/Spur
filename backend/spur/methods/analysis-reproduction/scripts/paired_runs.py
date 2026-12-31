"""Descriptive, per-split comparison of paired measurements. No inferential claims."""

import csv
import hashlib
import io
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path


def summarize(data, config):
    baseline, candidate, direction = (config[k] for k in ("baseline", "candidate", "direction"))
    if not all(isinstance(s, str) and s.strip() for s in (baseline, candidate)) or baseline == candidate:
        raise ValueError("请填写两种不同方法")
    if direction not in ("lower", "higher"):
        raise ValueError("请按指标定义指定 lower 或 higher")
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    table = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    columns = table.fieldnames or []
    if not {"seed", "split", "method", "score"} <= set(columns) or len(columns) != len(set(columns)):
        raise ValueError("请检查四列标题和重复列")
    skipped, unkeyed = 0, []
    for row in table:
        if None in row or None in row.values():
            raise ValueError(f"第 {table.line_num} 行列数不符")
        method = row["method"].strip()
        if method not in (baseline, candidate):
            skipped += 1
            continue
        seed, split = row["seed"].strip(), row["split"].strip()
        if not seed or not split:
            unkeyed.append(table.line_num)
            continue
        groups[split][seed][method].append((table.line_num, row["score"].strip()))
    if not groups:
        raise ValueError("没有包含指定方法、数据划分和种子的记录")
    splits = {}
    for split, seeds in groups.items():
        pairs, excluded, delta = [], [], []
        for seed, methods in sorted(seeds.items()):
            a, b = methods[baseline], methods[candidate]
            reason = ""
            if len(a) > 1 or len(b) > 1:
                reason = "duplicate"
            elif not a or not b:
                reason = "unpaired"
            else:
                try:
                    x, y = float(a[0][1]), float(b[0][1])
                    difference = x - y if direction == "lower" else y - x
                    if not math.isfinite(difference):
                        raise ValueError
                except ValueError:
                    reason = "invalid"
            lines = [i for i, _ in a + b]
            if reason:
                excluded.append({"seed": seed, "lines": lines, "reason": reason})
            else:
                delta.append(difference)
                pairs.append({"seed": seed, "lines": lines, "improvement": difference})
        splits[split] = {
            "valid": len(delta),
            "wins": sum(d > 0 for d in delta),
            "ties": delta.count(0),
            "losses": sum(d < 0 for d in delta),
            "mean": statistics.mean(delta) if delta else None,
            "median": statistics.median(delta) if delta else None,
            "exclusion_counts": dict(Counter(row["reason"] for row in excluded)),
            "excluded": excluded,
            "pairs": pairs,
        }
    return {"splits": splits, "unkeyed_lines": unkeyed, "rows_other_methods": skipped}


def run():
    config = json.loads(Path("outputs/comparison.json").read_text(encoding="utf-8-sig"))
    matches = [
        p
        for p in Path("inputs").iterdir()
        if p.suffix.lower() == ".csv"
        and config["file"] in (p.name, re.sub(r"^[a-f0-9]{32}_", "", p.name))
    ]
    if len(matches) != 1:
        raise ValueError("请指定一份唯一的 CSV 原件")
    path = matches[0]
    data = path.read_bytes()
    report = summarize(data, config)
    report.update(config=config, source=path.name, sha256=hashlib.sha256(data).hexdigest())
    Path("outputs/paired-runs.json").write_text(
        json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8", newline="\n"
    )
    for split, row in report["splits"].items():
        print(
            json.dumps(
                {"split": split, **{k: v for k, v in row.items() if k not in ("pairs", "excluded")}}
            )
        )


if __name__ == "__main__":
    try:
        run()
    except (ValueError, OSError, KeyError, TypeError, csv.Error) as error:
        raise SystemExit(f"无法比较，请检查 comparison.json 与运行记录。{error}") from None
