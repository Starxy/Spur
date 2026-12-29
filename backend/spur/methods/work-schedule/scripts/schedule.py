"""Finish-to-start planning in working days with a backwards slack pass."""

import json
import re
from datetime import date, timedelta
from graphlib import TopologicalSorter
from pathlib import Path


def plan(config):
    start = date.fromisoformat(config["start"])
    deadline = date.fromisoformat(config["deadline"]) if config.get("deadline") else None
    holidays = {date.fromisoformat(day) for day in config.get("holidays", [])}
    tasks = config["tasks"]
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 300:
        raise ValueError("需要 1 至 300 项任务")
    days, edges = {}, {}
    for task in tasks:
        key, duration, deps = task["id"], task["days"], task["after"]
        if not isinstance(key, str) or not key.strip() or key in edges:
            raise ValueError("任务名称为空或重复")
        if type(duration) is not int or not 1 <= duration <= 1000:
            raise ValueError(f"{key} 的工期需要 1 至 1000 个工作日")
        if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
            raise ValueError(f"{key} 的前置项需要编号数组")
        days[key], edges[key] = duration, deps
    if any(d not in edges for deps in edges.values() for d in deps):
        raise ValueError("存在未登记的前置任务")
    order = list(TopologicalSorter(edges).static_order())
    finish = {}
    for key in order:
        finish[key] = days[key] + max((finish[d] for d in edges[key]), default=0)
    span = max(finish.values())
    latest = dict.fromkeys(order, span)
    for key in reversed(order):
        for prior in edges[key]:
            latest[prior] = min(latest[prior], latest[key] - days[key])
    calendar = []
    current = start
    while len(calendar) < span:
        if current.weekday() < 5 and current not in holidays:
            calendar.append(current)
        if len(calendar) < span:
            current += timedelta(days=1)
    return {
        "finish": str(calendar[-1]),
        "on_time": calendar[-1] <= deadline if deadline else None,
        "working_days": span,
        "tasks": {
            k: {
                "start": str(calendar[finish[k] - days[k]]),
                "finish": str(calendar[finish[k] - 1]),
                "slack": latest[k] - finish[k],
            }
            for k in order
        },
    }


if __name__ == "__main__":
    try:
        output = Path("outputs")
        output.mkdir(exist_ok=True)
        file = output / "plan.json"
        if not file.exists():
            (file,) = [
                p
                for p in Path("inputs").iterdir()
                if re.sub("^[a-f0-9]{32}_", "", p.name) == "plan.json"
            ]
        result = plan(json.loads(file.read_text("utf-8-sig")))
        (output / "schedule.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False))
    except (OSError, KeyError, TypeError, ValueError, OverflowError, AttributeError) as exc:
        raise SystemExit(f"无法排期，请检查 plan.json 与依赖关系。{exc}") from None
