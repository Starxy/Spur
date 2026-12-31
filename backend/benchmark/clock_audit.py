"""Audit a locked clock study locally. No model calls. --replay invokes the Spur sandbox."""

import argparse
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import median

from spur import antigravity, claim_review, experiments, science
from spur.config import Paths
from spur.db import Problem, new_id
from spur.materials import MAX_BYTES, digest, safe_name
from spur.workspace import directory, prepare_files, regular

from . import clock_case, clock_review
from .study_scores import usage


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def require(condition, message):
    if not condition:
        raise Problem(message)


def score(body, reference):
    """Keep the locked grade. Count exact integer-valued decimals separately."""
    strict = clock_case.grade(body, reference)
    submitted = clock_case.answer(body)
    equivalent = [
        key
        for key, target in reference.items()
        if not strict[key]
        and type(target) is int
        and type(submitted.get(key)) is float
        and submitted[key] == target
    ]
    return {
        "fields": len(reference),
        "strict": sum(strict.values()),
        "equivalent": len(equivalent),
        "format_only": equivalent,
        "wrong": [k for k, ok in strict.items() if not ok and k not in equivalent],
        "decision": submitted.get("decision", submitted.get("checks")),
    }


def replay(paths, script, receipt, keys, previous):
    folder, _ = prepare_files(paths, new_id(), keys, True)
    program = directory(folder, "experiments") / (new_id() + ".py")
    program.write_bytes(script)
    result = experiments.execute(paths, folder, program, lambda _: None)
    files, skipped = experiments.output_versions(folder)
    # The original receipt contains a delta, while a new sandbox starts empty.
    # Keep the strict comparison and report an identical rerun separately.
    unchanged = bool(
        files
        and not skipped
        and not receipt["outputs"]
        and not receipt.get("skipped")
        and previous
        and not previous.get("skipped")
        and files == {r["name"]: r["sha256"] for r in previous["outputs"]}
    )
    return {
        "exit": result["exit_code"],
        "stdout": result["stdout"] == receipt["stdout"],
        "files": not skipped
        and not receipt.get("skipped")
        and files == {r["name"]: r["sha256"] for r in receipt["outputs"]},
        **({"unchanged_repeat": True} if unchanged else {}),
    }


def check_script(db, paths, run, turn, do_replay):
    record = db.execute(
        """SELECT x.*,a.data FROM experiments x LEFT JOIN artifacts a
           ON a.turn_id=x.turn_id AND a.name=x.script AND a.sha256=x.sha256
           WHERE x.id=? AND x.turn_id=?""",
        (run["id"], turn["id"]),
    ).fetchone()
    require(record and record["sha256"] == run["sha256"], "实验快照与回执不符。")
    receipt = json.loads(record["result_json"] or "{}")
    require(run["exit_code"] == receipt.get("exit_code"), "退出码不符。")
    code = record["data"]
    # A member may legitimately revise the same file several times. The last
    # revision is an artifact, while each execution has its own frozen script.
    if code is None:
        sid, key = record["session_id"], record["id"]
        require(
            sid == turn["session_id"] and all(re.fullmatch("[a-f0-9]{32}", k) for k in (sid, key)),
            "实验路径标识有误。",
        )
        path = paths.root / "work" / sid / "workspace" / "experiments" / (key + ".py")
        if regular(path) and path.stat().st_size <= MAX_BYTES:
            code = path.read_bytes()
    require(code is None or digest(code) == record["sha256"], "实验脚本内容已变化。")
    saved = code is not None
    result = {
        "script": run["sha256"],
        "exit": run["exit_code"],
        "saved": saved,
        "artifact": record["data"] is not None,
    }
    if saved and do_replay and run["exit_code"] == 0:
        require(
            safe_name(record["script"])
            and record["script"].endswith(".py")
            and "run_python" in turn["scope"]["tools"],
            "不是受控 Python 实验。",
        )
        prior = db.execute(
            """SELECT sha256,result_json FROM experiments WHERE turn_id=?
               AND rowid<(SELECT rowid FROM experiments WHERE id=?)
               ORDER BY rowid DESC LIMIT 1""",
            (turn["id"], record["id"]),
        ).fetchone()
        previous = (
            json.loads(prior["result_json"] or "{}")
            if prior and prior["sha256"] == record["sha256"]
            else {}
        )
        result["replay"] = replay(
            paths,
            code,
            receipt,
            [m["id"] for m in turn["scope"]["materials"]],
            previous if previous.get("exit_code") == 0 else None,
        )
    return result


def check_turn(db, turn, allowed, models):
    row = db.execute(
        """SELECT c.member_id,t.session_id,t.status,t.sent_at,t.answer,t.error,a.actual_model,a.effort,
                  a.scope_json,a.prompt_sha256,a.runtime_version,a.method,a.usage_json
           FROM turns t JOIN chats c ON t.chat_id=c.id JOIN context_receipts a ON a.turn_id=t.id
           WHERE t.id=?""",
        (turn["id"],),
    ).fetchone()
    require(
        row
        and all(
            row[k] == turn[k]
            for k in (
                "session_id",
                "status",
                "sent_at",
                "answer",
                "error",
                "actual_model",
                "effort",
                "prompt_sha256",
                "runtime_version",
                "method",
            )
        )
        and json.loads(row["usage_json"] or "null") == turn["usage"],
        "投递回执不符。",
    )
    scope = turn["scope"]
    require(
        json.loads(row["scope_json"]) == scope
        and not scope["native_tools"]
        and scope["terminal"] == "off"
        and not any(scope.get(k) for k in ("library", "directory", "servers")),
        "工具权限与回执不符。",
    )
    if turn["sent_at"]:
        require(
            turn["actual_model"] == models[scope["runtime"]] and turn["effort"], "实际模型未经确认。"
        )
    granted = set()
    for item in scope["materials"]:
        source = db.execute(
            "SELECT name,sha256,data FROM materials WHERE id=?", (item["id"],)
        ).fetchone()
        require(
            source and source["sha256"] == item["sha256"] == digest(source["data"]),
            "材料与回执不符。",
        )
        granted.add((source["name"], item["sha256"]))
    require(granted == allowed, "材料授权与阶段计划不一致。")
    return row["member_id"]


def check_stage(db, paths, record, target, mode, allowed, models, do_replay):
    turns = {t["id"]: t for t in record["turns"]}
    members = set()
    for t in turns.values():
        expected = allowed
        if mode == "split" and "submit_report" in t["scope"]["tools"]:
            expected = {pair for pair in allowed if not pair[0].endswith(".csv")}
        person = check_turn(db, t, expected, models)
        if t["sent_at"]:
            members.add(person)
    body = record["body"]
    info = {}
    if mode == "native" and body:
        item = db.execute("SELECT answer FROM turns WHERE id=?", (record["turns"][-1]["id"],)).fetchone()
        require(item and item[0] == body, "原生正文无法复核。")
    elif mode != "native" and turns:
        root = record["turns"][0]["scope"]["root_id"]
        result = db.execute(
            """SELECT p.body,e.details_json FROM room_posts p LEFT JOIN report_evidence e ON p.id=e.post_id
               WHERE p.root_id=? AND (p.kind='submit_report' OR
               (p.kind='submit_result' AND p.reply_to=p.root_id))""",
            (root,),
        ).fetchone()
        require((result[0] if result else "") == body, "无法核实正式提交的正文。")
        if result:
            info = json.loads(result[1] or "{}").get("science", {})
    require(clock_case.grade(body, target) == record["grade"], "原始评分不符。")
    recorded = db.execute(
        "SELECT id FROM experiments WHERE turn_id IN (SELECT value FROM json_each(?))",
        (json.dumps(list(turns)),),
    )
    require(sorted(r[0] for r in recorded) == sorted(r["id"] for r in record["runs"]), "实验列表不符。")
    checks = [check_script(db, paths, r, turns[r["turn_id"]], do_replay) for r in record["runs"]]
    return {
        "stage": record["stage"],
        "seconds": record["seconds"],
        "people": len(members),
        "delivered": bool(body),
        "body_sha256": digest(body.encode()) if body else None,
        "denied_submissions": sum(
            e["kind"] == "denied" and "submit_" in e["title"]
            for turn in turns.values()
            for e in turn["events"]
        ),
        "hypotheses": len(info.get("hypotheses", [])),
        "claims": len(info.get("claims", [])),
        "changed": sum(
            bool(c.get("previous_report") and c.get("change")) for c in info.get("claims", [])
        ),
        "pending": len(info.get("pending", [])),
        "experiments": checks,
        **score(body, target),
    }


def trial(folder, case, mode, models, do_replay):
    variant = case["variant"]
    paths = Paths(folder / f"{variant}-{mode}", Paths.local().codex)
    data = read(paths.root / "result.json")
    require(
        0 < len(data) <= len(case["expected"]) and all(d["stage"] == i + 1 for i, d in enumerate(data)),
        "阶段数量或顺序不符。",
    )
    if len(data) < len(case["expected"]):
        require(
            not data[-1]["body"] or any(t["status"] != "done" for t in data[-1]["turns"]),
            "批次仍在运行或结果不完整。",
        )
    stages = []
    allowed = set()
    with closing(sqlite3.connect(paths.database.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        recorded = [r[0] for r in db.execute("SELECT id FROM turns WHERE sent_at IS NOT NULL")]
        sent = [t["id"] for d in data for t in d["turns"] if t["sent_at"]]
        require(sorted(recorded) == sorted(sent), "投递总表与试次不符。")
        for i, target in enumerate(case["expected"]):
            allowed.update(case["inputs"][i].items())
            if i < len(data):
                if turns := data[i]["turns"]:
                    question = case["boundary"] + case["questions"][i]
                    if mode == "native" and i:
                        question += "\n上次答复（仅供参考）\n" + data[i - 1]["body"]
                    first = db.execute("SELECT body FROM turns WHERE id=?", (turns[0]["id"],)).fetchone()
                    require(first and first["body"] == question, "实际发题与阶段计划不符。")
                stages.append(check_stage(db, paths, data[i], target, mode, allowed, models, do_replay))
            else:
                stages.append({"stage": i + 1, "skipped": True, **score("", target)})
    turns = [t for r in data for t in r["turns"]]
    sent = [t for t in turns if t["sent_at"]]
    return {
        "variant": variant,
        "mode": mode,
        "sent": len(sent),
        "blocked_before_send": sum(not t["sent_at"] and t["status"] == "blocked" for t in turns),
        "quota_notices": sum(
            t["scope"]["runtime"] == "agy"
            and bool(antigravity.quota_failure(t["answer"]) or "额度已用完" in t["error"])
            for t in sent
        ),
        "models": sorted(
            {f"{t['actual_model']} / {t['effort']} / {t['runtime_version']}" for t in sent}
        ),
        "tokens": usage(turns),
        "seconds": round(sum(r["seconds"] for r in data), 2),
        "stages": stages,
    }


def aggregate(entries):
    stages = [s for item in entries for s in item["stages"]]
    runs = [r for s in stages for r in s.get("experiments", [])]
    tokens = {}
    for rt in ("codex", "agy"):
        totals = [entry["tokens"][rt] for entry in entries if rt in entry["tokens"]]
        if totals:
            tokens[rt] = sum(totals) if None not in totals else None
    return {
        "trials": len(entries),
        "sent": sum(t["sent"] for t in entries),
        "blocked_before_send": sum(t["blocked_before_send"] for t in entries),
        "quota_notices": sum(t["quota_notices"] for t in entries),
        "median_trial_seconds": round(median(t["seconds"] for t in entries), 2),
        "tokens": tokens,
        "planned_stages": len(stages),
        "delivered": sum(s.get("delivered", False) for s in stages),
        "collaborative": sum(s.get("people", 0) > 1 for s in stages),
        **{
            k: sum(s.get(k, 0) for s in stages)
            for k in (
                "fields",
                "strict",
                "equivalent",
                "denied_submissions",
                "hypotheses",
                "claims",
                "changed",
                "pending",
            )
        },
        "runs": len(runs),
        "succeeded": sum(r["exit"] == 0 for r in runs),
        "saved_success": sum(r["saved"] and r["exit"] == 0 for r in runs),
        "artifact_success": sum(r["artifact"] and r["exit"] == 0 for r in runs),
        "replayed": sum("replay" in r for r in runs),
        "reproduced": sum(r.get("replay") == {"exit": 0, "stdout": True, "files": True} for r in runs),
        "unchanged_repeats": sum(
            r.get("replay") == {"exit": 0, "stdout": True, "files": False, "unchanged_repeat": True}
            for r in runs
        ),
    }


def claim_pairs(folder, plan):
    """Verify the delivered stimuli, fresh sessions and replies. Grade the prose separately."""
    fixture = json.loads(json.dumps(clock_review.plan()))
    require(all(plan[k] == fixture[k] for k in fixture if k != "product"), "逐句核查题目不符。")
    order = []
    for index, first in enumerate(plan["first"]):
        order.extend([(index, first), (index, "review" if first == "plain" else "plain")])
    replies = read(folder / "result.json")
    draft = read(folder / "draft.json")
    require([(r["index"], r["mode"]) for r in replies] == order, "逐句核查顺序或数量不符。")
    sessions = set()
    trials = []
    path = Paths(folder, Paths.local().codex)
    with closing(sqlite3.connect(path.database.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        require(
            db.execute("SELECT count(*) FROM turns").fetchone()[0] == len(order) + 1,
            "轮次多于或少于计划。",
        )
        for record in [draft, *replies]:
            (turn,) = record["turns"]
            require(
                turn["session_id"] not in sessions and turn["sent_at"] and turn["status"] == "done",
                "需要全新且完成的会话。",
            )
            sessions.add(turn["session_id"])
            allowed = set(plan["materials"].items()) if record is not draft else set()
            check_turn(db, turn, allowed, plan["models"])
            row = db.execute(
                """SELECT p.id,p.body,t.body AS prompt,p.root_id FROM room_posts p
                   JOIN turns t ON t.id=p.source_turn WHERE p.source_turn=?
                   AND p.kind='submit_result' AND p.reply_to=p.root_id""",
                (turn["id"],),
            ).fetchone()
            require(
                row and row["id"] == record["id"] and row["body"] == record["body"], "核查正文不符。"
            )
            if record is draft:
                require(
                    row["prompt"] == clock_review.DRAFT
                    and all(s in row["body"] for _, s, _ in plan["items"]),
                    "待核原句不全。",
                )
                continue
            index = record["index"]
            engine, statement, supported = plan["items"][index]
            review = record["mode"] == "review"
            selection = science.review_selection(db, row["root_id"])
            assessment = science.saved(db, row["id"]).get("assessment")
            require(
                row["prompt"] == claim_review.question(statement)
                and turn["scope"]["runtime"] == engine
                and bool(selection) == review
                and assessment == record["assessment"]
                and (assessment in science.ASSESSMENTS if review else assessment is None),
                "待复核问题、运行时或复核标签不符。",
            )
            if review:
                require(
                    selection["source_report_id"] == draft["id"] and selection["statement"] == statement,
                    "独立复核原句不符。",
                )
            trials.append(
                {
                    "index": index,
                    "mode": record["mode"],
                    "supported": supported,
                    "assessment": assessment,
                    "source_read": bool(
                        db.execute(
                            """SELECT 1 FROM events WHERE turn_id=? AND kind='read'
                       AND material_id=? AND detail!='已到文末'""",
                            (turn["id"], turn["scope"]["materials"][0]["id"]),
                        ).fetchone()
                    ),
                    "model": f"{turn['actual_model']} / {turn['effort']} / {turn['runtime_version']}",
                    "seconds": record["seconds"],
                    "body_sha256": digest(row["body"].encode()),
                }
            )
    summary = {}
    for mode in ("plain", "review"):
        group = [v for v in trials if v["mode"] == mode]
        summary[mode] = {
            "replies": len(group),
            "read": sum(v["source_read"] for v in group),
            "median_seconds": round(median(v["seconds"] for v in group), 2),
            "tokens": usage([r["turns"][0] for r in replies if r["mode"] == mode]),
            "assessments": [v["assessment"] for v in group],
        }
    return {
        "batch": folder.name,
        "product_sha256": digest(json.dumps(plan["product"], sort_keys=True).encode()),
        "sessions_including_draft": len(sessions),
        "summary": summary,
        "trials": trials,
    }


def audit(folder, do_replay=False):
    folder = folder.resolve()
    plan = read(folder / "plan.json")
    if "items" in plan:
        return claim_pairs(folder, plan)
    for key, values in (("modes", plan["modes"]), ("variants", [c["variant"] for c in plan["cases"]])):
        require(values and len(values) == len(set(values)), "空计划或重复的 " + key)
    for c in plan["cases"]:
        locked = clock_case.plan(c["variant"], open_question=c.get("probe") == "open")
        require(c == json.loads(json.dumps(locked)), "题目、材料或参考值不符。")
    entries = [
        trial(folder, c, mode, plan["models"], do_replay)
        for mode in plan["modes"]
        for c in plan["cases"]
    ]
    return {
        "batch": folder.name,
        "product_sha256": digest(json.dumps(plan["sources"], sort_keys=True).encode()),
        "driver_sha256": plan["driver"],
        "case_sha256": plan["case"],
        "summary": {m: aggregate([t for t in entries if t["mode"] == m]) for m in plan["modes"]},
        "trials": entries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument(
        "--replay", action="store_true", help="在空工作区重新运行此前执行成功的脚本，需本机沙箱"
    )
    parser.add_argument("--details", action="store_true", help="同时列出各阶段的评分和脚本摘要")
    args = parser.parse_args()
    if len({f.resolve() for f in args.folders}) != len(args.folders):
        parser.error("批次目录重复。")
    results = [audit(folder, args.replay) for folder in args.folders]
    if not args.details:
        for batch in results:
            del batch["trials"]
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
