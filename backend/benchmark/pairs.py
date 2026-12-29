"""Compare two complete arms offline, by question. Never sends messages or exports answers."""

import argparse
import json
import statistics
from math import comb
from pathlib import Path

from . import paper_team, regrade, single
from .public_sources import CACHE
from .regrade import require


def arm(directory, mode, engine, group, cache=CACHE):
    plan = regrade.read(directory / "plan.json")
    if mode == "team":
        require(group == "qasper", "论文会商仅用于 qasper。")
        rows = paper_team.verify(directory, cache)
        for row in rows:
            row.update(mode=mode, engine="mixed", group=group)
    else:
        require(mode in single.MODES, "未知单人方式。")
        rows = [
            r
            for r in regrade.verify(directory, cache)
            if (r["engine"], r["mode"], r["group"]) == (engine, mode, group)
        ]
    require(rows, "该批次缺少所选方式、运行时或题组。")
    models = plan["models"]
    return {
        "mode": mode,
        "engine": rows[0]["engine"],
        "models": models if mode == "team" else {engine: models[engine]},
        "effort": plan["effort"],
        "rows": rows,
    }


def describe(data):
    items = data["rows"]
    tokens = [item["tokens"] for item in items]
    times = [item["seconds"] for item in items]
    result = {k: v for k, v in data.items() if k != "rows"}
    result.update(
        passed=sum(r["pass"] for r in items),
        median_seconds=round(statistics.median(times), 3),
        tokens=sum(tokens) if None not in tokens else None,
    )
    if items[0]["group"] == "qasper":
        result.update(
            format_passed=sum(i["format"] for i in items),
            answer_passed=sum(i["answer_pass"] for i in items),
            evidence_f1=round(statistics.mean(i["evidence_f1"] for i in items), 4),
        )
    return result


def paired(left, right, *, detail=False):
    """Do not drop missing pairs. The team comparison is descriptive, not an ablation."""
    a = {r["id"]: r for r in left["rows"]}
    b = {r["id"]: r for r in right["rows"]}
    require(
        a and set(a) == set(b) and len(a) == len(left["rows"]) == len(right["rows"]),
        "组内题号缺失或重复，不能配对。",
    )
    groups = {r["group"] for r in [*a.values(), *b.values()]}
    require(
        len(groups) == 1 and all(a[k]["question_sha256"] == b[k]["question_sha256"] for k in a),
        "题组或实际题面有差异。",
    )
    require(left["effort"] == right["effort"], "推理强度不同。")
    team = "team" in (left["mode"], right["mode"])
    require(not (left["mode"] == right["mode"] == "team"), "会商只与单人组作描述性比较。")
    require(team or left["models"] == right["models"], "单人对照须使用同一模型。")
    improved, regressed, unchanged, missed = [], [], [], []
    outcomes = {
        (False, True): improved,
        (True, False): regressed,
        (True, True): unchanged,
        (False, False): missed,
    }
    for qid in sorted(a):
        outcomes[a[qid]["pass"], b[qid]["pass"]].append(qid)
    result = {
        "group": groups.pop(),
        "n": len(a),
        "left": describe(left),
        "right": describe(right),
        "different_team_budget": team,
        "both_passed": len(unchanged),
        "both_missed": missed,
        "only_left": regressed,
        "only_right": improved,
        "median_paired_seconds_right_minus_left": round(
            statistics.median(b[q]["seconds"] - a[q]["seconds"] for q in a), 3
        ),
    }
    # Exact two-sided conditional sign test on the discordant binary outcomes.
    n = len(improved) + len(regressed)
    tail = sum(comb(n, k) for k in range(min(len(improved), len(regressed)) + 1))
    result["discordant_exact_p"] = min(1.0, 2 * tail / (2**n)) if n and not team else None
    if detail:
        fields = (
            "pass",
            "seconds",
            "tokens",
            "format",
            "answer_pass",
            "evidence_f1",
            "turns",
            "readers",
        )
        result["pairs"] = [
            {
                "id": q,
                "question_sha256": a[q]["question_sha256"],
                "left": {k: a[q][k] for k in fields if k in a[q]},
                "right": {k: b[q][k] for k in fields if k in b[q]},
            }
            for q in sorted(a)
        ]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--left", nargs=2, required=True, metavar=("STUDY", "MODE"))
    parser.add_argument("--right", nargs=2, required=True, metavar=("STUDY", "MODE"))
    parser.add_argument("--engine", required=True, choices=("codex", "agy"), help="单人组的运行时")
    parser.add_argument(
        "--group", required=True, choices=("ifeval", "bbh", "office", "scibench", "qasper")
    )
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--detail", action="store_true", help="输出逐题分数和耗时，省略原始回答")
    args = parser.parse_args()
    arms = [
        arm(Path(path), mode, args.engine, args.group, args.cache)
        for path, mode in (args.left, args.right)
    ]
    print(json.dumps(paired(*arms, detail=args.detail), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
