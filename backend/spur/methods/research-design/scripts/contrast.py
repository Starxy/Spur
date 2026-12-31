"""Select a minimum-cost set of observations using interval separation and exact coverage."""

import argparse
import csv
import hashlib
import io
import itertools
import json
import re
from decimal import Decimal
from pathlib import Path

HEADER = ["condition", "hypothesis", "low", "high", "unit", "resolution", "cost"]


def number(text):
    if not re.fullmatch(r"[+-]?[0-9]{1,10}(?:\.[0-9]{1,10})?", text):
        raise ValueError("请使用十进制数，整数和小数部分各不超过 10 位。")
    return Decimal(text)


def read_table(raw):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if next(reader, []) != HEADER:
        raise ValueError("列名或顺序不符。")
    settings, predictions, hypotheses = {}, {}, set()
    for row in reader:
        if len(row) != len(HEADER):
            raise ValueError(f"第 {reader.line_num} 行列数不符。")
        name, h, low, high, unit, resolution, cost = (v.strip() for v in row)
        if not all(0 < len(v) <= 80 for v in (name, h, unit)) or (name, h) in predictions:
            raise ValueError(f"第 {reader.line_num} 行有重复或无效编号、单位。")
        spec = (unit, number(resolution), number(cost))
        if spec[1] < 0 or spec[2] < 0 or settings.setdefault(name, spec) != spec:
            raise ValueError(f"请核对 {name} 的单位、分辨率和成本。")
        interval = (number(low), number(high)) if low or high else None
        if interval and interval[0] > interval[1]:
            raise ValueError(f"第 {reader.line_num} 行区间倒置。")
        predictions[name, h] = interval
        hypotheses.add(h)
        if len(settings) > 16 or len(hypotheses) > 16:
            raise ValueError("最多 16 个条件与 16 个假设。")
    if len(hypotheses) < 2:
        raise ValueError("需要至少两种假设。")
    return settings, predictions, list(itertools.combinations(sorted(hypotheses), 2))


def separate(a, b, resolution):
    if a is None or b is None:
        return "missing"
    gap = max(a[0], b[0]) - min(a[1], b[1])
    if gap <= 0:
        return "overlap"
    return "separated" if gap > resolution else "unresolved"


def choose(raw, budget):
    if budget < 0:
        raise ValueError("预算不能为负。")
    settings, predictions, pairs = read_table(raw)
    decisions = {}
    for name in sorted(settings):
        unit, res, cost = settings[name]
        by_kind = {k: [] for k in ("separated", "overlap", "unresolved", "missing")}
        for a, b in pairs:
            kind = separate(predictions.get((name, a)), predictions.get((name, b)), res)
            by_kind[kind].append((a, b))
        decisions[name] = {"unit": unit, "cost": str(cost), "resolution": str(res), **by_kind}

    # Exact search is bounded to 2**16 plans. Equal optima keep the same status.
    best, plans, count = None, [], 0
    for size in range(len(decisions) + 1):
        for picked in itertools.combinations(decisions, size):
            cost = sum((settings[c][2] for c in picked), Decimal(0))
            if cost > budget:
                continue
            covered = {pair for c in picked for pair in decisions[c]["separated"]}
            rank = (-len(covered), cost, size)
            if best is None or rank < best:
                best, plans, count = rank, [], 0
            if rank == best:
                count += 1
                if len(plans) < 24:
                    plans.append(
                        {"conditions": picked, "remaining": [p for p in pairs if p not in covered]}
                    )
    return {
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "budget": str(budget),
        "pairs": len(pairs),
        "distinguished": -best[0],
        "cost": str(best[1]),
        "optimal_count": count,
        "plans": plans,
        "conditions": decisions,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", required=True)
    args = parser.parse_args()
    try:
        out = Path("outputs")
        out.mkdir(exist_ok=True)
        file = out / "predictions.csv"
        if not file.exists():
            (file,) = [
                p
                for p in Path("inputs").iterdir()
                if re.sub("^[0-9a-f]{32}_", "", p.name) == "predictions.csv"
            ]
        result = choose(file.read_bytes(), number(args.budget))
        (out / "observations.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            json.dumps(
                {k: v for k, v in result.items() if k not in ("conditions", "plans")}, ensure_ascii=False
            )
        )
    except (OSError, ValueError, csv.Error) as exc:
        raise SystemExit(f"请复查 predictions.csv 与预算。{exc}") from None
