"""Read one public paper per isolated session. No actions or model calls without explicit flags."""

import argparse
from pathlib import Path

from spur.config import DEFAULT_MODELS

from . import qasper, single
from .public_sources import CACHE
from .run import write


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--fetch", action="store_true", help="只在缺少数据时下载固定版本")
    parser.add_argument("--live", action="store_true", help="将公开论文题目交给真实模型")
    parser.add_argument("--split", choices=qasper.SPLITS, default="base")
    parser.add_argument("--ids", nargs="+")
    parser.add_argument("--runtimes", nargs="+", choices=DEFAULT_MODELS, default=["agy"])
    parser.add_argument("--modes", nargs="+", choices=single.MODES, default=["native", "spur"])
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    questions, keys, meta = qasper.tasks(args.cache, args.split, args.fetch)
    ids = args.ids or list(questions)
    if not set(ids) <= questions.keys():
        parser.error("请核对题组和编号。")
    try:
        plan = single.schedule(ids, args.runtimes, args.modes)
    except ValueError as exc:
        parser.error(str(exc))
    manifest = {
        **single.protocol(plan, "Nora"),
        "split": args.split,
        "questions": {k: meta[k] for k in ids},
        "sources": {
            "qasper": {"url": qasper.URL, "sha256": qasper.DATA, "archive_sha256": qasper.ARCHIVE}
        },
        "parallel": args.parallel,
    }

    def attempt(base, checks, trial):
        qid, name = trial["id"], trial["name"]
        prompt, files = questions[qid]
        turn = single.solve(base, checks, name, trial["engine"], trial["mode"], prompt, files, "Nora")
        valid = turn["status"] == "done"
        result = qasper.grade(keys[qid], turn["answer"]) if valid else None
        write(base.root / name / "score.json", {**trial, "status": turn["status"], "grade": result})
        print(name, turn["status"], result, turn["seconds"], flush=True)
        return valid

    single.execute(manifest, args.runtimes, attempt, args.parallel, args.live)


if __name__ == "__main__":
    main()
