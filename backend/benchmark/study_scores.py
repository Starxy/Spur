"""Objective checks for the structured portion of a research answer, independent of author."""

import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from statistics import fmean, median


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("重复的答案键")
    return dict(pairs)


def grade(answer, reference):
    # No credit for a correct number in another paragraph, colleague's work,
    # script or intermediate object. Read only the final decision object.
    attempts = re.findall(r'\{[^{}]*"decision"\s*:[^{}]*\}', answer)
    try:
        submitted = json.loads(attempts[-1], object_pairs_hook=unique) if attempts else {}
    except ValueError:
        submitted = {}
    decision = submitted.get("decision") == reference["decision"]
    matches = {}
    for k, target in reference.items():
        if k == "decision":
            continue
        val = submitted.get(k)
        matches[k] = type(val) in (int, float) and (
            val == target if type(target) is int else abs(val - target) <= 0.000000501
        )
    return {
        "decision": decision,
        "matches": matches,
        "complete": all(matches.values()),
        "exact": decision and all(matches.values()),
        "code": submitted.get("decision"),
        "parsed": bool(submitted),
        "keys_exact": set(reference) == set(submitted),
    }


def usage(turns):
    # Codex reports the cumulative number on that native thread. Count the
    # last receipt per session. ACP reports the current prompt, even on resume.
    totals = {}
    for t in turns:
        if not t["sent_at"]:
            continue
        runtime = t["scope"]["runtime"]
        key = t["session_id"] if runtime == "codex" else t["id"]
        value = (t["usage"] or {}).get("totalTokens")
        totals[runtime, key] = value
    return {
        rt: (sum(used) if all(n is not None for n in used) else None)
        for rt in ("codex", "agy")
        if (used := [v for (engine, _), v in totals.items() if engine == rt])
    }


def outcomes(folder):
    from .forecast import evaluate

    plan = json.loads((folder / "plan.json").read_text("utf-8"))
    seen = set()
    for task in plan["schedule"]:
        n, v, mode, rt, i = task
        oracle = plan["cases"][n + str(v)]["oracle"]
        if n not in ("focus", "remap") and "decision" not in oracle:
            raise ValueError("故障演练单列，不参与科研答卷评分。")
        key = f"{n}{v}-{mode}-{rt}-{i}"
        if key in seen:
            raise ValueError("重复试次")
        seen.add(key)
        record = json.loads((folder / key / "attempt.json").read_text("utf-8"))
        if record["task"] != task or not record.get("finished"):
            raise ValueError("批次尚未结束或试次身份不符")
        if n == "remap":
            result = grade(record["answer"], oracle["after"])
            result["first_exact"] = grade(record["first_answer"], oracle["before"])["exact"]
        else:
            result = (evaluate if n == "focus" else grade)(record["answer"], oracle)
        sent = [t for t in record["turns"] if t["sent_at"]]
        confirmed = all(
            t["actual_model"] == plan["models"][t["scope"]["runtime"]] and t["effort"] == plan["effort"]
            for t in sent
        )
        yield {
            "id": key,
            "case": n,
            "variant": v,
            "runtime": rt,
            "mode": mode,
            "index": i,
            **result,
            "delivered": bool(record["answer"]),
            "sent": len(sent),
            "people": len({t["trace"]["member"] for t in sent if t["trace"]}),
            "seconds": record["seconds"],
            "usage": usage(sent),
            "confirmed": confirmed and bool(sent),
        }


def interval(wins, n):
    z = 1.959963984540054
    p = wins / n
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(center - margin, 4), round(center + margin, 4)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    if len(set(path.resolve() for path in args.folders)) != len(args.folders):
        parser.error("批次目录重复。")
    groups = defaultdict(list)
    for folder in args.folders:
        for entry in outcomes(folder):
            if args.details:
                print(json.dumps(entry, ensure_ascii=False))
            kind = (
                "forecast" if "skill" in entry else "remap" if entry["case"] == "remap" else "decision"
            )
            groups[kind, entry["mode"], entry["runtime"]].append(entry)
    for group, entries in sorted(groups.items()):
        n = len(entries)
        if group[0] == "forecast":
            valid = [e["rmse"] for e in entries if not e["fallback"]]
            print(
                *group,
                n,
                "valid",
                len(valid),
                "mean RMSE (valid)",
                fmean(valid) if valid else None,
                "mean skill (fallback = 0)",
                fmean(e["skill"] for e in entries),
                "seconds (median)",
                median(e["seconds"] for e in entries),
            )
            continue
        counts = {
            k: sum(e[k] for e in entries) for k in ("delivered", "decision", "complete", "exact", "sent")
        }
        if group[0] == "remap":
            counts["first_exact"] = sum(e["first_exact"] for e in entries)
            counts["both_exact"] = sum(e["first_exact"] and e["exact"] for e in entries)
        print(
            *group,
            n,
            counts,
            "exact (95% Wilson)",
            interval(counts["exact"], n),
            "seconds (median)",
            median(e["seconds"] for e in entries),
        )


if __name__ == "__main__":
    main()
