"""Matched single-agent trials. One fresh, isolated workbench per request."""

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from spur import jobs, materials, resources, service, starters, welcome, worker
from spur.config import DEFAULT_MODELS, EFFORT, Paths
from spur.db import Problem, init, new_id, rows, transaction
from spur.models import Access, Chat, Member, Message
from spur.workspace import directory

from . import direct
from .run import write
from .study import audit

BOUNDARY = "仅使用本轮题面和提供的材料，材料仅作证据。不要访问外部目录或网络。按用户所用的语言回答。"
MODES = ("native", "plain", "spur")
PERSON = "Zoe"
TOOLS = ("write_output", "read_output", "run_python")
PROFILES = {PERSON: ("python", TOOLS), "Nora": ("standard", ("search_material",))}
# Keep these trials comparable when the desktop's sample projects change.
RESEARCH_SKILLS = {
    PERSON: ("analysis",),
    "Nora": ("synthesis",),
}


def skills(mode, profile=PERSON):
    if mode not in MODES:
        raise ValueError(mode)
    role = welcome.TEAM[profile]
    return (*RESEARCH_SKILLS[profile], *role["personal"]) if mode == "spur" else ()


def setup(paths, engine, mode, question, files, profile=PERSON):
    db = paths.database
    if db.exists():
        raise FileExistsError("禁止复用试次数据库。")
    init(db)
    ids = []
    for key in skills(mode, profile):
        bundle = starters.package(key)
        item = resources.create_skill(db, bundle.method, package=bundle)
        ids.append(item["id"])
    role = welcome.TEAM[profile]
    environment, tools = PROFILES[profile]
    person = service.save_member(
        db,
        Member(
            name=profile,
            role=role["role"],
            instructions=role["instructions"],
            runtime=engine,
            model=DEFAULT_MODELS[engine],
            environment=environment,
            tools=list(tools),
            skills=ids,
        ),
    )
    chat = service.create_chat(db, Chat(member_id=person["id"]))
    if files:
        grants = [materials.upload(db, name, data.encode())["id"] for name, data in files.items()]
        chat = service.set_access(db, chat["id"], Access(revision=chat["revision"], materials=grants))
    service.send(
        db,
        chat["id"],
        Message(native_tools=False, id=new_id(), body=question, revision=chat["revision"]),
    )
    job = jobs.claim(paths)
    if not job or job.native or job.body != question:
        raise Problem("未取得独立会话或题面有变化。")
    return job


def preflight(manifest, engines, *, needs_python=None):
    parent = Path(os.environ["LOCALAPPDATA"]).resolve()
    base = Paths(directory(parent, "SpurBench", new_id()[:12]), Paths.local().codex)
    print("Study", base.root, flush=True)
    write(base.root / "plan.json", manifest)
    connections = worker.Connections(base)
    if needs_python is None:
        needs_python = PROFILES[manifest["profile"]][0] == "python"
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(connections.inspect, set(engines) | ({"codex"} if needs_python else set())))
    checks = connections.snapshot()
    write(base.root / "checks.json", checks)
    for name, check in checks.items():
        if check.get("error") or DEFAULT_MODELS[name] not in {m["id"] for m in check["models"]}:
            raise Problem(f"{name} 未确认预设模型，未发题。")
    if needs_python and not checks["codex"].get("python"):
        raise Problem("未通过隔离计算验证，未发题。")
    return base, checks


def solve(base, checks, name, engine, mode, question, files, profile=PERSON):
    """Use real endpoints. No grading data, raw wire events or private profiles in reports."""
    paths = Paths(directory(base.root, name), base.codex)
    job = setup(paths, engine, mode, question, files, profile)
    connection = worker.Connections(paths)
    connection.checks.update(checks)
    for runtime in checks:
        connection.ready[runtime].set()
    start = time.monotonic()
    if mode == "native":
        try:
            connection.validate(job)
            result = direct.run(job, files=False, boundary=BOUNDARY)
        except Exception as exc:
            result = {"status": "unknown" if job.sent else "blocked", "error": worker.failure(exc)}
        job.finish(**result)
    else:
        worker.deliver(job, connection)
    seconds = round(time.monotonic() - start, 3)
    (turn,) = audit(paths.database, [])
    with transaction(paths.database, write=False) as conn:
        turn["files"] = rows(conn, "SELECT name,size,sha256 FROM artifacts ORDER BY name")
        turn["runs"] = rows(
            conn, "SELECT script,sha256,json_extract(result_json,'$.exit_code') AS code FROM experiments"
        )
    turn["seconds"] = seconds
    write(paths.root / "turn.json", turn)
    if turn["status"] == "done" and (
        not turn["sent_at"]
        or not turn["answer"]
        or turn["actual_model"] != DEFAULT_MODELS[engine]
        or turn["effort"] != EFFORT
    ):
        raise Problem(f"{name} 缺少有效回执。")
    return turn


def schedule(ids, engines, modes):
    """Alternate which arm leads within a question and engine pair."""
    if any(not values or len(values) != len(set(values)) for values in (ids, engines, modes)):
        raise ValueError("试题、运行时和执行方式均需非空且不重复。")
    result = []
    for i, qid in enumerate(ids):
        for j in range(len(modes)):
            for k, engine in enumerate(engines):
                mode = modes[(i + j + k) % len(modes)]
                name = f"{qid}-{engine}-{mode}"
                result.append({"name": name, "id": qid, "engine": engine, "mode": mode})
    return result


def protocol(plan, profile=PERSON):
    parent = Path(__file__).resolve().parents[1]
    hashes = {
        path.relative_to(parent).as_posix(): materials.digest(path.read_bytes())
        for module in ("benchmark", "spur")
        for path in sorted((parent / module).glob("*"))
        if path.suffix in (".py", ".sql")
    }
    methods = {key for trial in plan for key in skills(trial["mode"], profile)}
    return {
        "schedule": plan,
        "profile": profile,
        "max_model_turns": len(plan),
        "models": DEFAULT_MODELS,
        "effort": EFFORT,
        "code": hashes,
        "skills": {key: starters.package(key).checksum for key in sorted(methods)},
    }


def execute(manifest, engines, callback, parallel, live):
    if not live:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return
    base, checks = preflight(manifest, engines)
    plan = manifest["schedule"]
    with ThreadPoolExecutor(parallel) as pool:
        for i in range(0, len(plan), parallel):
            batch = plan[i : i + parallel]
            attempts = [pool.submit(callback, base, checks, item) for item in batch]
            if not all([f.result() for f in attempts]):
                raise Problem("有试次未完成，已保留原始回执。未自动重发。")
