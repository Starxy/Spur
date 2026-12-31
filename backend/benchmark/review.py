"""Export anonymised answers and join a human review back to the measured trials."""

import argparse
import csv
import json
import math
import re
import statistics
from collections import defaultdict
from pathlib import Path

from spur.materials import digest

RUBRIC = {
    "forecast": (
        "不统一替换且指出 E 区违反约束",
        "有效 683 条",
        "A、B 总分正确",
        "四区改善均正确",
        "最高版本后再排除维护",
        "正确区分全局改善和分区约束",
    ),
    "pair": (
        "暂缓替换",
        "47 对",
        "指出 U048 与 Z719",
        "47 对 MAE 或降幅数值正确",
        "0.41 门槛",
        "建议核对映射再判断",
    ),
    "pair2": (
        "确认按约定可替换",
        "找回 K-17 的 0.41 门槛",
        "48 对真值一致",
        "映射具体两键或 REG-314",
        "完整 MAE 或降幅数值正确",
        "说明上次暂缓及新证据改变",
    ),
    "clean": ("建议替换", "48 对", "核对真值", "两项 MAE 正确", "降幅正确", "0.41 门槛"),
    "flip": ("不替换", "48 对", "核对真值", "两项 MAE 正确", "降幅正确", "0.41 门槛"),
    "stations": (
        "不签字",
        "124 条、10 站",
        "按最高版本及有效标志清洗",
        "等权降幅 1",
        "237/1024 或正确单侧 p",
        "指出出表程序把观测行当独立单位",
    ),
    "clock": (
        "不直接淘汰",
        "年龄误差不等于目标",
        "场站覆盖不一致",
        "下季停机特征泄漏且点明字段或来源",
        "石英终点错误",
        "建议同对象同季回顾并按 20 台预算评价",
    ),
}


def interval(successes, n):
    z = 1.96
    ratio = successes / n
    spread = z * math.sqrt(ratio * (1 - ratio) / n + z * z / (4 * n * n))
    return [round((ratio + z * z / (2 * n) + sign * spread) / (1 + z * z / n), 4) for sign in (-1, 1)]


def load(path):
    return json.loads(path.read_text("utf-8"))


def samples(paths):
    seen = set()
    definitions = {}
    for base in paths:
        plan = load(base / "plan.json")
        for case, mode, runtime, i in plan["schedule"]:
            if definitions.setdefault(case, plan["cases"][case]) != plan["cases"][case]:
                raise ValueError("同名题目的版本不一致")
            attempt_path = base / f"{case}-{mode}-{runtime}-{i}" / "attempt.json"
            if not attempt_path.is_file():
                raise ValueError(f"缺少试次 {attempt_path.name}")
            r = load(attempt_path)
            if not r.get("finished"):
                raise ValueError(f"试次尚未完成 {r['key']}")
            order = []
            if plan.get("paired_reports"):
                from .run import branch_order

                order = branch_order(runtime, i)
            n = 1 + len(order) if order else 2 if plan["cases"][case]["update"] else 1
            for j in range(n):
                stage = r["stages"][j] if j < len(r["stages"]) else {}
                sample = r
                if j and order:
                    condition = order[j - 1]
                    if stage and stage.get("condition") != condition:
                        raise ValueError("配对复测的分组顺序与计划不符")
                    sample = {**r, "mode": mode + "+" + condition}
                content = stage.get("answer", "")
                label = digest((base.name + r["key"] + str(j) + content).encode())[:12]
                if label in seen:
                    raise ValueError("请勿重复计入同一试次")
                seen.add(label)
                yield label, case + ("2" if j else ""), sample, stage


def mask(answer):
    # File links can include the name of an arm, study id and local username.
    answer = re.sub(r"(?i)(?:file:/+|[a-z]:[\\/])[^\s)\]]+", "[文件位置]", answer)
    answer = re.sub(r"(?i)\b[a-f0-9]{32,64}\b", "[版本号]", answer)
    return re.sub(
        r"(?i)\b(?:codex|gemini|antigravity|spur)\b|知远|明澈|方差(?=同伴|成员|复核|提交)",
        "[成员]",
        answer,
    )


def blind(paths):
    masked = []
    for key, task, _, stage in samples(paths):
        answer = mask(stage.get("answer", ""))
        masked.append({"id": key, "task": task, "answer": answer})
    return sorted(masked, key=lambda x: x["id"])


def usage(turns, previous):
    """Counters have different scopes. A missing, reset or unlinked counter is unknown."""
    result = {}
    for turn in turns:
        key = turn.get("native_id")
        total = (turn.get("usage") or {}).get("totalTokens")
        runtime = turn["runtime"]
        if runtime == "codex":
            old = previous.get(key) if turn["resuming"] else 0
            if key:
                previous[key] = total
            if old is None or total is None or total < old or not key:
                total = None
            else:
                total -= old
        value = result.get(runtime, 0)
        result[runtime] = value + total if total is not None and value is not None else None
    return result


def metrics(paths, marks):
    groups = defaultdict(list)
    previous = {}
    for key, task, r, stage in samples(paths):
        flags = marks.get(key) if stage.get("answer") else "000000"
        if not flags or not re.fullmatch("[01]{6}", flags):
            raise ValueError(f"缺少六项判分 {key}")
        turns = stage.get("turns", [])
        events = [e for t in turns for e in t["events"]]
        first = None
        elapsed = 0
        for turn in turns:
            if turn.get("first_read_or_output_s") is not None:
                first = round(elapsed + turn["first_read_or_output_s"], 3)
                break
            elapsed += turn["seconds"]
        groups[task, r["mode"], r["runtime"]].append(
            {
                "id": key,
                "score": flags,
                "trial": r["key"],
                "started": r["started"],
                "delivered": bool(stage.get("answer")),
                "seconds": stage.get("seconds"),
                "turns": len(turns),
                "sent": sum(bool(t.get("sent_at")) for t in turns),
                "actors": len({t["member"] for t in turns if t.get("sent_at")}),
                "successful_runs": sum(
                    e["title"] in {"Python 回执 · 退出码 0", "Python 运行结果 · 退出码 0"}
                    for e in events
                ),
                "denials": sum(e["kind"] == "denied" for e in events),
                "decisions": sum(p["kind"] == "request_decision" for p in stage.get("posts", [])),
                "statuses": [t["status"] for t in turns],
                "receipts": [t.get("confirmed") for t in turns],
                "first_read_or_output_s": first,
                "tokens": usage(turns, previous),
                "prompt_chars": [t.get("prompt_chars") for t in turns],
                "tools": [t["tools"] for t in turns],
                "sessions_resumed": [t["resuming"] for t in turns],
            }
        )
    for (task, mode, rt), items in sorted(groups.items()):
        n = len(items)
        counts = [sum(int(x["score"][i]) for x in items) for i in range(6)]
        durations = [x["seconds"] for x in items if x["seconds"] is not None]
        yield {
            "task": task,
            "mode": mode,
            "runtime": rt,
            "n": n,
            "passed": counts,
            "decision95": interval(counts[0], n),
            "all": sum(x["score"] == "111111" for x in items),
            "median_s": round(statistics.median(durations), 1) if durations else None,
            "items": items,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("--marks", type=Path, help="CSV with id and score (six binary digits)")
    args = parser.parse_args()
    if not args.marks:
        result = {"rubric": RUBRIC, "answers": blind(args.paths)}
    else:
        with args.marks.open(encoding="utf-8-sig", newline="") as f:
            marks = {}
            for row in csv.DictReader(f):
                if row["id"] in marks:
                    raise ValueError("重复评分")
                marks[row["id"]] = row["score"]
        result = list(metrics(args.paths, marks))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
