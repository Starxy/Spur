"""Real-runtime smoke test for a research conversation, with a dry plan by default."""

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from spur import materials, research_case, resources, service, worker
from spur.config import DEFAULT_MODELS, Paths
from spur.db import Problem, init, new_id, rows, transaction
from spur.models import Access, Chat, Member, Message, Skill
from spur.workspace import directory

from .run import write
from .study import audit, drain

MODES = ("read", "methods")


def setup(db, runtime, mode):
    skills, tools = [], []
    if mode == "methods":
        tools = ["search_literature", "inspect_tables", "record_finding"]
        for example in resources.methods():
            if example["key"] in ("synthesis", "analysis"):
                skill = Skill(**{k: example[k] for k in ("name", "description", "body")})
                skills.append(resources.create_skill(db, skill)["id"])
    member = service.save_member(
        db,
        Member(
            name="知远",
            role="核查先例和观测条件，向组会说明建议及限制",
            runtime=runtime,
            model=DEFAULT_MODELS[runtime],
            tools=tools,
            skills=skills,
        ),
    )
    return service.create_chat(db, Chat(member_id=member["id"]))


def ask(db, chat_id, question, sources):
    chat = service.conversation(db, chat_id)
    additions = [materials.upload(db, name, content.encode())["id"] for name, content in sources.items()]
    updated = service.set_access(
        db,
        chat_id,
        Access(revision=chat["revision"], materials=chat["materials"] + additions),
    )
    service.send(
        db,
        chat_id,
        Message(native_tools=False, id=new_id(), body=question, revision=updated["revision"]),
    )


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


def run(base, checks, runtime, mode):
    key = mode + "-" + runtime
    paths = Paths(directory(base.root, key), base.codex)
    init(paths.database)
    connection = worker.Connections(paths)
    connection.checks.update(checks)
    connection.ready[runtime].set()
    chat = setup(paths.database, runtime, mode)
    traces = []
    questions = (
        (research_case.QUESTION, research_case.sources()),
        (research_case.FOLLOW_UP, {"人工复核.csv": research_case.PATCH}),
    )
    for stage, (question, files) in enumerate(questions, 1):
        ask(paths.database, chat["id"], question, files)
        start = time.monotonic()
        drain(paths, connection, False, start, traces)
        turns = collect(paths.database, traces)
        write(paths.root / "turns.json", turns)
        if len(turns) != stage:
            raise Problem(f"{key} 投递数与本次请求不符，请核查试验库。")
        last = turns[-1]
        print(key, stage, last["status"], len(last["runs"]), len(last["notes"]), flush=True)
        if last["status"] != "done" or not last["answer"]:
            return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--modes", choices=MODES, default=list(MODES), nargs="+")
    parser.add_argument("--runtimes", choices=DEFAULT_MODELS, default=list(DEFAULT_MODELS), nargs="+")
    args = parser.parse_args()
    modes = list(dict.fromkeys(args.modes))
    engines = list(dict.fromkeys(args.runtimes))
    plan = {
        "runs": [(engine, mode) for mode in modes for engine in engines],
        "max_model_turns": 2 * len(modes) * len(engines),
        "questions": [research_case.QUESTION, research_case.FOLLOW_UP],
    }
    if not args.live:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return
    parent = Path(os.environ["LOCALAPPDATA"]).resolve()
    base = Paths(directory(parent, "SpurBench", new_id()[:12]), Paths.local().codex)
    print("Research", base.root, flush=True)
    write(base.root / "plan.json", plan)
    connections = worker.Connections(base)
    with ThreadPoolExecutor(len(engines)) as pool:
        list(pool.map(connections.inspect, engines))
        checks = connections.snapshot()
        write(base.root / "checks.json", checks)
        for name in engines:
            check = checks[name]
            if check.get("error") or DEFAULT_MODELS[name] not in {m["id"] for m in check["models"]}:
                raise Problem(f"{name} 未确认预设模型，未发题。")
        for mode in modes:
            trials = [pool.submit(run, base, checks, engine, mode) for engine in engines]
            success = [trial.result() for trial in trials]
            if not all(success):
                raise Problem(f"{mode} 存在未完成的轮次，未自动重试。")


if __name__ == "__main__":
    main()
