"""Question fan-out uses real per-member queues, not a shared native transcript."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from spur import materials, native, resources, rooms, service
from spur.db import init, new_id, transaction
from spur.jobs import claim, recover
from spur.models import Chat, Member, Participant, Post, Room, Stage

from .test_teams import invoke, submit
from .test_work import start


def commission(paths, *, can_ask=True, enable=True, kind="brief", table=b"x\n1"):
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
    source = materials.upload(db, "only-data.csv", table)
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


def test_a_claimed_reply_is_frozen_and_cannot_see_a_later_reply_in_advance(paths):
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
    owner = start(paths, lead)
    assert owner.session == job.session and "also_received" not in owner.team["data"]
    submit(second, "reply_message", "只可对齐四条记录", message_id=q2)
    second.finish("done")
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


@pytest.mark.parametrize("batch", [True, False])
def test_consultation_numbers_follow_actual_delivery_and_preserve_physical_lines(paths, batch):
    # Physical lines 4–5 are data record 3. A label can span multiple lines.
    table = 'endpoint,eligible\r\n心血管,5300\r\n代谢,4600\r\n"呼吸\r\n系统",6210\r\n'
    room, (lead, reader, analyst, _), job = commission(paths, table=table.encode())
    q1, q2 = [q["message_id"] for q in ask(job, [reader, analyst])["questions"]]
    job.finish("done")
    first = start(paths, reader)
    second = start(paths, analyst)
    source = second.materials[0]
    fact = {"label": "呼吸人数", "source": source, "column": "eligible", "rows": [3]}
    denied = submit(first, "reply_message", "{{呼吸人数}}", message_id=q1, facts=[fact])
    assert "未获" in denied["error"] and "6210" not in str(denied)
    submit(first, "reply_message", "先看口径", message_id=q1)
    first.finish("done")
    if not batch:
        earlier = start(paths, lead)
    bad = submit(second, "reply_message", "呼吸人数=621", message_id=q2, facts=[fact])
    assert "数字冲突" in bad["error"]
    assert "error" in submit(second, "reply_message", "不再引用", message_id=q2)
    args = dict(message_id=q2, body="呼吸组 {{呼吸人数}} 人", facts=[fact], request_id="facts")
    answer = submit(second, "reply_message", **args)
    assert submit(second, "reply_message", **args)["duplicate"]
    assert "error" in submit(second, "reply_message", **{**args, "facts": []})
    second.finish("done")
    if not batch:
        assert "reported_values" not in invoke(earlier, "list_tasks")
        earlier.finish("done")
    owner = start(paths, lead)
    expected = [{"label": "呼吸人数", "unit": "", "value": "6210", "via": answer["id"]}]
    assert owner.team["data"]["reported_values"] == expected
    assert invoke(owner, "list_tasks")["reported_values"] == expected
    assert (
        not owner.materials and source not in str(owner.team) and "only-data.csv" not in str(owner.team)
    )
    assert "数字冲突" in submit(owner, "submit_report", "呼吸人数=6120")["error"]
    assert submit(owner, "submit_report", "呼吸组有 {{呼吸人数}} 人，需复查")["state"] == "submitted"
    owner.finish("done")
    result = rooms.detail(paths.database, room)["posts"][-1]
    assert result["body"] == "呼吸组有 6210 人，需复查"
    bound = result["evidence"]["facts"][0]
    assert bound["via"] == answer["id"] and bound["source"]["id"] == source
    assert bound["rows"] == [3] and bound["file_lines"] == [4, 5]


def together(paths, count=2):
    room, (lead, *members), asker = commission(paths)
    result = ask(asker, members[:count])
    asker.finish("done")
    answers = []
    for i, question in enumerate(result["questions"]):
        peer = start(paths, members[i])
        args = {
            "request_id": "answer",
            "body": "核查" + str(i) + "。" * 450 + f"末尾{i}",
            "message_id": question["message_id"],
        }
        assert "末尾" not in str(peer.team)
        answer = submit(peer, "reply_message", **args)
        assert submit(peer, "reply_message", **args)["duplicate"]
        answers.append(answer["id"])
        peer.finish("done")
    return room, lead, answers


@pytest.mark.parametrize("count", [2, 3])
def test_unclaimed_consecutive_replies_keep_every_author_with_one_real_delivery(paths, count):
    room, lead, answers = together(paths, count)
    path = paths.database
    before = rooms.detail(path, room)["posts"]
    posts = [p for p in before if p["kind"] == "reply_message"]
    assert [p["id"] for p in posts] == answers
    assert all(p["delivered_with"] == answers[0] and not p["deliveries"] for p in posts[1:])
    with transaction(path, write=False) as db:
        assert rooms.usage(db, before[0]["id"]) == count + 2
        assert not rooms.pending(db, before[0]["id"])
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    assert service.overview(path)["rooms"][0]["active"] == 1
    init(path)
    owner = start(paths, lead)
    assert not claim(paths)
    data = owner.team["data"]
    assert owner.body == posts[0]["body"]
    assert [r["id"] for r in data["also_received"]] == answers[1:]
    assert [r["author"] for r in data["also_received"]] == ["数据员", "方法员"][: count - 1]
    assert all(f"末尾{i}" in native.prompt(owner, []) for i in range(count))
    tasks = invoke(owner, "list_tasks")
    assert [h["status"] for h in tasks["handoffs"]] == ["delivered"] * count
    assert [r["reply_id"] for r in tasks["discussions"][0]["responses"]] == answers
    decision = submit(owner, "request_decision", "请确认范围")["id"]
    owner.finish("done")
    rooms.send(
        path,
        room,
        Post(
            id=new_id(),
            revision=1,
            kind="decision",
            body="按现状汇报",
            reply_to=decision,
            recipients=[lead],
        ),
    )
    later = start(paths, lead)
    assert "also_received" not in later.team["data"] and "末尾" not in native.prompt(later, [])
    assert [h["status"] for h in invoke(later, "list_tasks")["handoffs"]] == ["delivered"] * count
    assert submit(later, "submit_report")["state"] == "submitted"
    later.finish("done")
    settled = rooms.detail(path, room)["posts"]
    first = next(p for p in settled if p["id"] == answers[0])
    assert first["deliveries"][0]["attempts"][0]["scope"]["discussion_replies"] == answers
    assert claim(paths) is None


@pytest.mark.parametrize("action", ["pause", "stop", "unknown", "recover"])
def test_batch_has_one_interruption_and_recovery_boundary(paths, action):
    path = paths.database
    room, lead, answers = together(paths)
    root = rooms.detail(path, room)["posts"][0]["id"]
    if action == "stop":
        rooms.stop_commission(path, room, root, 1)
        assert claim(paths) is None
        first = rooms.detail(path, room)["posts"][-2]
        assert first["deliveries"][0]["status"] == "cancelled"
        return
    if action == "pause":
        rooms.change_stage(path, room, Stage(revision=1, stage="paused"))
        assert not claim(paths)
        rooms.change_stage(path, room, Stage(revision=2, stage="active"))
    if action == "unknown":
        sent = start(paths, lead)
        recover(paths)
        assert not claim(paths)
        first = rooms.detail(path, room)["posts"][-2]
        assert first["deliveries"][0]["id"] == sent.id
        assert first["deliveries"][0]["status"] == "unknown"
        assert service.overview(path)["rooms"][0]["issues"] == 1
        return
    if action == "recover":
        preparing = claim(paths)
        recover(paths)
    job = start(paths, lead)
    if action == "recover":
        assert preparing.id == job.id
    assert job.team["data"]["also_received"][0]["id"] == answers[1]
    job.finish("done")
    assert not claim(paths)


def test_retry_keeps_exact_input_after_a_failed_first_connection(paths):
    _, (lead, a, b, _), asker = commission(paths)
    q1, q2 = ask(asker, [a, b])["questions"]
    asker.finish("done")
    first = start(paths, a)
    submit(first, "reply_message", "甲的答复", message_id=q1["message_id"])
    first.finish("done")
    second = start(paths, b)
    attempt = claim(paths)
    attempt.finish("blocked", error="模拟连接失败")
    service.action(paths.database, attempt.id, "retry")
    submit(second, "reply_message", "乙的答复", message_id=q2["message_id"])
    second.finish("done")
    retry = start(paths, lead)
    assert retry.id == attempt.id and "乙的答复" not in native.prompt(retry, [])
    retry.finish("done")
    last = start(paths, lead)
    assert last.body == "乙的答复"
    last.finish("done")


def test_queued_batch_has_no_early_preview_in_the_askers_active_turn(paths):
    _, (lead, a, b, _), asker = commission(paths)
    q1, q2 = ask(asker, [a, b])["questions"]
    peers = [start(paths, mid) for mid in (a, b)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda pair: submit(
                    pair[0], "reply_message", "尚未送达" + pair[0].id, message_id=pair[1]["message_id"]
                ),
                zip(peers, [q1, q2], strict=True),
            )
        )
    assert all(r["state"] == "queued" for r in results)
    for peer in peers:
        peer.finish("done")
    earlier = invoke(asker, "list_tasks")
    assert [s["status"] for s in earlier["handoffs"]] == ["returning", "returning"]
    assert "尚未送达" not in str(earlier)
    assert not claim(paths)
    assert "error" in submit(asker, "submit_report")
    asker.finish("done")
    owner = start(paths, lead)
    assert all("尚未送达" + p.id in native.prompt(owner, []) for p in peers)
    owner.finish("done")
    assert not claim(paths)


def test_an_intervening_human_instruction_keeps_its_position(paths):
    room, (lead, a, b, _), asker = commission(paths)
    q1, q2 = ask(asker, [a, b])["questions"]
    asker.finish("done")
    first = start(paths, a)
    submit(first, "reply_message", "第一份", message_id=q1["message_id"])
    first.finish("done")
    root = rooms.detail(paths.database, room)["posts"][0]["id"]
    rooms.send(
        paths.database,
        room,
        Post(
            id=new_id(),
            revision=1,
            kind="follow_up",
            body="保留预先约定",
            reply_to=root,
            recipients=[lead],
        ),
    )
    second = start(paths, b)
    submit(second, "reply_message", "第二份", message_id=q2["message_id"])
    second.finish("done")
    for message in ("第一份", "保留预先约定", "第二份"):
        owner = start(paths, lead)
        assert owner.body == message and "also_received" not in owner.team["data"]
        if message != "第二份":
            assert "第二份" not in native.prompt(owner, [])
        owner.finish("done")
    assert not claim(paths)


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
