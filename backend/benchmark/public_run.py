"""Local, paired diagnostics. Dry by default. Never submits scores to a leaderboard."""

import argparse
from pathlib import Path

from spur.config import DEFAULT_MODELS

from . import single
from .check_answers import grade
from .public_sources import CACHE, SOURCES
from .public_tasks import GROUPS, WRITING, tasks
from .run import write


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="会调用真实模型。默认只列出计划。")
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--groups", nargs="+", choices=GROUPS, default=list(GROUPS))
    parser.add_argument("--split", choices=WRITING, default="base")
    parser.add_argument("--ids", nargs="+")
    parser.add_argument("--modes", nargs="+", choices=single.MODES, default=["native", "spur"])
    parser.add_argument("--runtimes", nargs="+", choices=DEFAULT_MODELS, default=list(DEFAULT_MODELS))
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    prompts, keys = tasks(args.cache, args.split, args.groups)
    ids = args.ids or list(prompts)
    if not set(ids) <= prompts.keys():
        parser.error("题目不在指定划分或题组中。")
    for qid in ids:
        grade(keys[qid], "")  # Validate all registered rules before contacting either provider.
    try:
        plan = single.schedule(ids, args.runtimes, args.modes)
    except ValueError as exc:
        parser.error(str(exc))
    manifest = {
        **single.protocol(plan),
        "split": args.split,
        "questions": {k: {"group": prompts[k].group, "sha256": prompts[k].fingerprint} for k in ids},
        "sources": {k: {"url": v.url, "sha256": v.sha256} for k, v in SOURCES.items()},
        "parallel": args.parallel,
    }

    def attempt(base, checks, trial):
        qid, name = trial["id"], trial["name"]
        turn = single.solve(base, checks, name, trial["engine"], trial["mode"], prompts[qid].text, {})
        valid = turn["status"] == "done"
        result = grade(keys[qid], turn["answer"]) if valid else None
        write(base.root / name / "score.json", {**trial, "status": turn["status"], "grade": result})
        print(name, turn["status"], result and result["pass"], turn["seconds"], flush=True)
        return valid

    single.execute(manifest, args.runtimes, attempt, args.parallel, args.live)


if __name__ == "__main__":
    main()
