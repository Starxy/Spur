"""Recheck complete single-agent studies offline. Reads only local plans, receipts and artifacts."""

import argparse
import csv
import json
import math
import sqlite3
import statistics
from collections import defaultdict
from contextlib import closing
from itertools import product
from pathlib import Path

from spur.materials import digest

from . import check_answers, office_grade, qasper, single
from .office_cases import CASES
from .public_sources import CACHE
from .public_tasks import tasks


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def alternate_totals(reply, files):
    """Post hoc sensitivity only. Do not change the primary grade or the original artifact."""
    if "totals.csv" not in files:
        return False
    try:
        rows = office_grade.table(files["totals.csv"].decode("utf-8-sig"))
    except (ValueError, csv.Error):
        return False
    grouped = ["", "CNY", "1", "0", "0", "8.35", "8.35"]
    expected = office_grade.table(office_grade.CSV["totals.csv"])
    return (
        rows == [expected[0], grouped, *expected[1:]]
        and not office_grade.check_file("issues.csv", files.get("issues.csv"))
        and all(n in reply for n in office_grade.EXPECTED["totals"])
    )


def verify_attempt(directory, spec, plan, prompt, key):
    turn = read(directory / "turn.json")
    score = read(directory / "score.json")
    engine, mode, qid = spec["engine"], spec["mode"], spec["id"]
    question = plan["questions"][qid]
    require(digest(prompt.encode()) == question["sha256"], "题面与计划不符")
    with closing(
        sqlite3.connect((directory / "workbench.sqlite3").as_uri() + "?mode=ro", uri=True)
    ) as db:
        db.row_factory = sqlite3.Row
        (message,) = db.execute("SELECT id,body,answer,status,sent_at FROM turns").fetchall()
        (receipt,) = db.execute("SELECT * FROM context_receipts").fetchall()
        require(
            message["body"] == prompt
            and message["id"] == turn["id"] == receipt["turn_id"]
            and message["sent_at"] == turn["sent_at"]
            and turn["sent_at"]
            and message["status"] == turn["status"] == receipt["outcome"] == "done"
            and message["answer"] == turn["answer"]
            and turn["answer"],
            "原始消息或答复不符",
        )
        require(
            turn["actual_model"] == receipt["actual_model"] == plan["models"][engine]
            and turn["effort"] == receipt["effort"] == plan["effort"]
            and receipt["method"]
            == turn["method"]
            == {"codex": "thread/start", "agy": "session/new"}[engine]
            and all(turn[k] == receipt[k] for k in ("role_sha256", "prompt_sha256", "runtime_version"))
            and turn["usage"] == json.loads(receipt["usage_json"] or "null"),
            "模型、会话或用量回执不符",
        )
        scope = json.loads(receipt["scope_json"])
        environment, grants = single.PROFILES[plan.get("profile", single.PERSON)]
        tools = {"read_material", *grants}
        skills = plan["skills"] if mode == "spur" else {}
        if skills:
            tools.add("read_skill")
        require(
            scope == turn["scope"]
            and scope["runtime"] == engine
            and scope["terminal"] == "off"
            and scope["environment"] == environment
            and set(scope["tools"]) == tools
            and sorted(s["sha256"] for s in scope["skills"]) == sorted(skills.values()),
            "工具或技能授权不符",
        )
        inputs = db.execute("SELECT name,data FROM materials").fetchall()
        files = {r["name"]: digest(r["data"]) for r in inputs}
        require(
            len(inputs) == len(files)
            and files == question.get("files", {})
            and sorted(m["sha256"] for m in scope["materials"]) == sorted(files.values()),
            "输入材料与计划不符",
        )
        outputs = {
            r["name"]: r["data"]
            for r in db.execute(
                "SELECT name,data FROM artifacts WHERE turn_id=? ORDER BY name", (turn["id"],)
            )
        }
        require(
            turn["files"]
            == [
                {"name": name, "sha256": digest(data), "size": len(data)}
                for name, data in outputs.items()
            ],
            "已提交的文件与记录不符",
        )
        runs = [
            json.loads(r[0] or "{}").get("exit_code")
            for r in db.execute("SELECT result_json FROM experiments")
        ]
        reads = db.execute(
            "SELECT count(*) FROM events WHERE kind='skill' AND title LIKE '读取技能%'"
        ).fetchone()[0]

    if question["group"] == "office":
        grade = office_grade.grade(qid, turn["answer"], outputs)
    elif question["group"] == "qasper":
        grade = qasper.grade(key, turn["answer"])
    else:
        grade = check_answers.grade(key, turn["answer"])
    require(score == {**spec, "status": "done", "grade": grade}, "重判与原始评分不符")
    seconds = turn["seconds"]
    require(seconds > 0 and math.isfinite(seconds), "耗时无效")
    return {
        **spec,
        "group": question["group"],
        "question_sha256": question["sha256"],
        "model": turn["actual_model"],
        "runtime_version": turn["runtime_version"],
        "effort": turn["effort"],
        "pass": grade["pass"],
        **(
            {k: grade[k] for k in ("format", "answer_pass", "evidence_f1")}
            if "evidence_f1" in grade
            else {}
        ),
        "seconds": seconds,
        "tokens": (turn["usage"] or {}).get("totalTokens"),
        "skill_reads": reads,
        "runs": len(runs),
        "errors": sum(code != 0 for code in runs),
        "alternate_totals": qid == "totals" and alternate_totals(turn["answer"], outputs),
    }


def verify(directory, cache=CACHE):
    directory = directory.resolve()
    plan = read(directory / "plan.json")
    schedule = plan["schedule"]
    engines = {s["engine"] for s in schedule}
    modes = {s["mode"] for s in schedule}
    expected = set(product(plan["questions"], engines, modes))
    require(
        engines <= {"codex", "agy"}
        and modes <= set(single.MODES)
        and len(schedule) == len(expected) == plan["max_model_turns"] > 0
        and {(s["id"], s["engine"], s["mode"]) for s in schedule} == expected,
        "计划缺少配对或包含重复试次",
    )
    groups = {q["group"] for q in plan["questions"].values()}
    if groups == {"qasper"}:
        questions, keys, meta = qasper.tasks(cache, plan["split"])
        require(
            plan.get("profile") == "林溪" and all(meta[k] == v for k, v in plan["questions"].items()),
            "论文原件与题目不符",
        )
        prompts = {k: q[0] for k, q in questions.items()}
    elif groups == {"office"}:
        prompts = {k: t.ask for k, t in CASES.items()}
        keys = {}
        for qid, info in plan["questions"].items():
            files = {k: digest(v.encode()) for k, v in CASES[qid].files.items()}
            require(info["files"] == files, "原始办公材料与计划不符")
    else:
        questions, keys = tasks(cache, plan["split"], groups)
        prompts = {k: q.text for k, q in questions.items()}
        require(all(questions[k].group == q["group"] for k, q in plan["questions"].items()), "题组不符")
    rows = []
    for spec in schedule:
        qid, name = spec["id"], spec["name"]
        require(qid in prompts and name == f"{qid}-{spec['engine']}-{spec['mode']}", "试次名称不符")
        try:
            rows.append(verify_attempt(directory / name, spec, plan, prompts[qid], keys.get(qid)))
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"{name} 无法复核，整组未计分。{exc}") from exc
    return rows


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["group"], row["engine"], row["mode"]].append(row)
    for (group, engine, mode), items in sorted(groups.items()):
        tokens = [i["tokens"] for i in items]
        yield {
            "group": group,
            "engine": engine,
            "mode": mode,
            "n": len(items),
            "passed": sum(i["pass"] for i in items),
            **(
                {
                    "valid": sum(i["format"] for i in items),
                    "answer_passed": sum(i["answer_pass"] for i in items),
                    "evidence_f1": round(statistics.mean(i["evidence_f1"] for i in items), 4),
                }
                if group == "qasper"
                else {}
            ),
            "median_s": round(statistics.median(i["seconds"] for i in items), 3),
            "tokens": sum(tokens) if None not in tokens else None,
            "skill_reads": sum(i["skill_reads"] for i in items),
            "runs": sum(i["runs"] for i in items),
            "errors": sum(i["errors"] for i in items),
            "alternate_totals": sum(i["alternate_totals"] for i in items),
            "misses": [i["id"] for i in items if not i["pass"]],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path, help="含 plan.json 的完整试次目录")
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--detail", action="store_true", help="列出逐题结果，不输出原始题目、答复和文件")
    args = parser.parse_args()
    rows = verify(args.study, args.cache)
    print(json.dumps(rows if args.detail else list(summarize(rows)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
