"""Matched live study on isolated workbenches. Without --live just print the locked plan."""

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from spur import jobs, rooms, worker
from spur.config import DEFAULT_MODELS, Paths
from spur.db import Problem, init, new_id, rows, transaction
from spur.materials import digest
from spur.workspace import directory

from . import clock_case as case
from .run import Trial, write
from .study import audit, drain

MODES = ("native", "assign", "mixed", "split")


def collect(db_path, traces):
    turns = audit(db_path, traces)
    with transaction(db_path, write=False) as db:
        for turn in turns:
            # Only the workbench events are authoritative here. This probe does not
            # install the separate wire observer used by the larger study.
            trace = turn.pop("trace")
            turn["seconds"] = trace and trace["seconds"]
            turn["runs"] = rows(
                db,
                "SELECT tool,summary,sha256 FROM research_runs WHERE turn_id=? ORDER BY rowid",
                (turn["id"],),
            )
            turn["notes"] = rows(
                db,
                "SELECT kind,body,limits,next_step FROM findings WHERE turn_id=? ORDER BY rowid",
                (turn["id"],),
            )
    return turns


def receipts(path, traces):
    ids = [item["id"] for item in traces]
    turns = [t for t in collect(path, traces) if t["id"] in ids]
    with transaction(path, write=False) as db:
        runs = rows(
            db,
            """SELECT id,turn_id,script,sha256,json_extract(result_json,'$.exit_code') AS exit_code
               FROM experiments WHERE turn_id IN (SELECT value FROM json_each(?)) ORDER BY rowid""",
            (json.dumps(ids),),
        )
    return turns, runs


def exercise(paths, mode, trial_plan, checks):
    """No recovery prompt, hand-picked revision or substitution of a draft for a report."""
    init(paths.database)
    connections = worker.Connections(paths)
    connections.checks.update(checks)
    for runtime in checks:
        connections.ready[runtime].set()
    trial = Trial(paths, mode, "codex")
    variant = trial_plan["variant"]
    releases = case.open_inputs if trial_plan.get("probe") == "open" else case.releases
    result = []
    for i, files in enumerate(releases(variant)):
        question = trial_plan["boundary"] + trial_plan["questions"][i]
        if mode == "native" and result:
            question += "\n上次答复（仅供参考）\n" + result[-1]["body"]
        trial.submit(question, files, continue_reports=i > 0)
        traces = []
        start = time.monotonic()
        drain(paths, connections, mode == "native", start, traces)
        elapsed = round(time.monotonic() - start, 2)
        turns, runs = receipts(paths.database, traces)
        posts = []
        if trial.room:
            room = rooms.detail(paths.database, trial.room["id"])
            write(paths.root / "room.json", room)
            posts = [p for p in room["posts"] if p["root_id"] == trial.ids[-1]]
            trial.report = next(
                (
                    p
                    for p in posts
                    if p["kind"] == "submit_report"
                    or (p["kind"] == "submit_result" and p["reply_to"] == p["root_id"])
                ),
                None,
            )
            body = trial.report["body"] if trial.report else ""
        else:
            body = turns[-1]["answer"] if turns and turns[-1]["status"] == "done" else ""
        grade = case.grade(body, trial_plan["expected"][i])
        record = {
            "stage": i + 1,
            "seconds": elapsed,
            "turns": turns,
            "runs": runs,
            "post_kinds": [p["kind"] for p in posts],
            "body": body,
            "grade": grade,
        }
        result.append(record)
        write(paths.root / "result.json", result)
        print(
            mode,
            variant,
            i + 1,
            elapsed,
            [t["status"] for t in turns],
            record["post_kinds"],
            [r["exit_code"] for r in runs],
            sum(grade.values()),
            "/",
            len(grade),
            flush=True,
        )
        if not body or any(t["status"] != "done" for t in turns):
            break
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use live model quota")
    parser.add_argument("--open-question", action="store_true", help="单次开放题，无更正或异常提示")
    parser.add_argument("--modes", nargs="+", choices=MODES, default=MODES[:3])
    parser.add_argument("--variants", nargs="+", type=int, choices=(0, 1, 2, 3))
    args = parser.parse_args()
    variants = (0, 1, 2, 3) if args.open_question else (0, 1)
    args.variants = args.variants or variants
    if set(args.variants) - set(variants):
        parser.error("原三轮任务只有 0、1 两种情景。")
    if len(set(args.modes)) != len(args.modes) or len(set(args.variants)) != len(args.variants):
        parser.error("重复的试次选项。")
    runtimes = ["codex", "agy"] if {"mixed", "split"}.intersection(args.modes) else ["codex"]
    folder = Path(rooms.__file__).parent
    manifest = {
        "models": {rt: DEFAULT_MODELS[rt] for rt in runtimes},
        "modes": args.modes,
        "cases": [case.plan(v, open_question=args.open_question) for v in args.variants],
        "sources": {path.name: digest(path.read_bytes()) for path in sorted(folder.glob("*.py"))},
        "driver": digest(Path(__file__).read_bytes()),
        "case": digest(Path(case.__file__).read_bytes()),
        "deadline_s": jobs.TIMEOUT,
        "max_deliveries": rooms.MAX_DELIVERIES,
        "benchmark": {
            name: digest(Path(__file__).with_name(name + ".py").read_bytes())
            for name in ("run", "study", "direct", "clock_run", "clock_sources")
        },
    }
    if not args.live:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return
    parent = Path(os.environ["LOCALAPPDATA"]).resolve()
    paths = Paths(directory(parent, "SpurBench", "clock-" + new_id()[:12]), Paths.local().codex)
    print(paths.root, flush=True)
    write(paths.root / "plan.json", manifest)
    con = worker.Connections(paths)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(con.inspect, runtimes))
    for runtime, check in con.snapshot().items():
        if check.get("error") or DEFAULT_MODELS[runtime] not in {m["id"] for m in check["models"]}:
            raise Problem(f"{runtime} 未确认预设模型，未发题。")
        if runtime == "codex" and not check.get("python"):
            raise Problem("Codex Python 沙箱未就绪，未发题。")
    for trial_plan in manifest["cases"]:
        variant = trial_plan["variant"]
        for mode in args.modes if variant == 0 else reversed(args.modes):
            root = paths.root / f"{variant}-{mode}"
            root.mkdir()
            exercise(Paths(root, paths.codex), mode, trial_plan, con.snapshot())


if __name__ == "__main__":
    main()
