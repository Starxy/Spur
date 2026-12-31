"""Paired QASPER paper reading with a real Spur project. Grade only the lead's formal report."""

import argparse
import json
import math
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from spur import materials, resources, rooms, service, starters, welcome, worker
from spur.config import DEFAULT_MODELS, Paths
from spur.db import Problem, init, new_id, rows
from spur.models import Member, Participant, Post, Room
from spur.workspace import directory

from . import qasper, single
from .public_sources import CACHE
from .regrade import read, require
from .run import write
from .study import drain

LIMIT = 5
ENGINES = {"Miles": "codex", "Nora": "agy", "Zoe": "codex"}
COMMON_TOOLS = {
    "read_material",
    "search_material",
    "read_skill",
    "list_tasks",
    "request_decision",
    "list_members",
    "reply_message",
}
LEAD_TOOLS = {"send_message", "assign_task", "close_task", "submit_report", "convene"}
DUTIES = {
    "Miles": "先发起一次同题会商，收到两人意见后检查有分歧的原句，提交正式答案。",
    "Nora": "独立查最直接的论文依据，注意作者归属、范围和否定。",
    "Zoe": "独立找反例与替代解释，核实段落编号和每段是否必需。",
}
BRIEF = (
    "本次评测要求一次同题会商。Miles 请在第一轮用 convene 一次询问 Nora 和 Zoe，"
    "把下面的英文问题原样交给两人，各自独立查 paper.md，给出判断、最小充分段号和简短依据。"
    "三人都有相同原件。不另派工或追问，收到两人答复后按需核对原文。"
    "最后只在 submit_report 的 body 提交题目指定的 JSON，不加围栏或解释。\n\n"
)


def plan(meta, ids, split):
    require(ids and len(ids) == len(set(ids)) and set(ids) <= meta.keys(), "请核对题号与题组。")
    return {
        **single.protocol([], "paper_team"),
        "split": split,
        "schedule": list(ids),
        "questions": {i: meta[i] for i in ids},
        "sources": {"qasper": {"url": qasper.URL, "sha256": qasper.DATA}},
        "skills": {"synthesis": starters.package("synthesis").checksum},
        "brief": BRIEF,
        "engines": ENGINES,
        "duties": DUTIES,
        "max_model_turns": len(ids) * LIMIT,
    }


def prepare(paths, prompt, files):
    path = paths.database
    if path.exists():
        raise FileExistsError("禁止复用会话。")
    init(path)
    paper = materials.upload(path, "paper.md", files["paper.md"].encode())["id"]
    skill = starters.package("synthesis")
    ref = resources.create_skill(path, skill.method, package=skill)["id"]
    people = []
    for name, engine in ENGINES.items():
        lead = name == "Miles"
        profile = welcome.TEAM[name]
        person = service.save_member(
            path,
            Member(
                name=name,
                role=profile["role"],
                instructions=profile["instructions"],
                model=DEFAULT_MODELS[engine],
                runtime=engine,
                skills=[ref],
                tools=["search_material", *(["convene"] if lead else [])],
            ),
        )
        people.append(
            Participant(
                member_id=person["id"],
                revision=1,
                duty=DUTIES[name],
                materials=[paper],
                can_ask=lead,
                **resources.policy(person),
            )
        )
    owner = people[0].member_id
    project = rooms.save(
        path,
        Room(
            kind="project",
            title="论文问答",
            goal="只用论文正文判断问题和最小充分证据。",
            members=people,
            lead_id=owner,
        ),
    )
    rooms.send(
        path,
        project["id"],
        Post(
            native_tools=False,
            id=new_id(),
            revision=1,
            kind="brief",
            recipients=[owner],
            body=BRIEF + prompt,
        ),
    )
    return project["id"]


def review(db, protocol, qid, prompt, key):
    """Accept neither a transcript summary nor unreceived messages as the team result."""
    question = protocol["questions"][qid]
    require(materials.digest(prompt.encode()) == question["sha256"], "题面有变化。")
    (source,) = rows(db, "SELECT id,name,sha256,data FROM materials")
    checksum = question["files"]["paper.md"]
    require(
        source["name"] == "paper.md"
        and source["sha256"] == materials.digest(source["data"]) == checksum,
        "原件有变化。",
    )
    (project,) = rows(db, "SELECT id,lead_id FROM rooms")
    posts = rows(db, "SELECT * FROM room_posts ORDER BY seq")
    require(
        posts[0]["body"] == protocol["brief"] + prompt and posts[0]["kind"] == "brief", "委托有变化。"
    )
    lead = project["lead_id"]
    roster = dict(db.execute("SELECT id,name FROM members"))
    require(
        len(roster) == 3 and set(roster.values()) == set(ENGINES) and roster.get(lead) == "Miles",
        "成员或负责人不符。",
    )
    peers = roster.keys() - {lead}
    reports = [p for p in posts if p["kind"] == "submit_report" and p["sender_id"] == lead]
    responses = rows(
        db,
        """
        SELECT a.sender_id, a.source_turn, q.discussion_id, t.seq, t.sent_at, d.member_id, p.body
        FROM discussion_questions q JOIN room_posts p ON p.id=q.question_id
        JOIN room_posts a ON a.reply_to=p.id AND a.kind='reply_message'
        LEFT JOIN discussion_batches b ON b.reply_id=a.id
        LEFT JOIN room_deliveries d ON d.post_id=coalesce(b.first_reply_id,a.id)
        LEFT JOIN turns t ON t.id=d.turn_id WHERE p.sender_id=?
        """,
        (lead,),
    )
    turns = rows(
        db,
        """
        SELECT t.seq,t.id,t.status,t.sent_at,t.session_id,m.name,m.id AS member_id,
               c.sent_at AS received_at,c.scope_json,c.actual_model,
               c.effort,c.outcome,c.usage_json,c.ended_at
        FROM turns t JOIN room_deliveries d ON d.turn_id=t.id JOIN members m ON m.id=d.member_id
        LEFT JOIN context_receipts c ON c.turn_id=t.id ORDER BY t.seq""",
    )
    require(
        0 < len(turns) <= LIMIT
        and all(
            t["status"] == t["outcome"] == "done" and t["sent_at"] and t["sent_at"] == t["received_at"]
            for t in turns
        ),
        "有未完成投递，未自动补发。",
    )
    token_totals = {}
    for t in turns:
        engine = protocol["engines"][t["name"]]
        scope = json.loads(t["scope_json"])
        allowed = COMMON_TOOLS | (LEAD_TOOLS if t["member_id"] == lead else {"submit_result"})
        require(
            t["actual_model"] == protocol["models"][engine]
            and t["effort"] == protocol["effort"]
            and scope["runtime"] == engine
            and scope["terminal"] == "off"
            and scope["environment"] == "standard"
            and [i["sha256"] for i in scope["materials"]] == [checksum]
            and [i["sha256"] for i in scope["skills"]] == [protocol["skills"]["synthesis"]]
            and set(scope["tools"]) == allowed,
            "模型、原件或授权回执不符。",
        )
        # Codex reports cumulative thread totals. Each Antigravity reader has one delivery.
        token_totals[t["session_id"]] = json.loads(t["usage_json"] or "{}").get("totalTokens")
    read_turns = {
        r[0]
        for r in db.execute(
            "SELECT DISTINCT turn_id FROM events WHERE kind='read' AND material_id=?", (source["id"],)
        )
    }
    authors = {t["id"]: t["member_id"] for t in turns}
    delivered = bool(
        len(reports) == 1
        and authors.get(reports[0]["source_turn"]) == lead
        and len(responses) == 2
        and {r["sender_id"] for r in responses} == peers
        and len({r["discussion_id"] for r in responses}) == 1
        and all(
            r["member_id"] == lead
            and r["sent_at"]
            and prompt in r["body"]
            and authors.get(r["source_turn"]) == r["sender_id"]
            and r["source_turn"] in read_turns
            and any(t["id"] == reports[0]["source_turn"] and t["seq"] >= r["seq"] for t in turns)
            for r in responses
        )
    )
    result = qasper.grade(key, reports[0]["body"] if delivered else "")
    return {
        "id": qid,
        "turns": len(turns),
        "readers": len({t["name"] for t in turns if t["id"] in read_turns}),
        "reported": len(reports) == 1,
        "consulted": delivered,
        "tokens": sum(token_totals.values()) if None not in token_totals.values() else None,
        **result,
    }


def check(folder, protocol, qid, prompt, key):
    with closing(
        sqlite3.connect((folder / "workbench.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        db.row_factory = sqlite3.Row
        return review(db, protocol, qid, prompt, key)


def verify(directory, cache=CACHE):
    """Recheck every scheduled paper before returning any rows. Do not contact a model."""
    prior = read(directory / "plan.json")
    split = prior["split"]
    questions, keys, meta = qasper.tasks(cache, split)
    protocol = plan(meta, prior["schedule"], split)
    require(all(v == prior[k] for k, v in protocol.items() if k != "code"), "原计划或输入有变。")
    results = []
    for qid in prior["schedule"]:
        folder = directory / qid
        value = check(folder, prior, qid, questions[qid][0], keys[qid])
        score = read(folder / "score.json")
        require(value == score["grade"], f"{qid} 重判不符。")
        duration = score["seconds"]
        require(math.isfinite(duration) and duration > 0, f"{qid} 耗时无效。")
        results.append({**value, "seconds": duration, "question_sha256": meta[qid]["sha256"]})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--split", choices=qasper.SPLITS, default="reserve")
    parser.add_argument("--ids", nargs="+")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--live", action="store_true")
    action.add_argument("--verify", type=Path, help="只读复核整个批次，不调用模型")
    args = parser.parse_args()
    if args.verify:
        for value in verify(args.verify, args.cache):
            print(json.dumps(value))
        return
    questions, keys, meta = qasper.tasks(args.cache, args.split)
    ids = args.ids or list(questions)
    protocol = plan(meta, ids, args.split)
    if not args.live:
        print(json.dumps(protocol, ensure_ascii=False, indent=2))
        return
    base, checks = single.preflight(protocol, DEFAULT_MODELS, needs_python=False)
    for qid in ids:
        paths = Paths(directory(base.root, qid), base.codex)
        prompt, files = questions[qid]
        prepare(paths, prompt, files)
        con = worker.Connections(paths)
        con.checks.update(checks)
        for engine in checks:
            con.ready[engine].set()
        start = time.monotonic()
        traces = []
        drain(paths, con, False, start, traces, limit=LIMIT)
        seconds = round(time.monotonic() - start, 3)
        if not traces:
            raise Problem("没有完成的投递。")
        grade = check(paths.root, protocol, qid, prompt, keys[qid])
        write(paths.root / "score.json", {"grade": grade, "seconds": seconds})
        print(qid, grade, seconds, flush=True)


if __name__ == "__main__":
    main()
