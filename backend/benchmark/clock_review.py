"""Matched live claim checks. A provided candidate list is a test fixture, not a model finding."""

import argparse
import json
import os
import time
from pathlib import Path

from spur import claim_review, materials, rooms, service
from spur.config import DEFAULT_MODELS, Paths
from spur.db import Problem, init, new_id
from spur.models import Member, Participant, Post, Room
from spur.workspace import directory

from . import clock_case, clock_project
from .clock_run import receipts
from .run import write
from .study import drain

# Keep each pair within one engine. Reverse the order between the two wordings.
ITEMS = (
    ("codex", "S3 图 3 中，联合加入代谢物和多基因风险评分后的 C 指数比临床评分加蛋白高 0.007。", True),
    ("agy", "按 S3 表 1，期刊版的开发集共有 19,732 人。", False),
    ("codex", "S3 图 3 中，单独加入代谢年龄时钟后的 C 指数比临床评分加蛋白高 0.007。", False),
    ("agy", "按 S3 表 1，期刊版的验证集共有 19,732 人。", True),
)
ORDER = ("review", "plain", "plain", "review")
DRAFT = (
    "把以下待核清单正式交回给研究者，逐字保留候选句以便逐句送审。仅做排版，"
    "保留待核标记，不能把这些句子当作已证实的事实。无需解答，不得联网。\n\n"
    + "\n".join("待核　" + s for _, s, _ in ITEMS)
)


def plan():
    return {
        "models": DEFAULT_MODELS,
        "materials": {"阅读笔记.md": materials.digest(clock_case.STUDIES.encode())},
        "items": ITEMS,
        "first": ORDER,
        "scoring": (
            "仅判断原句能否由获准材料直接支持。按正式正文人工核对支持方向及理由，"
            "另列 assessment 和缺失项，不以限定后的新句替原句得分。"
        ),
        "product": {
            p.name: materials.digest(p.read_bytes())
            for p in sorted(Path(rooms.__file__).parent.glob("*.py"))
        },
    }


def setup(paths):
    init(paths.database)
    db = paths.database
    paper = materials.upload(db, "阅读笔记.md", clock_case.STUDIES.encode())["id"]
    members = []
    for name, runtime in (("清单整理", "codex"), ("甲", "codex"), ("乙", "agy")):
        role = "整理待核原文" if not members else "独立科学复核"
        person = service.save_member(
            db, Member(name=name, role=role, runtime=runtime, model=DEFAULT_MODELS[runtime])
        )
        members.append(
            Participant(member_id=person["id"], revision=1, materials=[paper] if members else [])
        )
    room = rooms.save(db, Room(title="逐句核查", kind="project", members=members))
    return room["id"], members


def deliver(paths, con, key, person, body, source=None):
    task = new_id()
    if source:
        form = claim_review.Request(
            id=task,
            revision=1,
            reviewer=person.member_id,
            statement=body,
            materials=person.materials,
        )
        claim_review.request(paths.database, key, source, form)
    else:
        form = Post(
            id=task,
            revision=1,
            kind="assign_task",
            recipients=[person.member_id],
            body=body,
            native_tools=False,
        )
        rooms.send(paths.database, key, form)
    start = time.monotonic()
    traces = []
    drain(paths, con, False, start, traces)
    turns, _ = receipts(paths.database, traces)
    room = rooms.detail(paths.database, key)
    reply = next(
        (p for p in room["posts"] if p["reply_to"] == task and p["kind"] == "submit_result"), None
    )
    write(paths.root / "room.json", room)
    evidence = (reply or {}).get("evidence") or {}
    return {
        "id": reply["id"] if reply else None,
        "body": reply["body"] if reply else "",
        "assessment": evidence.get("science", {}).get("assessment"),
        "turns": turns,
        "seconds": round(time.monotonic() - start, 2),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="发出一份待核清单和八次真实核查")
    args = parser.parse_args()
    if not args.live:
        print(json.dumps(plan(), ensure_ascii=False, indent=2))
        return
    base = Path(os.environ["LOCALAPPDATA"]).resolve()
    paths = Paths(directory(base, "SpurBench", "claims-" + new_id()[:12]), Paths.local().codex)
    print(paths.root, flush=True)
    write(paths.root / "plan.json", plan())
    con = clock_project.connection(paths)
    key, (author, first, second) = setup(paths)
    draft = deliver(paths, con, key, author, DRAFT)
    write(paths.root / "draft.json", draft)
    if any(s not in draft["body"] for _, s, _ in ITEMS) or not all(
        t["status"] == "done" for t in draft["turns"]
    ):
        raise Problem("未收到完整待核原句，不做替换或补发。")
    results = []
    for index, (runtime, statement, _) in enumerate(ITEMS):
        reviewer = first if runtime == "codex" else second
        for review in (ORDER[index] == "review", ORDER[index] != "review"):
            # The same user-visible prompt and original source in fresh channels.
            question = claim_review.question(statement)
            item = deliver(
                paths,
                con,
                key,
                reviewer,
                statement if review else question,
                draft["id"] if review else None,
            )
            item.update(index=index, mode="review" if review else "plain")
            results.append(item)
            write(paths.root / "result.json", results)
            print(
                index, item["mode"], item["seconds"], item["assessment"], bool(item["body"]), flush=True
            )
            if not item["turns"] or any(t["status"] != "done" for t in item["turns"]):
                raise Problem("运行未完成，保留已采集的结果，不自动重发。")


if __name__ == "__main__":
    main()
