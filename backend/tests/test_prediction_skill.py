import csv
import io
import json
import subprocess
import sys
from fractions import Fraction
from itertools import combinations
from random import Random

import pytest

from spur.starters import package

from .test_method_scripts import prepare

HEADER = "condition,hypothesis,low,high,unit,resolution,cost\n"


def run(paths, raw, budget, *, valid=True):
    skill = prepare(paths, "contrast", {"predictions.csv": raw})
    res = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-S",
            "-X",
            "utf8",
            str(skill / "scripts/contrast.py"),
            "--budget",
            str(budget),
        ],
        cwd=paths.root,
        capture_output=True,
        timeout=8,
        encoding="utf-8",
    )
    result = paths.root / "outputs/observations.json"
    if not valid:
        assert res.returncode != 0 and not result.exists()
        return
    assert res.returncode == 0, res.stderr
    data = json.loads(result.read_bytes())
    assert json.loads(res.stdout) == {k: v for k, v in data.items() if k not in ("plans", "conditions")}
    return data


def test_sample_prioritizes_budget_and_distinct_pairs(paths):
    data = run(paths, package("contrast").files["assets/predictions.csv"], 3)
    assert data["distinguished"] == data["pairs"] == 3
    assert data["cost"] == "3" and data["optimal_count"] == 1
    assert set(data["plans"][0]["conditions"]) == {"跨段定位", "别名展开"}
    assert not data["plans"][0]["remaining"]


def test_equal_resolution_missing_incomplete_and_tied_options(paths):
    raw = (
        HEADER
        + """甲,A,0,1,T,0.1,0.2
甲,B,1.1,2,T,0.1,0.2
甲,C,,,T,0.1,0.2
乙,A,0,1,T,0.1,0.2
乙,B,1.11,2,T,0.1,0.2
丙,A,-2,-2,T,0.1,0.2
丙,B,-1,-1,T,0.1,0.2
"""
    )
    data = run(paths, raw, "0.4")
    assert data["conditions"]["甲"]["unresolved"] == [["A", "B"]]
    assert data["conditions"]["乙"]["missing"] == [["A", "C"], ["B", "C"]]
    assert data["distinguished"] == 1 and data["optimal_count"] == 2
    assert data["cost"] == "0.2" and {p["conditions"][0] for p in data["plans"]} == {"乙", "丙"}


@pytest.mark.parametrize(
    "row",
    [
        "a,B,0,1,Hz,0,1",
        "a,B,0,1,T,0,2",
        "a,B,0,1,T,1,1",
        "a,B,2,1,T,0,1",
        "a,B,0,,T,0,1",
        "a,B,NaN,2,T,0,1",
        "a,A,0,1,T,0,1",
        "b,B,0,1,T,-1,2",
    ],
)
def test_invalid_comparisons_do_not_produce_a_plan(paths, row):
    run(paths, HEADER + "a,A,0,1,T,0,1\n" + row + "\n", 2, valid=False)


@pytest.mark.parametrize("seed,budget", [(43, 0), (61, 5), (97, 7), (120, 9)])
def test_cross_check_with_integer_masks_and_rational_gap(paths, seed, budget):
    rng = Random(seed)
    buf = io.StringIO()
    writer = csv.writer(buf)
    table = {}
    for c in "ABCDEFGHI":
        cost = rng.randint(1, 4)
        for h in "1234567":
            low = rng.randint(-3, 5)
            writer.writerow([c, h, low, low + rng.randint(0, 4), "cm", "0.5", cost])
    raw = HEADER + buf.getvalue()
    for row in csv.DictReader(io.StringIO(raw)):
        table.setdefault(row["condition"], {})[row["hypothesis"]] = row
    scores = {}
    for mask in range(1 << len(table)):
        chosen = tuple(c for i, c in enumerate(table) if mask & (1 << i))
        cost = sum(int(table[c]["1"]["cost"]) for c in chosen)
        if cost > budget:
            continue
        distinguished = set()
        for a, b in combinations("1234567", 2):
            for c in chosen:
                x, y = table[c][a], table[c][b]
                if Fraction(x["low"]) - Fraction(y["high"]) > Fraction("0.5") or Fraction(
                    y["low"]
                ) - Fraction(x["high"]) > Fraction("0.5"):
                    distinguished.add((a, b))
                    break
        scores[chosen] = (-len(distinguished), cost, len(chosen))
    best = min(scores.values())
    data = run(paths, raw, budget)
    assert data["distinguished"] == -best[0] and int(data["cost"]) == best[1]
    assert data["optimal_count"] == list(scores.values()).count(best)
    assert all(scores[tuple(p["conditions"])] == best for p in data["plans"])
