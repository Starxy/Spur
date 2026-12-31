"""Offline scale check on a new, synthetic workbench. No workers or model calls."""

import argparse
import json
import math
import sqlite3
import statistics
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter

from spur import agenda, materials, memory, rooms, service
from spur.db import encode, init, new_id, now, rows, transaction
from spur.models import Member, Participant, Room


@dataclass(frozen=True)
class Size:
    projects: int
    messages_per_other: int
    long_history: int
    documents: int
    notes_per_project: int


SIZES = {
    "small": Size(10, 20, 100, 500, 200),
    "medium": Size(100, 60, 1000, 5000, 200),
    "large": Size(500, 100, 5000, 25000, 200),
    "dense": Size(2, 20, 100, 500, 50000),
}

TEXT = "本轮核对共同测量与验证集定义。按同一人群和观察期比较，不能把空白解释为零。"
COMMON = "验证集"
RARE = "仅限本组的校验码"


def messages(db, chat, count, project=None):
    """Bulk-load historical messages, one delivery and three events per question."""
    stamp = now()
    items = [(new_id(), new_id(), f"第{i}轮 {TEXT}") for i in range(count)]
    if project:
        db.executemany(
            """INSERT INTO room_posts(id,room_id,revision,epoch,root_id,kind,body,
               recipients_json,created_at) VALUES (?,?,1,1,?,'message',?,?,?)""",
            ((p, project, p, body, encode([chat["member_id"]]), stamp) for p, _, body in items),
        )
    db.executemany(
        """INSERT INTO turns(id,chat_id,session_id,revision,body,status,sent_at,answer,
           created_at,updated_at) VALUES(?,?,?,1,?,'done',?,?,?,?)""",
        (
            (t, chat["id"], chat["session_id"], body, stamp, TEXT * 6, stamp, stamp)
            for _, t, body in items
        ),
    )
    if project:
        db.executemany(
            "INSERT INTO room_deliveries(turn_id,post_id,member_id) VALUES (?,?,?)",
            ((t, p, chat["member_id"]) for p, t, _ in items),
        )
    db.executemany(
        "INSERT INTO events(turn_id,kind,title,detail,created_at) VALUES(?,?,?,?,?)",
        ((t, k, "模拟回执", TEXT, stamp) for _, t, _ in items for k in ("send", "read", "progress")),
    )


def populate(path: Path, size: Size):
    if path.exists():
        raise ValueError("需要全新的临时数据库。")
    init(path)
    with transaction(path) as db:
        agent = service.save_member(
            db, Member(name="模拟成员", role="复核", runtime="codex", model="offline")
        )
        mid = agent["id"]
        person = Participant(member_id=mid, revision=1)
        chat = service.start_channel(db, mid, "模拟单聊")
        messages(db, chat, size.long_history)
        for i in range(size.documents):
            materials.upload(db, f"资料{i:05d}.txt", f"合成材料{i} {TEXT * 4}".encode())
        projects = []
        stamp = now()
        for i in range(size.projects):
            project = rooms.save(
                db,
                Room(
                    kind="project",
                    title=f"课题{i}",
                    goal="复核合成记录的使用范围",
                    members=[person],
                    lead_id=mid,
                ),
            )
            key = project["id"]
            channel = service.start_channel(db, mid, project["title"], room=project)
            messages(db, channel, size.messages_per_other if i else size.long_history, key)
            # All workspaces have many hits for one long term, and the active scope stays small.
            entries = [
                (new_id(), key, f"课题{i} 阅读记录{j} {TEXT}", stamp)
                for j in range(size.notes_per_project)
            ]
            db.executemany(
                """INSERT INTO memories(id,version,room_id,epoch,body,retired,created_at)
                VALUES(?,1,?,1,?,0,?)""",
                entries,
            )
            db.executemany(
                "INSERT INTO memory_search(id,body) VALUES(?,?)", ((e[0], e[2]) for e in entries)
            )
            projects.append(key)
        key = projects[0]
        questions = [
            agenda.save(db, key, agenda.Question(id=new_id(), version=0, revision=1, title=title))["id"]
            for title in ("对照", "排除")
        ]
        # Real revisions plus same-text decoys in another question/project and a retired note.
        local = {"room_id": key, "room_revision": 1}
        forms = [
            {},
            local,
            {**local, "question_id": questions[0]},
            {**local, "question_id": questions[1]},
            {**local, "room_id": projects[1]},
            local,
        ]
        target = set()
        for i, scope in enumerate(forms):
            note = memory.Note(id=new_id(), version=0, body="已更正的记录", **scope)
            memory.save(db, note)
            memory.save(
                db, note.model_copy(update={"version": 1, "body": RARE + str(i), "retired": i == 5})
            )
            if i < 3:
                target.add(note.id)
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("合成数据的引用不完整。")
    return key, chat["id"], questions[0], target


def recent(path, key, limit=40, before=2**63 - 1):
    """Read-only prototype for shared conversation, omitting full logs and private tasks."""
    with transaction(path, write=False) as db:
        group = rooms.room(db, key)
        return rows(
            db,
            """WITH page AS MATERIALIZED (
              SELECT seq,id,body FROM room_posts
              WHERE room_id=? AND epoch=? AND kind='message' AND seq<?
              ORDER BY seq DESC LIMIT ?)
            SELECT p.seq,p.id,p.body,d.member_id,t.id AS turn_id,t.status,t.answer
            FROM page p JOIN room_deliveries d ON d.post_id=p.id JOIN turns t ON t.id=d.turn_id
            ORDER BY p.seq DESC,d.member_id""",
            (key, group["epoch"], before, limit),
        )


def local_search(path, form, *, split=False):
    """Compare a scope-first scan to FTS5 only on these short, synthetic Chinese notes."""
    if not form.question_id or form.view != "available" or form.offset or form.local_only:
        raise ValueError("试验只读一个问题下的首批可选项。")
    with transaction(path, write=False) as db:
        group = memory.project(db, form.room_id)
        agenda.get(db, form.room_id, form.question_id)
        db.create_function("fold", 1, str.casefold)
        # Both variants preserve the tie-breaker in memory.search. In the split
        # case the 42nd row of either stream cannot appear in the first 41.
        scopes = (None, form.room_id) if split else (form.room_id,)
        clause = "m.room_id IS :room" if split else "(m.room_id IS NULL OR m.room_id=:room)"
        candidates = []
        for scope in scopes:
            candidates.extend(
                rows(
                    db,
                    f"""SELECT m.rowid AS position,m.* FROM memories m
                WHERE {clause} AND m.retired=0
                AND (m.epoch IS NULL OR m.epoch=:epoch) AND m.root_id IS NULL
                AND (m.question_id IS NULL OR m.question_id=:question)
                AND {memory.CURRENT} AND instr(fold(m.body),:q)>0
                ORDER BY m.created_at DESC,m.rowid DESC LIMIT 41""",
                    dict(
                        room=scope,
                        epoch=group["epoch"],
                        question=form.question_id,
                        q=form.query.casefold(),
                    ),
                )
            )
        page = sorted(candidates, key=lambda m: (m["created_at"], m["position"]), reverse=True)
        for item in page:
            del item["position"]
        return {
            "items": [memory.display(m, group) for m in page[:40]],
            "next": 40 if len(page) > 40 else None,
        }


def timing(call, rounds):
    def trial():
        t = perf_counter()
        result = call()
        data = encode(result).encode("utf-8")
        return (perf_counter() - t) * 1000, len(data)

    trial()
    values = [trial() for _ in range(rounds)]
    samples = sorted(t for t, _ in values)
    return {
        "p50_ms": round(statistics.median(samples), 2),
        "p95_ms": round(samples[math.ceil(rounds * 0.95) - 1], 2),
        "json_bytes": values[0][1],
    }


def run(path, size, rounds):
    start = perf_counter()
    key, chat, question, target = populate(path, size)
    result = {
        "size": asdict(size),
        "sqlite": sqlite3.sqlite_version,
        "db_bytes": path.stat().st_size,
        "seed_s": round(perf_counter() - start, 2),
        "rounds": rounds,
    }
    posts = rooms.detail(path, key)["posts"]
    page = recent(path, key)
    previous = recent(path, key, before=page[-1]["seq"])
    expected = [(p["id"], p["body"], p["deliveries"][0]["answer"]) for p in reversed(posts[-80:])]
    if expected != [(p["id"], p["body"], p["answer"]) for p in page + previous]:
        raise ValueError("分页结果与完整历史不一致。")
    del posts
    calls = {
        "overview": lambda: service.overview(path),
        "project": lambda: rooms.detail(path, key),
        "chat": lambda: service.conversation(path, chat),
        "page40": lambda: recent(path, key),
    }
    for name, term in (
        ("short", "验证"),
        ("common", COMMON),
        ("rare", RARE),
        ("obsolete", "已更正的记录"),
    ):
        form = memory.Search(room_id=key, question_id=question, query=term, view="available")
        found = memory.search(path, form)
        if found != local_search(path, form) or found != local_search(path, form, split=True):
            raise ValueError("词项、顺序、权限或版本不同。")
        ids = {item["id"] for item in found["items"]}
        if (name == "rare" and ids != target) or (name == "obsolete" and ids):
            raise ValueError("旧版本或跨范围条目被选中。")
        if name in ("short", "common") and (len(ids) != 40 or found["next"] != 40):
            raise ValueError("高频词命中与预期不符。")
        calls[name] = lambda form=form: memory.search(path, form)
        if name in ("common", "rare"):
            calls["scope_first_" + name] = lambda form=form: local_search(path, form)
            calls["split_" + name] = lambda form=form: local_search(path, form, split=True)
    result["measurements"] = {name: timing(call, rounds) for name, call in calls.items()}

    # Run after the read tests so the same revision does not compete with itself.
    note = memory.Note(id=new_id(), version=0, room_id=key, room_revision=1, body="检查修订")

    def revise():
        nonlocal note
        saved = memory.save(path, note)
        note = note.model_copy(
            update={"version": saved["version"], "body": f"复核批次 {saved['version']}"}
        )
        return saved

    result["measurements"]["edit"] = timing(revise, rounds)
    result["edit_versions"] = len(memory.history(path, note.id, key))
    if result["edit_versions"] != rounds + 1:
        raise ValueError("修订版本数与写入次数不符。")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", choices=SIZES, default="small")
    parser.add_argument("--rounds", type=int, default=20)
    args = parser.parse_args()
    if not 1 <= args.rounds <= 100:
        parser.error("重复次数为 1 到 100。")
    with tempfile.TemporaryDirectory(prefix="spur-workbench-") as folder:
        print(json.dumps(run(Path(folder) / "trial.sqlite3", SIZES[args.size], args.rounds)))
