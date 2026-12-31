"""Try the design example in a disposable workbench. Default to preview; --live uses model quota."""

import argparse
import csv
import io
import json
import os
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from spur import design_case, memory, rooms, welcome, worker
from spur.config import DEFAULT_MODELS, Paths
from spur.db import Problem, init, new_id
from spur.materials import digest
from spur.models import Post
from spur.workspace import directory

from .research import collect
from .run import write
from .study import drain

ANSWER = (
    "本次只需要一份讨论方案。根据已有依据推荐一个最值得先核查的选择，"
    "写明哪些决定需要等补件后再做。不要申请数据、联络外部人员或开始真实分析。"
)


def cited_counts(body, raw):
    """Check only explicit file-line references to known eligible counts in this exercise."""
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    rows = [(row["endpoint"], int(row["eligible"]), reader.line_num) for row in reader]
    results = []
    for line in body.splitlines():
        cited = re.findall(r"《终点覆盖\.csv》\s*第\s*(\d+)\s*(?:[–—~至到-]\s*(\d+))?\s*行", line)
        if not cited:
            continue
        ranges = [[int(a), int(b or a)] for a, b in cited]
        for label, value, source_line in rows:
            if label not in line or not re.search(rf"(?<!\d)(?:{value}|{value:,})(?!\d)", line):
                continue
            results.append(
                {
                    "endpoint": label,
                    "eligible": value,
                    "file_line": source_line,
                    "cited_ranges": ranges,
                    "covered": any(start <= source_line <= end for start, end in ranges),
                }
            )
    return results


def audit(root):
    # Compare the report with the immutable table of this run, not today's seed.
    room = json.loads((root / "room.json").read_text(encoding="utf-8"))
    turns = json.loads((root / "turns.json").read_text(encoding="utf-8"))
    reports = [p for p in room["posts"] if p["kind"] == "submit_report"]
    if len(reports) != 1:
        raise Problem("本次记录没有唯一的正式报告。")
    uri = (root / "workbench.sqlite3").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        tables = db.execute(
            "SELECT id,sha256,data FROM materials WHERE name=?", ("终点覆盖.csv",)
        ).fetchall()
    if len(tables) != 1:
        raise Problem("本次记录没有唯一的终点覆盖表。")
    key, expected, raw = tables[0]
    if digest(raw) != expected or not any(
        {"id": key, "sha256": expected} in t["scope"]["materials"] for t in turns if t["sent_at"]
    ):
        raise Problem("表格原件和投递回执不一致。")
    report = reports[0]
    counts = cited_counts(report["body"], raw)
    return {
        "turns": len(turns),
        "replies": sum(p["kind"] == "reply_message" for p in room["posts"]),
        "table_sha256": expected,
        "bound_facts": len(report["evidence"]["facts"]),
        "eligible_line_checks": counts,
        "review": [c["endpoint"] for c in counts if not c["covered"]],
        "scope": "仅比对同一行文字中的终点、原表合资格人数和明确标出的文件行范围。未命中或范围覆盖均不表示内容正确。",
    }


def prepare(paths):
    key = welcome.install(
        paths, case=design_case, request_team=True, runtime="codex", mixed=True, python=True
    )["room_id"]
    room = rooms.detail(paths.database, key)
    question = next(q for q in room["questions"] if q["prompt"] == design_case.BRIEF)
    notes = memory.search(
        paths.database,
        memory.Search(room_id=key, question_id=question["id"], view="available"),
    )["items"]
    if room["posts"] or [n["body"] for n in notes] != [design_case.PROJECT_NOTE]:
        raise Problem("需要全新的调研与方案示例，且仅有一条适用的课题记忆。")
    request = Post(
        native_tools=False,
        id=new_id(),
        revision=room["revision"],
        kind="brief",
        body=question["prompt"],
        recipients=[room["lead_id"]],
        goal={"question": question["prompt"]},
        project_question={"id": question["id"], "version": question["version"]},
        memories=[{"id": n["id"], "version": n["version"]} for n in notes],
    )
    return key, request


def exercise(paths, connections):
    key, request = prepare(paths)
    start = time.monotonic()
    traces = []
    rooms.send(paths.database, key, request)
    for stage in ("会商", "答复一次请示"):
        drain(paths, connections, False, start, traces)
        room = rooms.detail(paths.database, key)
        turns = collect(paths.database, traces)
        write(paths.root / "turns.json", turns)
        write(paths.root / "room.json", room)
        posts = room["posts"]
        print(
            stage, len(turns), [p["kind"] for p in posts], round(time.monotonic() - start, 2), flush=True
        )
        deliveries = [t for p in posts for t in p["deliveries"]]
        if not deliveries or any(t["status"] != "done" for t in deliveries):
            raise Problem("有未完成的投递，请核对试验记录。")
        reports = [p for p in posts if p["kind"] == "submit_report"]
        if len(reports) == 1 and reports[0]["sender_id"] == room["lead_id"]:
            return
        requests = [p for p in posts if p["kind"] == "request_decision"]
        if stage != "会商" or len(requests) != 1 or requests[0]["sender_id"] != room["lead_id"]:
            raise Problem("没有正式报告或单一负责人请示。请人工查看记录。")
        rooms.send(
            paths.database,
            key,
            Post(
                id=new_id(),
                revision=room["revision"],
                kind="decision",
                body=ANSWER,
                reply_to=requests[0]["id"],
                recipients=[room["lead_id"]],
            ),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--audit", type=Path, help="对已完成的示例试验只读核对出处，不调用模型")
    args = parser.parse_args()
    if args.audit:
        print(json.dumps(audit(args.audit), ensure_ascii=False, indent=2))
        return
    plan = dict(
        models=DEFAULT_MODELS,
        max_model_turns=rooms.MAX_DELIVERIES,
        brief=design_case.BRIEF,
        selected_note=design_case.PROJECT_NOTE,
        scripted_decision=ANSWER,
        materials=list(design_case.sources()),
    )
    if not args.live:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return
    parent = Path(os.environ["LOCALAPPDATA"]).resolve()
    paths = Paths(directory(parent, "SpurBench", new_id()[:12]), Paths.local().codex)
    print("Meeting", paths.root, flush=True)
    write(paths.root / "plan.json", plan)
    init(paths.database)
    connections = worker.Connections(paths)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(connections.inspect, DEFAULT_MODELS))
    for engine, check in connections.snapshot().items():
        if check.get("error") or DEFAULT_MODELS[engine] not in {m["id"] for m in check["models"]}:
            raise Problem(f"{engine} 未确认预设模型，未发题。")
        if engine == "codex" and not check.get("python"):
            raise Problem("Codex Python 沙箱未就绪，未发题。")
    exercise(paths, connections)
    print(json.dumps(audit(paths.root), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
