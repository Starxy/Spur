"""Synthetic end-to-end handoffs through the same bridge as both native clients."""

import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from spur import bridge, materials, native, rooms, service
from spur.db import Problem, init, new_id, transaction
from spur.jobs import claim, recover
from spur.models import Chat, EditMember, EditRoom, Member, Message, Participant, Post, Room, Stage


def member(path, name, runtime="codex"):
    return service.save_member(
        path,
        Member(
            name=name,
            role=f"负责{name}",
            model="synthetic",
            runtime=runtime,
            instructions="只用获准资料",
            terminal="write" if runtime == "codex" else "off",
        ),
    )["id"]


@pytest.fixture
def team(paths):
    path = paths.database
    lead = member(path, "知远")
    reviewer = member(path, "方差", "agy")
    keeper = member(path, "小数")
    doc = materials.upload(path, "方法.txt", b"method A")
    table = materials.upload(path, "记录.csv", b"export Q47")
    form = Room(
        title="组会",
        kind="project",
        goal="核对版本",
        lead_id=lead,
        members=[
            Participant(member_id=lead, revision=1, duty="掌握目标"),
            Participant(member_id=reviewer, revision=1, can_ask=True, materials=[doc["id"]]),
            Participant(member_id=keeper, revision=1, materials=[table["id"]]),
        ],
    )
    key = rooms.save(path, form)["id"]
    return path, key, form, lead, reviewer, keeper


def post(team, kind="brief", recipients=None, **kwargs):
    path, key, _, lead, *_ = team
    form = Post(
        id=new_id(),
        revision=kwargs.pop("revision", 1),
        kind=kind,
        body=kwargs.pop("body", "核对"),
        recipients=[lead] if recipients is None else recipients,
        **kwargs,
    )
    rooms.send(path, key, form)
    return form


def start(paths, mid):
    job = claim(paths)
    assert job and job.member["id"] == mid and job.member["terminal"] == "off"
    listing = bridge.handle(job.path, job.ticket, "tools/list", {})
    assert {tool["name"] for tool in listing["tools"]} == set(job.tools)
    assert invoke(job, "list_members").get("error")
    job.connected(job.native or new_id(), "isolated", "synthetic", "start")
    job.sending()
    job.accepted(new_id())
    return job


def invoke(job, name, /, **args):
    answer = bridge.handle(job.path, job.ticket, "tools/call", {"name": name, "arguments": args})
    result = json.loads(answer["content"][0]["text"])
    assert answer["isError"] == ("error" in result)
    return result


def submit(job, tool, body="答复", request_id=None, **args):
    return invoke(job, tool, body=body, request_id=request_id or new_id(), **args)


def test_recipient_address_is_exact_and_scoped_to_the_current_commission(paths, team):
    path, key, _, lead, reviewer, keeper = team
    post(team)
    first = start(paths, lead)
    roster = invoke(first, "list_members")
    assert "address" in roster["member_id_hint"]
    contacts = {p["id"]: p for p in roster["members"]}
    # A real handoff stalled after the report quoted 33 characters for a 32-character id.
    bad_id = reviewer[:18] + "00" + reviewer[19:]
    denied = submit(first, "assign_task", member_id=bad_id)
    assert "list_members" in denied["error"] and "address" in denied["error"]
    address = contacts[reviewer]["address"]
    assert address.startswith("@") and len(address) == 9 and address != contacts[keeper]["address"]
    for value in [reviewer[:8], contacts[reviewer]["name"], address[1:], address + "0"]:
        assert "error" in submit(first, "assign_task", member_id=value)
    assert len(rooms.detail(path, key)["posts"]) == 1
    task = submit(first, "assign_task", "核对", "test", member_id=address)["id"]
    assert submit(first, "assign_task", "核对", "test", member_id=reviewer)["duplicate"]
    assert "error" in submit(first, "assign_task", "核对", "test", member_id=contacts[keeper]["address"])
    first.finish("done")
    peer = start(paths, reviewer)
    assert submit(peer, "submit_result", task_id=task)["state"] == "queued"
    peer.finish("done")
    again = start(paths, lead)
    assert address in {p["address"] for p in invoke(again, "list_members")["members"]}
    assert submit(again, "submit_report")["state"] == "submitted"
    again.finish("done")
    post(team)
    latest = start(paths, lead)
    assert address not in {p["address"] for p in invoke(latest, "list_members")["members"]}
    assert "error" in submit(latest, "assign_task", member_id=address)


def test_ambiguous_address_is_never_used_to_guess_a_recipient(paths, team, monkeypatch):
    _, _, _, lead, reviewer, keeper = team
    post(team)
    job = start(paths, lead)
    monkeypatch.setattr("spur.collaboration.digest", lambda _: "a" * 64)
    members = invoke(job, "list_members")["members"]
    assert {p["id"] for p in members} == {reviewer, keeper}
    assert all(p["address"] == p["id"] for p in members)
    assert "error" in submit(job, "assign_task", member_id="@aaaaaaaa")
    assert submit(job, "assign_task", member_id=keeper)["state"] == "queued"


def test_full_delivery_dedup_restart_and_visibility(paths, team):
    path, key, form, lead, reviewer, keeper = team
    private = service.create_chat(path, Chat(member_id=lead))
    service.send(path, private["id"], Message(id=new_id(), body="不应转发", revision=1))
    dm = claim(paths)
    dm.finish("done", answer="秘密")
    outsider = member(path, "未受邀")
    goal = post(team, body="组织独立复核，研究者回执 X097")
    first = start(paths, lead)
    assert "send_message" not in first.tools
    assert "assign_task" in first.tools and not first.materials
    contacts = invoke(first, "list_members")["members"]
    assert {p["id"] for p in contacts} == {reviewer, keeper}
    assert "materials" not in str(contacts) and "instructions" not in str(contacts)
    assert [p["runtime"] for p in contacts] == ["agy", "codex"]
    assert service.overview(path)["rooms"][0]["working"] == [lead]
    assert "秘密" not in str(first.team) and dm.session != first.session
    assert submit(first, "assign_task", member_id=outsider).get("error")
    assert submit(first, "assign_task", member_id=lead).get("error")
    assert submit(first, "assign_task", member_id=reviewer, sender=lead).get("error")

    def delegate(_):
        return submit(first, "assign_task", "复核方法", "one", member_id=reviewer)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(delegate, range(12)))
    assert sum(bool(x.get("duplicate")) for x in results) == 11
    task = results[0]["id"]
    assert submit(first, "assign_task", "different", "one", member_id=reviewer).get("error")
    assert submit(first, "submit_report").get("error")
    first.finish("done", answer="已委派")
    review = start(paths, reviewer)
    assert "X097" not in str(review.team) and "X097" not in review.body
    assert "assign_task" not in review.tools and "send_message" in review.tools
    assert submit(review, "assign_task", member_id=keeper).get("error")
    assert submit(review, "send_message", member_id=lead).get("error")
    assert invoke(review, "read_material", id=form.members[1].materials[0])["text"] == "method A"
    assert invoke(review, "read_material", id=form.members[2].materials[0]).get("error")
    q = submit(review, "send_message", "记录是否就绪", member_id=keeper)["id"]
    assert submit(review, "submit_result", task_id=task).get("error")
    review.finish("done", answer="咨询")
    archive = start(paths, keeper)
    assert submit(archive, "submit_result", task_id=task).get("error")
    assert submit(archive, "reply_message", message_id=task).get("error")
    assert submit(archive, "send_message", member_id=reviewer).get("error")
    assert "method A" not in str(archive.team)
    reply = submit(archive, "reply_message", "Q47", message_id=q)["id"]
    assert submit(archive, "reply_message", message_id=q).get("error")
    archive.finish("done", answer="已回复")
    review2 = start(paths, reviewer)
    assert review2.team["data"]["id"] == reply and review2.team["data"]["pending"][0]["id"] == task
    assert review2.session == review.session and review2.native == review.native
    result = submit(review2, "submit_result", "A / Q47", "signed", task_id=task)
    assert submit(review2, "submit_result", "A / Q47", "signed", task_id=task)["duplicate"]
    review2.finish("done", answer="已交回")
    recover(paths)
    recover(paths)
    again = start(paths, lead)
    assert again.native == first.native and again.body == "A / Q47"
    assert again.team["data"]["id"] == result["id"]
    assert "记录是否就绪" not in str(again.team)
    assert submit(again, "submit_report", "报告", "report")["state"] == "submitted"
    assert submit(again, "submit_report", "报告", "report")["duplicate"]
    assert submit(again, "submit_report").get("error")
    assert submit(again, "assign_task", member_id=keeper).get("error")
    again.finish("done", answer="已交回报告")
    assert not claim(paths)
    assert rooms.send(path, key, goal)["id"] == goal.id and claim(paths) is None
    feed = rooms.detail(path, key)
    assert len(feed["posts"]) == 6
    assert [p["kind"] for p in feed["posts"]] == [
        "brief",
        "assign_task",
        "send_message",
        "reply_message",
        "submit_result",
        "submit_report",
    ]
    summary = service.overview(path)
    assert (
        len(summary["chats"]) == 1
        and summary["rooms"][0]["reports"] == 1
        and not summary["rooms"][0]["pending"]
    )
    assert all(
        word not in str(feed)
        for word in ("秘密", "不应转发", "ticket_hash", first.native, "instructions")
    )
    with transaction(path, write=False) as db:
        cid = db.execute("SELECT chat_id FROM room_channels LIMIT 1").fetchone()[0]
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    with pytest.raises(Problem):
        service.conversation(path, cid)
    with pytest.raises(Problem):
        service.send(path, cid, Message(id=new_id(), body="绕开课题", revision=1))


def test_conversation_previews_hide_drafts_commissions_and_prior_scopes(paths, team):
    path, key, form, lead, reviewer, _ = team

    def preview():
        return service.overview(path)["rooms"][0]["preview"]

    assert preview() is None
    post(team, "note", [], body="本周议程")
    assert preview() == "本周议程"
    post(team, "message", [lead], body="本轮用哪个样本？")
    job = start(paths, lead)
    job.finish("done", answer="对齐访视。")
    assert preview() == "知远 · 对齐访视。"
    post(team, body="仅负责人可见的委托")
    private = start(paths, lead)
    assert submit(private, "submit_report", "正式提交，供研究者查看。").get("id")
    private.finish("done", answer="仅内部使用的草稿")
    assert preview() == "知远 · 对齐访视。"
    edit = EditRoom(**form.model_dump(), revision=1)
    edit.members[1].materials = []
    rooms.save(path, edit, key)
    assert preview() is None

    chat = service.create_chat(path, Chat(member_id=reviewer, title="单独核对"))
    service.send(path, chat["id"], Message(id=new_id(), revision=1, body="只查原件"))
    turn = start(paths, reviewer)
    assert service.overview(path)["chats"][0]["preview"] == "只查原件"
    turn.finish("done", answer="合" * 200)
    assert service.overview(path)["chats"][0]["preview"] == "合" * 160
    service.reset_session(path, chat["id"], 1)
    assert service.overview(path)["chats"][0]["preview"] is None


def test_group_fanout_and_new_epoch(paths, team):
    path, key, form, lead, reviewer, keeper = team
    note = post(team, "note", [], body="议程")
    assert not claim(paths)
    common = post(team, "message", [lead, reviewer], body="各自看法")
    rooms.send(path, key, common)
    with pytest.raises(Problem):
        rooms.send(path, key, common.model_copy(update={"recipients": [lead]}))
    a = start(paths, lead)
    assert a.tools == ["read_material"] and "议程" in str(a.team)
    assert submit(a, "assign_task", member_id=keeper).get("error")
    a.finish("done", answer="首份意见")
    b = start(paths, reviewer)
    assert "首份意见" not in str(b.team) and b.session != a.session
    b.finish("done", answer="第二份意见")
    post(team, "message", [keeper], quote_turn=a.id)
    other = start(paths, keeper)
    assert "第二份意见" in str(other.team) and other.team["data"]["quote"] == "首份意见"
    other.finish("done", answer="三方讨论")
    post(team, "message", [lead])
    follow = start(paths, lead)
    assert follow.native == a.native
    follow.finish("done")
    second = rooms.save(path, form)["id"]
    with pytest.raises(Problem):
        rooms.send(
            path,
            second,
            Post(id=new_id(), kind="message", revision=1, recipients=[lead], body="引", quote_turn=a.id),
        )
    rooms.send(
        path, second, Post(id=new_id(), kind="message", revision=1, recipients=[lead], body="新课题")
    )
    separate = start(paths, lead)
    assert separate.session != a.session and "议程" not in str(separate.team)
    separate.finish("done")
    edit = EditRoom(**form.model_dump(), revision=1)
    edit.members[1].materials = []
    rooms.save(path, edit, key)
    with pytest.raises(Problem):
        post(team, "message", [lead], revision=2, quote_post=note.id)
    post(team, "message", [reviewer], revision=2)
    fresh = start(paths, reviewer)
    assert not fresh.materials and fresh.session != b.session and "议程" not in str(fresh.team)


def test_pause_stop_and_member_revocation(paths, team):
    path, key, form, lead, reviewer, keeper = team
    goal = post(team)
    first = start(paths, lead)
    submit(first, "assign_task", member_id=reviewer)
    rooms.change_stage(path, key, Stage(revision=1, stage="paused"))
    assert first.stopping() and not claim(paths)
    with pytest.raises(Problem):
        invoke(first, "list_members")
    first.finish("cancelled")
    with pytest.raises(Problem):
        post(team, revision=2)
    rooms.change_stage(path, key, Stage(revision=2, stage="active"))
    reviewer_job = start(paths, reviewer)
    submit(reviewer_job, "send_message", member_id=keeper)
    rooms.stop_commission(path, key, goal.id, 3)
    assert not claim(paths) and reviewer_job.stopping()
    with pytest.raises(Problem):
        invoke(reviewer_job, "read_material", id=reviewer_job.materials[0])
    reviewer_job.finish("cancelled")
    post(team, revision=3)
    another = start(paths, lead)
    assert another.session != first.session
    submit(another, "assign_task", member_id=reviewer)
    with transaction(path, write=False) as db:
        previous = service.member(db, reviewer)
    values = {k: previous[k] for k in Member.model_fields}
    edit = EditMember(**values, revision=1, disabled=True)
    service.save_member(path, edit, reviewer)
    assert another.stopping() and not claim(paths)
    with pytest.raises(Problem):
        invoke(another, "list_members")
    feed = rooms.detail(path, key)
    assert feed["epoch"] == 2 and not any(m["member_id"] == reviewer for m in feed["members"])
    assert feed["versions"][0]["settings"]["members"][1]["materials"] == form.members[1].materials
    assert feed["posts"][-1]["deliveries"][0]["status"] == "cancelled"
    another.finish("cancelled")
    service.save_member(path, EditMember(**values, revision=2, disabled=False), reviewer)
    assert reviewer not in service.overview(path)["rooms"][0]["member_ids"]
    with pytest.raises(Problem, match="接收人"):
        post(team, "message", [reviewer], revision=feed["revision"])
    post(team, revision=feed["revision"])
    latest = start(paths, lead)
    assert reviewer not in str(invoke(latest, "list_members"))
    latest.finish("done")


def test_manual_assignment_and_decision(paths, team):
    path, key, _, lead, reviewer, keeper = team
    manual = post(team, "assign_task", [reviewer])
    a = start(paths, reviewer)
    assert set(a.tools) == {"read_material", "list_tasks", "request_decision", "submit_result"}
    decision = submit(a, "request_decision", "选哪一份？")["id"]
    assert submit(a, "submit_result", task_id=manual.id).get("error")
    a.finish("done")
    assert service.overview(path)["rooms"][0]["decisions"] == 1
    with pytest.raises(Problem):
        post(team, "decision", [keeper], reply_to=decision)
    answer = post(team, "decision", [reviewer], reply_to=decision, body="采用第一份")
    rooms.send(path, key, answer)
    with pytest.raises(Problem):
        post(team, "decision", [reviewer], reply_to=decision)
    b = start(paths, reviewer)
    assert b.native == a.native and b.body == "采用第一份"
    result = submit(b, "submit_result", task_id=manual.id)
    assert result["state"] == "submitted"
    b.finish("done")
    assert not claim(paths)
    assert not service.overview(path)["rooms"][0]["pending"]
    with pytest.raises(Problem):
        post(team, "follow_up", [reviewer], reply_to=manual.id)
    summary = service.overview(path)["rooms"][0]
    assert not summary["decisions"] and not summary["working"]
    assert summary["results"] == 1 and summary["reports"] == 0


def test_actual_stdio_and_pending_without_submission(paths, team):
    path, key, _, lead, reviewer, keeper = team
    brief = post(team)
    first = start(paths, lead)
    messages = [
        {"method": "tools/list", "params": {}},
        {"method": "tools/call", "params": {"name": "list_members", "arguments": {}}},
        {
            "method": "tools/call",
            "params": {
                "name": "assign_task",
                "arguments": {"member_id": reviewer, "body": "核对方法", "request_id": "case"},
            },
        },
    ]
    result = subprocess.run(
        [sys.executable, "-I", "-u", str(Path(bridge.__file__).resolve())],
        env={**os.environ, "SPUR_DB": str(path), "SPUR_TICKET": first.ticket},
        cwd=paths.root,
        input="".join(
            json.dumps({**m, "id": i, "jsonrpc": "2.0"}) + "\n" for i, m in enumerate(messages)
        ).encode(),
        capture_output=True,
        check=True,
        timeout=15,
    )
    result = [json.loads(line)["result"] for line in result.stdout.splitlines()]
    tools = {t["name"]: t for t in result[0]["tools"]}
    assert tools["list_members"]["annotations"]["readOnlyHint"]
    assert not tools["assign_task"]["annotations"]["readOnlyHint"]
    assert reviewer in str(result[1]) and not result[2]["isError"]
    first.finish("done")
    review = start(paths, reviewer)
    review.finish("done", answer="口头说完成")
    assert not claim(paths) and service.overview(path)["rooms"][0]["pending"] == 1
    task = rooms.detail(path, key)["posts"][1]
    post(team, "follow_up", [reviewer], reply_to=task["id"])
    follow = start(paths, reviewer)
    assert follow.native == review.native and follow.team["data"]["pending"][0]["id"] == task["id"]
    assert submit(follow, "submit_result", task_id=task["id"])["state"] == "queued"
    follow.finish("done")
    returned = start(paths, lead)
    assert returned.team["data"]["in_reply_to"]["id"] == task["id"]
    rooms.stop_commission(path, key, brief.id, 1)
    assert returned.stopping()


def test_concurrent_results_and_budget(paths, team, monkeypatch):
    path, key, _, lead, reviewer, keeper = team
    monkeypatch.setattr(rooms, "MAX_DELIVERIES", 5)
    post(team)
    first = start(paths, lead)
    left = submit(first, "assign_task", member_id=reviewer)["id"]
    right = submit(first, "assign_task", member_id=keeper)["id"]
    assert submit(first, "assign_task", "more", member_id=keeper).get("error")
    first.finish("done")
    a, b = start(paths, reviewer), start(paths, keeper)
    assert submit(a, "send_message", member_id=keeper).get("error")
    assert submit(a, "submit_result", task_id=left)["id"]
    assert submit(b, "submit_result", task_id=right)["id"]
    a.finish("done")
    b.finish("done")
    one = start(paths, lead)
    assert not claim(paths)
    assert submit(one, "submit_report").get("error")
    one.finish("done")
    two = start(paths, lead)
    assert two.native == first.native and submit(two, "submit_report")["id"]
    two.finish("done")
    assert not claim(paths)


def test_stage_transition_group_to_project_and_archive(paths, team):
    path, _, form, lead, reviewer, _ = team
    group = Room(
        title="临时",
        kind="group",
        members=[Participant(member_id=m, revision=1) for m in (lead, reviewer)],
    )
    key = rooms.save(path, group)["id"]
    group_team = (path, key, group, lead)
    with pytest.raises(Problem):
        post(group_team)
    post(group_team, "note", [])
    promoted = rooms.save(path, EditRoom(**form.model_dump(), revision=1), key)
    assert promoted["kind"] == "project" and promoted["epoch"] == 2
    post(group_team, revision=2)
    rooms.change_stage(path, key, Stage(revision=2, stage="archived"))
    rooms.change_stage(path, key, Stage(revision=3, stage="active"))
    assert not claim(paths)
    assert rooms.detail(path, key)["posts"][1]["deliveries"][0]["status"] == "cancelled"
    with pytest.raises(Problem):
        rooms.save(path, EditRoom(**form.model_dump(), revision=2), key)


def test_schema_upgrade_does_not_replace_data(paths, person, chat_id):
    path = paths.database
    service.send(path, chat_id, Message(id=new_id(), body="原有消息", revision=1))
    with sqlite3.connect(path) as raw:
        for table in (
            "room_deliveries",
            "room_posts",
            "room_channels",
            "room_versions",
            "room_members",
            "rooms",
        ):
            raw.execute("DROP TABLE " + table)
        raw.execute("PRAGMA user_version=1")
    init(path)
    init(path)
    assert service.overview(path)["members"][0]["id"] == person["id"]
    assert claim(paths).body == "原有消息"
    assert service.overview(path)["rooms"] == []
    with transaction(path, write=False) as db:
        from spur.db import SCHEMA_VERSION

        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_unrelated_incoming_question_does_not_prevent_submission(paths, team):
    _, _, _, lead, reviewer, keeper = team
    post(team)
    first = start(paths, lead)
    review = submit(first, "assign_task", member_id=reviewer)["id"]
    archive = submit(first, "assign_task", member_id=keeper)["id"]
    first.finish("done")
    a, b = start(paths, reviewer), start(paths, keeper)
    q = submit(a, "send_message", "待投递的独立问题", member_id=keeper)["id"]
    a.finish("done")
    assert "待投递的独立问题" not in str(invoke(b, "list_tasks"))
    assert submit(b, "reply_message", message_id=q).get("error")
    assert submit(b, "submit_result", task_id=archive)["state"] == "queued"
    b.finish("done")
    inquiry = start(paths, keeper)
    assert submit(inquiry, "reply_message", message_id=q)["state"] == "queued"
    inquiry.finish("done")
    lead_again = start(paths, lead)
    assert submit(lead_again, "submit_report").get("error")
    lead_again.finish("done")
    evidence = start(paths, reviewer)
    assert submit(evidence, "submit_result", task_id=review)["state"] == "queued"
    evidence.finish("done")
    final = start(paths, lead)
    assert submit(final, "submit_report")["state"] == "submitted"
    final.finish("done")
    assert claim(paths) is None


def test_supplements_leave_capacity_for_every_return(paths, team, monkeypatch):
    # Both an answer to a human decision and a result to the lead need a delivery.
    monkeypatch.setattr(rooms, "MAX_DELIVERIES", 5)
    _, _, _, lead, reviewer, _ = team
    brief = post(team)
    first = start(paths, lead)
    task = submit(first, "assign_task", member_id=reviewer)["id"]
    first.finish("done")
    review = start(paths, reviewer)
    question = submit(review, "request_decision", "要保留旧版吗？")["id"]
    review.finish("done")
    post(team, "follow_up", [lead], reply_to=brief.id, body="说明限制")
    with pytest.raises(Problem, match="额度"):
        post(team, "follow_up", [reviewer], reply_to=task)
    post(team, "decision", [reviewer], reply_to=question, body="不保留")
    lead_note = start(paths, lead)
    assert submit(lead_note, "submit_report").get("error")
    lead_note.finish("done")
    resume = start(paths, reviewer)
    assert submit(resume, "submit_result", task_id=task)["state"] == "queued"
    resume.finish("done")
    report = start(paths, lead)
    assert submit(report, "submit_report")["state"] == "submitted"
    report.finish("done")
    assert not claim(paths)


def test_follow_up_reaches_consultant_before_their_answer(paths, team):
    _, _, _, lead, reviewer, keeper = team
    post(team)
    first = start(paths, lead)
    task = submit(first, "assign_task", member_id=reviewer)["id"]
    first.finish("done")
    review = start(paths, reviewer)
    question = submit(review, "send_message", member_id=keeper)["id"]
    review.finish("done")
    archive = start(paths, keeper)
    post(team, "follow_up", [keeper], reply_to=question, body="请同时说明依据")
    assert submit(archive, "reply_message", message_id=question).get("error")
    archive.finish("done")
    second = start(paths, keeper)
    assert second.body == "请同时说明依据"
    assert submit(second, "reply_message", message_id=question)["state"] == "queued"
    assert submit(second, "request_decision").get("error")
    second.finish("done")
    review = start(paths, reviewer)
    assert submit(review, "submit_result", task_id=task)["state"] == "queued"
    assert submit(review, "send_message", member_id=keeper).get("error")
    review.finish("done")
    lead_again = start(paths, lead)
    assert submit(lead_again, "submit_report")["state"] == "submitted"
    lead_again.finish("done")
    assert not claim(paths)


def test_quotations_use_only_group_discussion_in_this_epoch(paths, team):
    _, _, _, lead, reviewer, _ = team
    task = post(team, body="委托内容不自动进群")
    job = start(paths, lead)
    job.finish("done", answer="委托答复不自动进群")
    for ref in ({"quote_turn": job.id}, {"quote_post": task.id}):
        for kind in ("message", "assign_task"):
            with pytest.raises(Problem):
                post(team, kind, [reviewer], **ref)
    post(team, "message", [lead])
    group = start(paths, lead)
    group.finish("done", answer="可以共享的群内意见")
    post(team, "brief", quote_turn=group.id)
    new = start(paths, lead)
    assert new.team["data"]["quote"] == "可以共享的群内意见"
    assert new.team["data"]["quote_author"] == "知远"
    assert "不自动进群" not in str(new.team)


def test_conversation_anchors_on_the_new_question_and_keeps_only_relevant_public_context(paths, team):
    path, _, _, lead, reviewer, keeper = team
    personal = service.create_chat(path, Chat(member_id=reviewer, title="单独核对"))
    service.send(path, personal["id"], Message(id=new_id(), revision=1, body="私聊草稿"))
    private = start(paths, reviewer)
    assert native.prompt(private, []).endswith("研究者的消息\n私聊草稿")
    private.finish("done", answer="私下看法")
    post(team, "brief", body="独立任务不共享")
    owner = start(paths, lead)
    assert "submit_report" in native.instructions(owner.member, owner.team)
    owner.finish("done", answer="委托进展不共享")

    post(team, "decision", [], body="比较复发率")
    question = "旧问题" + "一" * 600 + "首尾以外" + "二" * 600 + "但要保留未随访的人。"
    post(team, "message", [lead, reviewer], body=question)
    first = start(paths, lead)
    first.finish("done", answer="按人统计" + "三" * 1100 + "注意失访。")
    second = start(paths, reviewer)
    assert "按人统计" not in native.prompt(second, [])
    second.finish("done", answer="核对末次记录。")
    new = post(team, "message", [keeper], body="先换个问题，只改这句话的措辞。", quote_turn=second.id)
    next_job = start(paths, keeper)
    data = next_job.team["data"]["recent_group_excerpts"]
    assert [item["kind"] for item in data] == ["decision", "message", "answer", "answer"]
    assert [item["thread"] for item in data] == [1, 2, 2, 2]
    assert all(len(item["body"]) <= 960 for item in data)
    sent = native.prompt(next_job, [])
    assert all(s in sent for s in ("旧问题", "保留未随访", "注意失访", "本次引用的原文", "换题"))
    assert not any(
        s in sent
        for s in (
            "私下看法",
            "私聊草稿",
            "不共享",
            "首尾以外",
            "submit_report",
            "assign_task",
            "本轮工作背景",
            "授权材料清单",
            "created_at",
            new.id,
        )
    )
    assert sent.index("本次引用的原文") > sent.index("最近的公开讨论")
    assert sent.endswith("研究者的消息\n" + new.body)
    next_job.finish("done")


def test_explicit_quote_keeps_full_text_even_after_a_change_of_topic(paths, team):
    _, _, _, lead, reviewer, _ = team
    body = "用 A 组" + "很久以前的细节" * 200 + "作对照"
    cited = post(team, "note", [], body=body)
    for index in range(6):
        post(team, "note", [], body=f"更新 {index}")
    post(team, "message", [lead], body="这次只讲 B 组。")
    current = start(paths, lead)
    latest = native.prompt(current, [])
    assert "很久以前的细节" not in latest and "更新 0" not in latest
    assert "更新 5" in latest
    current.finish("done", answer="B 组有四人。")
    post(team, "message", [reviewer], body="再回头看这段。", quote_post=cited.id)
    follow = start(paths, reviewer)
    assert body in native.prompt(follow, [])
    follow.finish("done")


def test_undelivered_text_is_never_forwarded_in_recent_group_excerpts(paths, team):
    path, key, _, lead, reviewer, keeper = team
    post(team, "note", [], body="给后续发言者的公告")
    post(team, "message", [lead], body="未投递的草稿")
    post(team, "message", [reviewer], body="独立提问")
    cancelled = rooms.detail(path, key)["posts"][1]["deliveries"][0]
    service.action(path, cancelled["id"], "stop")
    job = start(paths, reviewer)
    assert "给后续发言者的公告" in str(job.team)
    assert "未投递的草稿" not in str(job.team)
    job.finish("done", answer="公开意见")
    post(team, "message", [keeper])
    next_job = start(paths, keeper)
    assert "公开意见" in str(next_job.team) and "独立提问" in str(next_job.team)
    assert "未投递的草稿" not in str(next_job.team)
    next_job.finish("done")


@pytest.mark.parametrize("restart", [False, True])
@pytest.mark.parametrize("resume_early", [False, True])
def test_pause_after_claim_preserves_exact_unsent_return(paths, team, restart, resume_early):
    path, key, _, lead, peer, _ = team
    post(team)
    first = start(paths, lead)
    task = submit(first, "assign_task", member_id=peer)["id"]
    first.finish("done")
    work = start(paths, peer)
    result = submit(work, "submit_result", "原始交回", task_id=task)["id"]
    work.finish("done")
    taken = claim(paths)
    assert taken.team["data"]["id"] == result
    rooms.change_stage(path, key, Stage(stage="paused", revision=1))
    assert taken.stopping() and not claim(paths)
    if resume_early:
        rooms.change_stage(path, key, Stage(stage="active", revision=2))
        assert not claim(paths)
    if restart:
        recover(paths)
    else:
        taken.finish("cancelled")
    recover(paths)
    if not resume_early:
        assert not claim(paths)
        rooms.change_stage(path, key, Stage(stage="active", revision=2))
    back = start(paths, lead)
    assert back.id == taken.id and back.native == first.native and back.ticket != taken.ticket
    assert back.body == "原始交回" and back.team["data"]["id"] == result
    with pytest.raises((InterruptedError, Problem)):
        taken.sending()
    assert submit(back, "submit_report")["state"] == "submitted"
    back.finish("done")
    assert not claim(paths)


@pytest.mark.parametrize("action", ["stop", "end", "revoke", "sent"])
def test_pause_does_not_reopen_cancelled_revoked_or_sent_work(paths, team, action):
    path, key, form, lead, *_ = team
    brief = post(team)
    job = start(paths, lead) if action == "sent" else claim(paths)
    rooms.change_stage(path, key, Stage(stage="paused", revision=1))
    if action == "stop":
        service.action(path, job.id, "stop")
    if action == "end":
        rooms.stop_commission(path, key, brief.id, 2)
    if action == "revoke":
        form.members[1].materials = []
        rooms.save(path, EditRoom(**form.model_dump(), revision=2), key)
    recover(paths)
    rooms.change_stage(path, key, Stage(stage="active", revision=3 if action == "revoke" else 2))
    assert not claim(paths)
    turn = rooms.detail(path, key)["posts"][0]["deliveries"][0]
    assert turn["status"] == ("unknown" if action == "sent" else "cancelled")


@pytest.mark.parametrize("consult", [True, False])
def test_failed_delegation_notifies_requester_once_and_releases_budget(paths, team, consult):
    path, key, _, lead, peer, keeper = team
    post(team)
    first = start(paths, lead)
    task = submit(first, "assign_task", member_id=peer)["id"]
    first.finish("done")
    work = start(paths, peer)
    failed = task
    if consult:
        failed = submit(work, "send_message", member_id=keeper)["id"]
        work.finish("done")
        work = start(paths, keeper)
    work.finish("failed", error="未完成 · 仅研究者可见的诊断")
    recover(paths)
    recover(paths)
    summary = service.overview(path)["rooms"][0]
    assert summary["issues"] == 1 and summary["active"] == 1
    again = start(paths, peer if consult else lead)
    data = again.team["data"]
    assert data["kind"] == "delivery_failure" and data["from"] == "Spur"
    assert data["in_reply_to"]["id"] == failed and data["failure"]["status"] == "failed"
    assert "仅研究者可见" not in str(data) + again.body
    tasks = invoke(again, "list_tasks")
    assert all(item["id"] != failed for item in tasks["pending"])
    assert tasks["failures"][0]["task_id"] == failed
    if consult:
        assert submit(again, "submit_result", task_id=task)["state"] == "queued"
        again.finish("done")
        again = start(paths, lead)
    assert submit(again, "submit_report", "说明本次限制")["state"] == "submitted"
    again.finish("done")
    assert not claim(paths)
    summary = service.overview(path)["rooms"][0]
    assert not summary["issues"] and not summary["pending"]
    assert len([p for p in rooms.detail(path, key)["posts"] if p["kind"] == "delivery_failure"]) == 1


def test_failure_after_formal_submission_keeps_the_real_return(paths, team):
    path, key, _, lead, peer, _ = team
    post(team)
    first = start(paths, lead)
    task = submit(first, "assign_task", member_id=peer)["id"]
    first.finish("done")
    work = start(paths, peer)
    submit(work, "submit_result", task_id=task)
    work.finish("failed")
    assert service.overview(path)["rooms"][0]["issues"] == 0
    back = start(paths, lead)
    assert back.team["data"]["kind"] == "submit_result"
    assert submit(back, "submit_report")["state"] == "submitted"
    back.finish("done")
    assert not claim(paths)
    assert len(rooms.detail(path, key)["posts"]) == 4


def test_direct_failure_and_unsubmitted_answer_need_human_attention(paths, team):
    path, _, _, _, peer, _ = team
    direct = post(team, "assign_task", [peer])
    start(paths, peer).finish("failed")
    assert not claim(paths) and service.overview(path)["rooms"][0]["issues"] == 1
    post(team, "follow_up", [peer], reply_to=direct.id)
    back = start(paths, peer)
    assert back.team["data"]["pending"][0]["status"] == "failed"
    back.finish("done", answer="只有口头答复")
    assert not claim(paths) and service.overview(path)["rooms"][0]["issues"] == 1
    post(team, "follow_up", [peer], reply_to=direct.id)
    back = start(paths, peer)
    assert submit(back, "submit_result", task_id=direct.id)["state"] == "submitted"
    back.finish("done")
    assert service.overview(path)["rooms"][0]["issues"] == 0


@pytest.mark.parametrize("restart", [False, True])
def test_never_resume_a_new_thread_before_its_first_send(paths, team, restart):
    path, key, _, lead, *_ = team
    goal = post(team)
    first = claim(paths)
    first.connected(new_id(), "isolated", "synthetic", "thread/start")
    if restart:
        recover(paths)
    else:
        rooms.change_stage(path, key, Stage(stage="paused", revision=1))
        first.finish("cancelled")
        rooms.change_stage(path, key, Stage(stage="active", revision=2))
    second = claim(paths)
    assert second.id == first.id and second.team["data"]["id"] == goal.id
    assert second.native is None and second.identity is None
    second.connected(new_id(), "isolated", "synthetic", "thread/start")
    second.sending()
    second.finish("done")
    post(team, "follow_up", [lead], reply_to=goal.id, revision=1 if restart else 3)
    back = start(paths, lead)
    assert back.native == second.native
    assert submit(back, "submit_report")["state"] == "submitted"
    back.finish("done")


def test_cancelling_an_unsent_follow_up_preserves_live_assignment(paths, team):
    path, key, _, lead, peer, _ = team
    post(team)
    first = start(paths, lead)
    task = submit(first, "assign_task", member_id=peer)["id"]
    first.finish("done")
    work = start(paths, peer)
    post(team, "follow_up", [peer], reply_to=task)
    extra = rooms.detail(path, key)["posts"][-1]["deliveries"][0]["id"]
    service.action(path, extra, "stop")
    assert not claim(paths)
    assert submit(work, "submit_result", task_id=task)["state"] == "queued"
    work.finish("done")
    back = start(paths, lead)
    assert not back.team["data"]["failures"]
    assert submit(back, "submit_report")["state"] == "submitted"
    back.finish("done")


@pytest.mark.parametrize("stage", ["cancelled", "failed", "closed"])
def test_upgrade_unblocks_old_peer_failures_without_sending_new_work(paths, team, stage):
    path, key, _, lead, peer, _ = team
    brief = post(team)
    first = start(paths, lead)
    task = submit(first, "assign_task", member_id=peer)["id"]
    first.finish("done")
    # v3 had no failure notice and no way to release this return reservation.
    with transaction(path) as db:
        db.execute("DROP TABLE task_failures")
        db.execute("PRAGMA user_version=3")
        db.execute(
            "UPDATE turns SET status=? WHERE id=(SELECT turn_id FROM room_deliveries WHERE post_id=?)",
            (stage, task),
        )
    init(path)
    init(path)
    recover(paths)
    assert not claim(paths)
    assert service.overview(path)["rooms"][0]["issues"] == 1
    failure = rooms.detail(path, key)["posts"][-1]["failure"]
    assert failure == {"task_id": task, "notice_id": None, "status": stage}
    post(team, "follow_up", [lead], reply_to=brief.id)
    back = start(paths, lead)
    assert not back.team["data"]["pending"]
    assert back.team["data"]["failures"][0]["task_id"] == task
    assert submit(back, "submit_report")["state"] == "submitted"
    back.finish("done")


def test_failure_during_consultation_return_releases_original_task(paths, team):
    _, _, _, lead, peer, keeper = team
    post(team)
    first = start(paths, lead)
    task = submit(first, "assign_task", member_id=peer)["id"]
    first.finish("done")
    work = start(paths, peer)
    question = submit(work, "send_message", member_id=keeper)["id"]
    work.finish("failed")
    other = start(paths, keeper)
    assert not claim(paths)
    assert submit(other, "reply_message", message_id=question)["state"] == "queued"
    other.finish("done")
    answer = start(paths, peer)
    answer.finish("failed")
    back = start(paths, lead)
    assert back.team["data"]["failure"]["task_id"] == task
    assert submit(back, "submit_report")["state"] == "submitted"
    back.finish("done")
    assert not claim(paths)


def test_upgrade_preserves_a_live_consultation_and_its_parent(paths, team):
    path, key, _, lead, peer, keeper = team
    post(team)
    first = start(paths, lead)
    task = submit(first, "assign_task", member_id=peer)["id"]
    first.finish("done")
    work = start(paths, peer)
    question = submit(work, "send_message", member_id=keeper)["id"]
    work.finish("failed")
    with transaction(path) as db:
        db.execute("PRAGMA user_version=3")
    init(path)
    assert not any(p.get("failure") for p in rooms.detail(path, key)["posts"])
    other = start(paths, keeper)
    assert submit(other, "reply_message", message_id=question)["state"] == "queued"
    other.finish("done")
    back = start(paths, peer)
    assert submit(back, "submit_result", task_id=task)["state"] == "queued"
    back.finish("done")
    final = start(paths, lead)
    assert submit(final, "submit_report")["state"] == "submitted"
    final.finish("done")
