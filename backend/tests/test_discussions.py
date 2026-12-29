"""Question fan-out uses real per-member queues, not a shared native transcript."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from spur import materials, native, resources, rooms, service
from spur.db import init, new_id, transaction
from spur.jobs import claim
from spur.models import Chat, Member, Participant, Post, Room

from .test_teams import invoke, submit
from .test_work import start


def commission(paths, *, can_ask=True, enable=True, kind="brief"):
    db = paths.database
    people = [
        service.save_member(
            db,
            Member(
                name=name,
                role=name,
                runtime="codex" if i == 0 else "agy",
                model="model",
                tools=["convene", "record_finding"],
            ),
        )
        for i, name in enumerate(["知远", "文献员", "数据员", "方法员"])
    ]
    source = materials.upload(db, "only-data.csv", b"x\n1")
    crew = [p["id"] for p in people]
    everyone = []
    for i, person in enumerate(people):
        policy = resources.policy(person)
        if not enable and not i:
            policy["tools"] = []
        everyone.append(
            Participant(
                member_id=person["id"],
                revision=1,
                materials=[source["id"]] if i == 2 else [],
                can_ask=can_ask,
                **policy,
            )
        )
    room = rooms.save(
        db, Room(title="先例", goal="核对组会材料", kind="project", lead_id=crew[0], members=everyone)
    )
    rooms.send(
        db, room["id"], Post(id=new_id(), revision=1, kind=kind, body="提出建议", recipients=[crew[0]])
    )
    return room["id"], crew, start(paths, crew[0])


def ask(job, members, request="first"):
    return submit(job, "convene", "同一口径能比较吗？", request, member_ids=members)


def test_replies_are_separate_deliveries_and_not_visible_in_advance(paths):
    room, (lead, reader, analyst, _), job = commission(paths)
    assert "convene" in job.tools and "convene" in native.prompt(job, [])
    roster = {p["id"]: p["address"] for p in invoke(job, "list_members")["members"]}
    result = ask(job, [roster[reader], analyst])
    q1, q2 = [q["message_id"] for q in result["questions"]]
    assert ask(job, [reader, roster[analyst]])["duplicate"]
    assert "error" in ask(job, [analyst, reader])
    assert "error" in submit(job, "send_message", "同一口径能比较吗？", "first", member_id=reader)
    assert "error" in submit(job, "submit_report")
    job.finish("done")
    first = start(paths, reader)
    assert not first.materials and first.team["data"]["message_id"] == q1
    assert first.team["data"]["discussion"] and analyst not in str(first.team["data"])
    assert "discussions" not in invoke(first, "list_tasks")
    submit(first, "reply_message", "论文缺少评价标准", message_id=q1)
    first.finish("done")
    second = start(paths, analyst)
    assert second.materials and second.team["data"]["message_id"] == q2
    assert "论文缺少" not in str(second.team)
    submit(second, "reply_message", "只可对齐四条记录", message_id=q2)
    second.finish("done")
    owner = start(paths, lead)
    assert owner.session == job.session
    topics = invoke(owner, "list_tasks")["discussions"]
    assert [r["status"] for r in topics[0]["responses"]] == ["delivered", "returning"]
    assert "论文缺少" in str(topics) and "只可对齐" not in str(topics)
    assert "error" in submit(owner, "submit_report")
    owner.finish("done")
    last = start(paths, lead)
    assert "只可对齐" in str(invoke(last, "list_tasks")["discussions"])
    assert submit(last, "submit_report", "比较条件不齐")["state"] == "submitted"
    last.finish("done")
    init(paths.database)
    history = rooms.detail(paths.database, room)["posts"]
    assert [p["kind"] for p in history if p.get("discussion_id") == result["id"]] == [
        "send_message",
        "send_message",
        "reply_message",
        "reply_message",
    ]
    assert claim(paths) is None


@pytest.mark.parametrize("kwargs", [{"can_ask": False}, {"enable": False}, {"kind": "assign_task"}])
def test_convene_is_not_a_general_messaging_grant(paths, kwargs):
    room, crew, job = commission(paths, **kwargs)
    assert "convene" not in job.tools
    assert "convene" not in job.member["tools"]
    assert "error" in ask(job, crew[1:3])
    assert len(rooms.detail(paths.database, room)["posts"]) == 1


def test_private_session_does_not_advertise_team_tools_from_the_profile(paths):
    db = paths.database
    member = service.save_member(
        db,
        Member(
            name="分析",
            role="检查",
            runtime="codex",
            model="model",
            tools=["convene", "request_review", "record_finding", "read_artifact"],
        ),
    )
    chat = service.create_chat(db, Chat(member_id=member["id"]))
    view = service.conversation(db, chat["id"])
    assert "convene" in view["member"]["tools"]
    assert view["sessions"][0]["member"]["tools"] == ["record_finding"]


def test_all_or_nothing_budget_and_duplicate_validation(paths, monkeypatch):
    room, (lead, a, b, c), job = commission(paths)
    address = next(m["address"] for m in invoke(job, "list_members")["members"] if m["id"] == a)
    for recipients in ([a], [a, lead], [a, address], [a, new_id()], [a, b, c, 123], a):
        assert "error" in ask(job, recipients)
    monkeypatch.setattr(rooms, "MAX_DELIVERIES", 4)
    assert "error" in ask(job, [a, b])
    assert len(rooms.detail(paths.database, room)["posts"]) == 1
    with transaction(paths.database, write=False) as db:
        assert db.execute("SELECT count(*) FROM discussion_questions").fetchone()[0] == 0
    monkeypatch.setattr(rooms, "MAX_DELIVERIES", 5)
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(lambda _: ask(job, [a, b]), range(2)))
    assert result[0]["id"] == result[1]["id"] and sum("duplicate" in r for r in result) == 1
    assert invoke(job, "list_tasks")["available_for_new_work"] == 0
    assert len(rooms.detail(paths.database, room)["posts"]) == 3


def test_consultation_that_would_close_a_wait_cycle_rolls_back(paths):
    room, (lead, a, b, _), job = commission(paths)
    task = submit(job, "assign_task", member_id=a)
    job.finish("done")
    peer = start(paths, a)
    assert "error" in ask(peer, [b, lead])
    assert len(rooms.detail(paths.database, room)["posts"]) == 2
    assert submit(peer, "submit_result", task_id=task["id"])["state"] == "queued"
    peer.finish("done")
    assert start(paths, lead).member["id"] == lead
