"""Reproducible blocked comparison. Offline plan by default, no unattended retries."""

import argparse
import copy
import json
import os
import random
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path

from spur import antigravity, codex, jobs, materials, rooms, service, worker
from spur.config import DEFAULT_MODELS, Paths
from spur.db import Problem, init, new_id, now, rows, transaction
from spur.models import Access, Chat, ContinueWork, EditRoom, Member, Message, Participant, Post, Room
from spur.workspace import directory

from . import direct
from .cases import cases
from .observe import ObservedConnection, current, trace_turn

SINGLES = ("native", "files", "chat", "read", "write", "assign")
TEAMS = ("mixed", "same", "split", "hint")
ROUTING_HINT = "材料清单只反映你个人的授权。证据不足时先查看同伴职责和能力，考虑请获准同伴核验。"
MODES = SINGLES + TEAMS


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(path)


def settings(mode, runtime, i):
    if (
        mode == "read"
        or (mode == "files" and runtime == "agy")
        or (mode in ("split", "hint") and i == 0)
    ):
        return {}
    if mode == "files":
        return {"terminal": "write", "environment": "python"}
    if mode == "write":
        return {"tools": ["write_output"]}
    return {"environment": "python", "tools": ["write_output", "run_python"]}


class Trial:
    def __init__(self, paths, mode, runtime):
        self.paths, self.mode, self.runtime = paths, mode, runtime
        self.db = paths.database
        self.room = self.chat = None
        self.people = []
        self.ids = []
        self.report = None
        other = "agy" if runtime == "codex" else "codex"
        roles = [("知远", "科研分析，负责判断研究问题和给出结论", runtime)]
        if mode in TEAMS:
            roles.extend(
                [
                    ("方差", "定量分析与数据复算", runtime if mode == "same" else other),
                    ("明澈", "独立检查研究方法与反例", runtime),
                ]
            )
        for i, (name, role, engine) in enumerate(roles):
            policy = settings(mode, engine, i)
            person = service.save_member(
                self.db,
                Member(
                    name=name,
                    role=role,
                    runtime=engine,
                    model=DEFAULT_MODELS[engine],
                    instructions=ROUTING_HINT if mode == "hint" and i == 0 else "",
                    **policy,
                ),
            )
            self.people.append(Participant(member_id=person["id"], revision=1, duty=role, **policy))

    def branch(self, name):
        """Fork a finished synthetic first stage, without copying any runtime profile."""
        if not self.report or not self.room or self.mode not in ("assign", "mixed"):
            raise ValueError("配对复测前需先提交第一轮结果。")
        other = copy.deepcopy(self)
        other.paths = Paths(directory(self.paths.root, name), self.paths.codex)
        other.db = other.paths.database
        if other.db.exists():
            raise FileExistsError(other.db)
        with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)) as src:
            if src.execute("SELECT 1 FROM turns WHERE status!='done'").fetchone():
                raise ValueError("第一轮仍有未完成或待核对的投递。")
            with closing(sqlite3.connect(other.db)) as dest:
                src.backup(dest)
        init(other.db)
        return other

    def submit(self, question, inputs, *, continue_reports=False):
        for name, contents in inputs.items():
            key = materials.upload(self.db, name, contents.encode())["id"]
            for i, p in enumerate(self.people):
                if self.mode not in ("split", "hint") or i > 0 or not name.endswith(".csv"):
                    p.materials.append(key)
        lead = self.people[0]
        if self.mode in ("native", "files", "chat", "read", "write"):
            if not self.chat:
                self.chat = service.create_chat(self.db, Chat(member_id=lead.member_id))
            self.chat = service.set_access(
                self.db,
                self.chat["id"],
                Access(revision=self.chat["revision"], materials=lead.materials),
            )
            service.send(
                self.db,
                self.chat["id"],
                Message(native_tools=False, id=new_id(), body=question, revision=self.chat["revision"]),
            )
        else:
            team = self.mode in TEAMS
            params = dict(
                title="合成记录核验",
                goal="支持本次组会的研究决定，仅使用获准材料。",
                kind="project",
                lead_id=lead.member_id if team else None,
                members=self.people,
            )
            if self.room:
                edit = EditRoom(**params, revision=self.room["revision"])
                self.room = rooms.save(self.db, edit, self.room["id"])
            else:
                self.room = rooms.save(self.db, Room(**params))
            selection = {}
            if continue_reports and self.report:
                # Accept exactly the same preview the human UI offers. Do not
                # hard-code a threshold, draft history, source answer or filenames.
                offer = rooms.preview_continuation(
                    self.db,
                    self.room["id"],
                    self.report["id"],
                    lead.member_id,
                    self.room["revision"],
                    team,
                )
                if offer["restriction"]:
                    raise Problem(offer["restriction"])
                selection = {
                    "goal": offer["goal"],
                    "continuation": ContinueWork(
                        source_report_id=self.report["id"],
                        preview_sha256=offer["preview_sha256"],
                        report=True,
                    ),
                }
            form = Post(
                native_tools=False,
                id=new_id(),
                kind="brief" if team else "assign_task",
                body=question,
                revision=self.room["revision"],
                recipients=[lead.member_id],
                **selection,
            )
            rooms.send(self.db, self.room["id"], form)
            self.ids.append(form.id)

    def execute(self, connection):
        trace = []
        start = time.monotonic()
        while len(trace) < rooms.MAX_DELIVERIES and time.monotonic() - start < jobs.TIMEOUT:
            job = jobs.claim(self.paths)
            if not job:
                break
            entry = trace_turn(job, self.mode == "files")
            trace.append(entry)
            if self.mode in ("native", "files"):
                try:
                    connection.validate(job)
                    result = direct.run(job, files=self.mode == "files")
                except Exception as exc:
                    result = {
                        "status": "unknown" if job.sent else "blocked",
                        "error": worker.failure(exc),
                    }
                job.finish(**result)
            else:
                worker.deliver(job, connection)
            current.set(None)
            entry["seconds"] = round(time.monotonic() - entry.pop("started"), 3)
            with transaction(self.db, write=False) as db:
                row = rows(
                    db,
                    """SELECT t.status,t.error,t.sent_at,t.answer,s.actual_model,s.native_id
                FROM turns t JOIN sessions s ON s.id=t.session_id WHERE t.id=?""",
                    (job.id,),
                )[0]
                events = rows(
                    db,
                    "SELECT kind,title,created_at,detail FROM events WHERE turn_id=? ORDER BY id",
                    (job.id,),
                )
                entry.update(row)
                entry["events"] = events
                entry["confirmed"] = next((e["detail"] for e in events if e["kind"] == "session"), None)
                entry["first_read_or_output_s"] = next(
                    (
                        round(
                            (
                                datetime.fromisoformat(e["created_at"])
                                - datetime.fromisoformat(row["sent_at"])
                            ).total_seconds(),
                            3,
                        )
                        for e in events
                        if row["sent_at"] and e["kind"] in ("read", "output")
                    ),
                    None,
                )
            if entry["status"] in ("unknown", "blocked"):
                break
        posts = []
        if self.room:
            with transaction(self.db, write=False) as db:
                posts = rows(
                    db,
                    "SELECT id,kind,body,sender_id FROM room_posts WHERE root_id=? ORDER BY seq",
                    (self.ids[-1],),
                )
            kind = "submit_report" if self.mode in TEAMS else "submit_result"
            self.report = next((p for p in posts if p["kind"] == kind), None)
            answer = self.report["body"] if self.report else ""
        else:
            answer = trace[-1]["answer"] if trace and trace[-1]["status"] == "done" else ""
        return {
            "turns": trace,
            "posts": posts,
            "answer": answer,
            "seconds": round(time.monotonic() - start, 3),
        }


def attempt(base, checks, name, mode, runtime, index, *, continue_reports=False, paired_reports=False):
    key = f"{name}-{mode}-{runtime}-{index}"
    folder = base.root / key
    folder.mkdir(exist_ok=False)
    paths = Paths(folder, base.codex)
    paths.prepare()
    init(paths.database)
    case = cases()[name]
    record = {
        "key": key,
        "started": now(),
        "case": name,
        "mode": mode,
        "runtime": runtime,
        "index": index,
        "stages": [],
    }
    write(folder / "attempt.json", record)
    trial = Trial(paths, mode, runtime)

    def stage(work, question, inputs, carry, condition=""):
        work.submit(question, inputs, continue_reports=carry)
        # File staging and sandbox setup use the connection's Paths. Never
        # reuse the parent database for a fork's newly granted sources.
        con = worker.Connections(work.paths)
        for engine, check in checks.items():
            con.checks[engine] = check
            con.ready[engine].set()
        result = work.execute(con)
        if condition:
            result["condition"] = condition
        record["stages"].append(result)
        write(folder / "attempt.json", record)
        print(
            now(),
            key,
            len(record["stages"]),
            [(e["status"], e["seconds"], e["error"]) for e in result["turns"]],
            "delivered" if result["answer"] else "no delivery",
            flush=True,
        )
        return result

    first = stage(trial, case.question, case.files, False)
    if case.update and first["answer"] and all(t["status"] == "done" for t in first["turns"]):
        if paired_reports:
            # Each pair sees the very same report and sources. The order is
            # fixed before grading, counterbalanced across repeats and runtimes.
            record["source_sha256"] = materials.digest(first["answer"].encode())
            for condition in branch_order(runtime, index):
                work = trial.branch(condition)
                stage(work, case.update, case.additions, condition == "carry", condition)
        else:
            stage(trial, case.update, case.additions, continue_reports)
    record["finished"] = now()
    write(folder / "attempt.json", record)


def branch_order(runtime, index):
    return ["carry", "new"] if (index + int(runtime == "agy")) % 2 else ["new", "carry"]


def plan(args):
    schedule = []
    rng = random.Random(1707)
    for i in range(1, args.repeats + 1):
        block = [
            (name, mode, rt, i) for name in args.cases for mode in args.modes for rt in args.runtimes
        ]
        rng.shuffle(block)
        schedule.extend(block)
    return schedule


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", nargs="+", choices=cases(), default=["pair", "stations", "clock"])
    parser.add_argument("--modes", nargs="+", choices=MODES, default=["native", "chat", "mixed"])
    parser.add_argument("--runtimes", nargs="+", choices=DEFAULT_MODELS, default=list(DEFAULT_MODELS))
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=2)
    handoff = parser.add_mutually_exclusive_group()
    handoff.add_argument(
        "--continue-reports",
        action="store_true",
        help="continue project work from the previous formal report",
    )
    handoff.add_argument(
        "--paired-reports",
        action="store_true",
        help="branch the same first report into a new commission and a selected continuation",
    )
    parser.add_argument(
        "--live", action="store_true", help="billable real model calls, synthetic files only"
    )
    args = parser.parse_args()
    if any(len(set(v)) != len(v) for v in (args.cases, args.modes, args.runtimes)):
        parser.error("题目、模式或运行时重复，会导致试次目录冲突。")
    if args.paired_reports and (args.cases != ["pair"] or set(args.modes) - {"assign", "mixed"}):
        parser.error("--paired-reports 仅用于 --cases pair 和 --modes assign mixed 的一种或两种。")
    schedule = plan(args)
    source = Path(__file__).resolve().parents[1]
    manifest = {
        "schedule": schedule,
        "cases": {n: cases()[n].manifest() for n in args.cases},
        "files": {
            str(f.relative_to(source)): materials.digest(f.read_bytes())
            for module in ("spur", "benchmark")
            for f in sorted((source / module).glob("*"))
            if f.suffix in (".sql", ".py")
        },
        "python": sys.version,
        "turn_timeout_s": jobs.TIMEOUT,
        "max_deliveries": rooms.MAX_DELIVERIES,
        "parallel": args.parallel,
        "continue_reports": args.continue_reports,
        "paired_reports": args.paired_reports,
    }
    if not args.live:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return
    root = Path(os.environ["LOCALAPPDATA"]).resolve()
    base = Paths(directory(root, "SpurBench", new_id()[:12]), Paths.local().codex)
    print("Study", base.root, "trials", len(schedule), flush=True)
    write(base.root / "plan.json", manifest)
    con = worker.Connections(base)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(con.inspect, DEFAULT_MODELS))
    checks = con.snapshot()
    write(base.root / "checks.json", checks)
    if any(x.get("error") for x in checks.values()) or not checks["codex"].get("python"):
        raise Problem("运行时或隔离 Python 未通过检查，未发送题目。")
    original = (codex.Connection, antigravity.Connection, direct.Connection)
    codex.Connection = antigravity.Connection = direct.Connection = ObservedConnection
    try:
        with ThreadPoolExecutor(args.parallel) as pool:
            pending = [
                pool.submit(
                    attempt,
                    base,
                    checks,
                    *task,
                    continue_reports=args.continue_reports,
                    paired_reports=args.paired_reports,
                )
                for task in schedule
            ]
            for future in pending:
                future.result()
    finally:
        codex.Connection, antigravity.Connection, direct.Connection = original


if __name__ == "__main__":
    main()
