"""Exercise file delivery using the actual read, compute and save paths."""

import argparse

from spur.config import DEFAULT_MODELS
from spur.db import transaction
from spur.materials import digest

from . import single
from .office_cases import CASES
from .office_grade import EXPECTED, grade
from .run import write


def assess(db_path, qid, turn):
    with transaction(db_path, write=False) as db:
        artifacts = {
            row["name"]: row["data"]
            for row in db.execute("SELECT name,data FROM artifacts WHERE turn_id=?", (turn["id"],))
            if row["name"] in EXPECTED[qid]
        }
    return grade(qid, turn["answer"], artifacts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="真实调用模型。默认只展示计划。")
    parser.add_argument("--ids", nargs="+", choices=CASES, default=list(CASES))
    parser.add_argument("--modes", nargs="+", choices=single.MODES, default=["native", "spur"])
    parser.add_argument("--runtimes", nargs="+", choices=DEFAULT_MODELS, default=list(DEFAULT_MODELS))
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    try:
        plan = single.schedule(args.ids, args.runtimes, args.modes)
    except ValueError as exc:
        parser.error(str(exc))
    manifest = {
        **single.protocol(plan),
        "questions": {
            k: {
                "group": "office",
                "sha256": digest(CASES[k].ask.encode()),
                "files": {f: digest(v.encode()) for f, v in CASES[k].files.items()},
            }
            for k in args.ids
        },
        "parallel": args.parallel,
    }

    def attempt(base, checks, trial):
        qid, name = trial["id"], trial["name"]
        task = CASES[qid]
        turn = single.solve(base, checks, name, trial["engine"], trial["mode"], task.ask, task.files)
        valid = turn["status"] == "done"
        score = assess(base.root / name / base.database.name, qid, turn) if valid else None
        write(base.root / name / "score.json", {**trial, "status": turn["status"], "grade": score})
        print(name, turn["status"], score, turn["seconds"], flush=True)
        return valid

    single.execute(manifest, args.runtimes, attempt, args.parallel, args.live)


if __name__ == "__main__":
    main()
