"""Two workers per trial, matched research inputs, no retry or private project state."""

import argparse
import json
import os
import random
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from spur import antigravity, codex, jobs, materials, rooms, service, worker
from spur.config import DEFAULT_MODELS, EFFORT, Paths
from spur.db import Problem, init, new_id, now, rows, transaction
from spur.models import Member, Participant, Post, Room
from spur.workspace import directory

from . import direct, probes, revisions
from .cooperation import PROBLEMS, problem
from .forecast import focus
from .observe import ObservedConnection, current, trace_turn
from .run import Trial, settings, write

SOLO = {"solo", "limited"}
SPLIT = {"partition", "readback"}
TEAMS = {"mixed", "same", "challenge", "replicate"} | SPLIT
MODES = sorted(SOLO | TEAMS | {"native", "self"})
CHECK = (
    "请在同一会话重新质疑刚才的结论。尽量从不同角度复算、找反例和遗漏，"
    "只用原授权证据。给出最终版本，仍按原题要求附完整 JSON，正确的部分可以保留。"
)
REVIEW = "请组织不同成员先独立核对影响决定的证据，处理分歧后再汇报。"
SEED = 58403


def commission(paths, case, mode, runtime, *, supervise=False):
    ids = {n: materials.upload(paths.database, n, s.encode())["id"] for n, s in case.files.items()}
    team = mode in TEAMS
    people = []
    peer = "agy" if runtime == "codex" else "codex"
    same = mode in ("same", "replicate")
    roles = [("知远", "科研分析，负责判断研究问题和给出结论", runtime)]
    if team:
        roles.extend(
            [
                ("若衡", "L 档案分析、定量复算与比较设计", runtime if same else peer),
                ("明澈", "R 档案分析、独立核查方法与反例", runtime),
            ]
        )
    for i, (name, role, engine) in enumerate(roles):
        allowed = list(ids)
        if mode in SPLIT or mode == "limited":
            allowed = [
                n for n in ids if not n.startswith(("L_", "R_")) or n.startswith(("X_", "L_", "R_")[i])
            ]
        policy = settings("assign", engine, i)
        if mode == "readback" and i == 0:
            # Only formal handoffs, never another member's inputs or workspace.
            policy["tools"].append("read_artifact")
        person = service.save_member(
            paths.database,
            Member(name=name, role=role, runtime=engine, model=DEFAULT_MODELS[engine], **policy),
        )
        people.append(
            Participant(
                member_id=person["id"],
                revision=1,
                duty=role,
                materials=[ids[n] for n in allowed],
                **policy,
            )
        )
    lead = people[0].member_id
    room = rooms.save(
        paths.database,
        Room(
            title="合成档案复查",
            goal="支持一次研究决定，只用已有的合成材料。",
            kind="project",
            lead_id=lead if team else None,
            members=people,
        ),
    )
    params = {"supervise": True} if supervise and team else {}
    body = (REVIEW if mode in ("challenge", "replicate") else "") + case.question
    form = Post(
        native_tools=False,
        id=new_id(),
        kind="brief" if team else "assign_task",
        revision=1,
        body=body,
        recipients=[lead],
        **params,
    )
    rooms.send(paths.database, room["id"], form)
    return room["id"]


def schedule(names, modes, runtimes, variants, repeats):
    rng = random.Random(SEED)
    order = []
    for index in range(1, repeats + 1):
        for v in variants:
            block = [(n, v, m, rt, index) for n in names for rt in runtimes for m in modes]
            rng.shuffle(block)
            order.extend(block)
    return order


def perform(job, con, native):
    entry = trace_turn(job, False)
    try:
        if not native:
            worker.deliver(job, con)
        else:
            try:
                con.validate(job)
                result = direct.run(job, files=False)
            except Exception as exc:
                result = {"status": "unknown" if job.sent else "blocked", "error": worker.failure(exc)}
            job.finish(**result)
        entry["seconds"] = round(time.monotonic() - entry.pop("started"), 3)
        return entry
    finally:
        current.set(None)


def drain(paths, con, native, start, traces, *, limit=rooms.MAX_DELIVERIES):
    # Like Worker.run, claim again while another member is working. No new
    # turn past the common deadline. Never abandon a request already sent.
    pending = set()
    with ThreadPoolExecutor(2) as pool:
        while True:
            while len(pending) < 2 and len(traces) + len(pending) < min(limit, rooms.MAX_DELIVERIES):
                if time.monotonic() - start >= jobs.TIMEOUT:
                    break
                job = jobs.claim(paths)
                if not job:
                    break
                pending.add(pool.submit(perform, job, con, native))
            if not pending:
                return
            done, pending = wait(pending, timeout=1.0, return_when=FIRST_COMPLETED)
            traces.extend(future.result() for future in done)


def audit(db_path, traces):
    by_id = {r["id"]: r for r in traces}
    with transaction(db_path, write=False) as db:
        turns = rows(
            db,
            """
            SELECT t.id,t.seq,t.status,t.sent_at,t.updated_at,t.error,t.answer,t.session_id,
                a.actual_model,a.effort,a.method,a.runtime_version,a.usage_json,a.scope_json,
                a.role_sha256,a.prompt_sha256,a.claimed_at,a.ended_at
            FROM turns t JOIN context_receipts a ON a.turn_id=t.id ORDER BY t.seq,a.id""",
        )
        for t in turns:
            t["trace"] = by_id.get(t["id"])
            t["usage"] = json.loads(t.pop("usage_json") or "null")
            t["scope"] = json.loads(t.pop("scope_json"))
            t["events"] = rows(
                db,
                "SELECT kind,title,created_at,detail,material_id FROM events WHERE turn_id=? ORDER BY id",
                (t["id"],),
            )
        return turns


def scenario(name, version):
    if name == "focus":
        return focus(version)
    if name == "remap":
        return revisions.remap(version)
    return probes.scenario(name, version) if name in probes.PROBES else problem(name, version)


def reports(db, room_id, record):
    record["posts"] = [
        {k: v for k, v in p.items() if k != "deliveries"} for p in rooms.detail(db, room_id)["posts"]
    ]
    return [
        p
        for p in record["posts"]
        if p["kind"] == "submit_report"
        or (p["kind"] == "submit_result" and p["reply_to"] == p["root_id"])
    ]


def run_one(base, checks, task, supervise):
    name, v, mode, runtime, index = task
    key = f"{name}{v}-{mode}-{runtime}-{index}"
    paths = Paths(base.root / key, base.codex)
    paths.root.mkdir(exist_ok=False)
    paths.prepare()
    init(paths.database)
    case = scenario(name, v)
    record = {"key": key, "task": task, "started": now(), "answer": ""}
    dest = paths.root / "attempt.json"
    write(dest, record)
    con = worker.Connections(paths)
    for engine, check in checks.items():
        con.checks[engine] = check
        con.ready[engine].set()
    native = mode in ("native", "self")
    if native:
        trial = Trial(paths, "native", runtime)
        trial.submit(case.question, case.files)
    elif name in probes.PROBES:
        room_id = probes.arrange(paths, case, name, runtime, supervise)
    else:
        room_id = commission(paths, case, mode, runtime, supervise=supervise)
    traces = []
    start = time.monotonic()
    drain(paths, con, native, start, traces)
    if native:
        first = audit(paths.database, traces)
        if first and first[-1]["status"] == "done":
            if mode == "self" and time.monotonic() - start < jobs.TIMEOUT:
                record["first_answer"] = first[-1]["answer"]
                trial.submit(CHECK, {})
                drain(paths, con, True, start, traces)
                final = audit(paths.database, traces)
                if len(final) == 2 and final[-1]["status"] == "done":
                    record["answer"] = final[-1]["answer"]
            elif mode == "native":
                record["answer"] = first[-1]["answer"]
    else:
        submitted = reports(paths.database, room_id, record)
        if submitted:
            record["answer"] = submitted[-1]["body"]
    if name == "remap":
        record.update(
            first_answer=record["answer"],
            first_seconds=round(time.monotonic() - start, 3),
            first_rounds=len(traces),
            answer="",
        )
        # Only advance after an actual, unambiguous delivery. Each new brief
        # has the same allowance. Never overwrite the first phase with a retry.
        if record["first_answer"] and all(t["status"] == "done" for t in audit(paths.database, traces)):
            if native:
                trial.submit(case.update, case.additions)
            else:
                view = revisions.follow(paths, room_id, submitted[-1]["id"], case, supervise=supervise)
                record["preview_values"] = view["report"].get("values", [])
            second = []
            drain(paths, con, native, time.monotonic(), second)
            traces.extend(second)
            if native:
                final = audit(paths.database, traces)
                if len(final) == 2 and final[-1]["status"] == "done":
                    record["answer"] = final[-1]["answer"]
            else:
                final = reports(paths.database, room_id, record)
                if len(final) == 2:
                    record["answer"] = final[-1]["body"]
    record.update(
        seconds=round(time.monotonic() - start, 3), turns=audit(paths.database, traces), finished=now()
    )
    if (paths.root / "injected.json").exists():
        record["fault"] = json.loads((paths.root / "injected.json").read_text("utf8"))
    write(dest, record)
    print(
        now(),
        key,
        record["seconds"],
        [t["status"] for t in record["turns"]],
        bool(record["answer"]),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cases",
        nargs="+",
        choices=[*PROBLEMS, "focus", "remap", *probes.PROBES],
        default=list(PROBLEMS),
    )
    parser.add_argument(
        "--modes", nargs="+", choices=MODES, default=["native", "solo", "mixed", "partition"]
    )
    parser.add_argument("--runtimes", nargs="+", choices=DEFAULT_MODELS, default=list(DEFAULT_MODELS))
    parser.add_argument("--variants", type=int, nargs="+", choices=(1, 2, 3), default=[1, 2, 3])
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--supervise", action="store_true")
    parser.add_argument(
        "--live", action="store_true", help="sends synthetic questions to real model services"
    )
    args = parser.parse_args()
    if any(len(set(v)) != len(v) for v in (args.cases, args.modes, args.runtimes, args.variants)):
        parser.error("重复的试次条件。")
    if args.supervise and "supervise" not in Post.model_fields:
        parser.error("此版本没有自动跟进。")
    if "remap" in args.cases and (
        args.cases != ["remap"] or set(args.modes) - {"native", "solo", "partition", "mixed"}
    ):
        parser.error("两轮修订题须单独运行，支持 native、solo、partition 和 mixed。")
    if set(args.cases).intersection(probes.PROBES) and (
        args.modes != ["partition"] or set(args.cases).difference(probes.PROBES)
    ):
        parser.error("故障演练须单独使用 --modes partition。")
    order = schedule(args.cases, args.modes, args.runtimes, args.variants, args.repeats)
    source = Path(__file__).resolve().parents[1]
    manifest = {
        "schedule": order,
        "cases": {f"{n}{v}": scenario(n, v).manifest() for n in args.cases for v in args.variants},
        "files": {
            str(f.relative_to(source)): materials.digest(f.read_bytes())
            for module in ("spur", "benchmark")
            for f in sorted((source / module).glob("*"))
            if f.suffix in (".sql", ".py")
        },
        "python": sys.version,
        "max_deliveries": rooms.MAX_DELIVERIES,
        "deadline_s": jobs.TIMEOUT,
        "supervise": args.supervise,
        "models": DEFAULT_MODELS,
        "effort": EFFORT,
        "parallel": args.parallel,
        "workers_per_trial": 2,
        "seed": SEED,
        "challenge_prefix": REVIEW,
        "self_check": CHECK,
    }
    if not args.live:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return
    root = Path(os.environ["LOCALAPPDATA"]).resolve()
    base = Paths(directory(root, "SpurBench", new_id()[:12]), Paths.local().codex)
    print("Study", base.root, "trials", len(order), flush=True)
    write(base.root / "plan.json", manifest)
    con = worker.Connections(base)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(con.inspect, DEFAULT_MODELS))
    checks = con.snapshot()
    write(base.root / "checks.json", checks)
    if any(x.get("error") for x in checks.values()) or not checks["codex"].get("python"):
        raise Problem("连接或隔离计算未通过检查，未发题。")
    original = (codex.Connection, antigravity.Connection, direct.Connection)
    original_mcp = codex.mcp, antigravity.mcp
    if "transcription" in args.cases:
        codex.mcp = antigravity.mcp = probes.test_mcp
    codex.Connection = antigravity.Connection = direct.Connection = ObservedConnection
    try:
        with ThreadPoolExecutor(args.parallel) as pool:
            pending = [pool.submit(run_one, base, checks, task, args.supervise) for task in order]
            for future in pending:
                future.result()
    finally:
        codex.Connection, antigravity.Connection, direct.Connection = original
        codex.mcp, antigravity.mcp = original_mcp


if __name__ == "__main__":
    main()
