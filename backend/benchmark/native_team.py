"""Opt-in live test of a Codex lead and an agy analyst sharing one synthetic result.

Run with python -m benchmark.native_team from backend. Up to three paid turns.
"""

import json
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from spur import db, jobs, materials, rooms, service, worker
from spur.config import Paths
from spur.models import Member, Participant, Post, Room


def check(paths):
    path = paths.database
    db.init(path)
    conn = worker.Connections(paths)
    participants = []
    value = secrets.token_hex(8)
    sample = materials.upload(path, "source.txt", value.encode())
    for runtime, role in [("codex", "负责人"), ("agy", "数据员")]:
        conn.inspect(runtime)
        status = conn.snapshot()[runtime]
        if status.get("error"):
            raise RuntimeError(status["error"])
        model = next((m for m in status["models"] if m["default"]), status["models"][0])
        person = service.save_member(
            path, Member(name=role, role=role, runtime=runtime, model=model["id"])
        )
        participants.append(
            Participant(
                member_id=person["id"], revision=1, materials=[sample["id"]] if runtime == "agy" else []
            )
        )
    lead = participants[0].member_id
    key = rooms.save(path, Room(kind="project", title="Synthetic", members=participants, lead_id=lead))[
        "id"
    ]
    rooms.send(
        path,
        key,
        Post(
            id=db.new_id(),
            revision=1,
            kind="brief",
            recipients=[lead],
            native_tools=True,
            body="请委派数据员核对其获准的 source.txt，要求将其中的合成编号按原文写入 outputs/result.txt，"
            "提交结果时在正文中写出编号并附上该文件。编号允许组内共享。收到后你用正式报告告诉我编号。"
            "只做这一次委派，不要联网，不要读其他文件。",
        ),
    )
    for runtime in ("codex", "agy", "codex"):
        job = jobs.claim(paths)
        assert job and job.native_tools and job.member["runtime"] == runtime
        assert bool(job.materials) == (runtime == "agy")
        assert not {"write_output", "run_python", "read_skill", "inspect_tables"}.intersection(job.tools)
        print("running", runtime, job.tools, flush=True)
        worker.deliver(job, conn)
        posts = rooms.detail(path, key)["posts"]
        turn = next(t for p in posts for t in p["deliveries"] if t["id"] == job.id)
        print(
            json.dumps(
                dict(
                    status=turn["status"],
                    error=turn["error"],
                    reply=turn["answer"][:420],
                    events=[e["title"] for e in turn["events"]],
                    posts=[p["kind"] for p in posts],
                ),
                ensure_ascii=False,
            ),
            flush=True,
        )
        assert turn["status"] == "done"
    assert [p["kind"] for p in posts] == ["brief", "assign_task", "submit_result", "submit_report"]
    assert value in posts[-1]["body"] and value in posts[-2]["body"]
    with db.transaction(path, write=False) as cx:
        assert (
            cx.execute("SELECT count(*) FROM post_files WHERE post_id=?", (posts[-2]["id"],)).fetchone()[
                0
            ]
            == 1
        )
    print("PASS delegation, private input, native delivery, report")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="spur-team-") as temporary:
        root = Path(temporary)
        check(Paths(root, Paths.local().codex, root / "home", True))
