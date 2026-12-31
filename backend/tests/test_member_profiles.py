"""A profile can evolve without changing the scope of work already in progress."""

import pytest

from spur import rooms, service
from spur.db import Problem, init, new_id, transaction
from spur.jobs import claim
from spur.models import Access, Chat, EditMember, Message

from .test_teams import invoke, post, start, submit
from .test_teams import team as team


def edit(path, mid, **changes):
    with transaction(path, write=False) as db:
        current = service.member(db, mid)
    data = {k: current[k] for k in EditMember.model_fields}
    return EditMember(**{**data, "disabled": bool(current["disabled"]), **changes})


def change(path, mid, **changes):
    return service.save_member(path, edit(path, mid, **changes), mid)


@pytest.mark.parametrize(
    "fields", [{"name": "知远老师"}, {"role": "协调研究"}, {"instructions": "先核对单位"}]
)
def test_identity_keeps_lead_grants_other_queues_and_active_work(paths, team, fields):
    path, key, form, lead, reviewer, _ = team
    post(team)
    running = start(paths, lead)
    post(team, "assign_task", [reviewer])
    changed = change(path, lead, **fields)
    current = rooms.detail(path, key)
    assert current["lead_id"] == lead and current["epoch"] == 1
    assert current["members"][1]["materials"] == form.members[1].materials
    assert current["members"][1]["can_ask"] and not running.stopping()
    assert "members" in invoke(running, "list_members")
    assert current["revision"] == 2
    assert current["versions"][0]["settings"]["members"][0]["name"] == "知远"
    with pytest.raises(Problem):
        post(team)
    post(team, revision=2)
    other = start(paths, reviewer)
    assert other.materials == form.members[1].materials
    fresh = start(paths, lead)
    assert all(fresh.member[k] == v for k, v in fields.items())
    assert running.member["instructions"] == "只用获准资料"
    assert changed["id"] == lead
    assert "instructions" not in current["versions"][-1]["settings"]["members"][0]


def test_existing_commission_keeps_late_participant_and_original_signature(paths, team):
    path, key, _, lead, peer, _ = team
    post(team)
    first = start(paths, lead)
    change(path, peer, name="新署名", role="新职责", instructions="新方法", model="next")
    before = next(m for m in invoke(first, "list_members")["members"] if m["id"] == peer)
    assert before["name"] == "方差"
    task = submit(first, "assign_task", member_id=peer)["id"]
    first.finish("done")
    old = start(paths, peer)
    assert old.member["instructions"] == "只用获准资料" and old.member["name"] == "方差"
    assert old.team["data"]["my_duty"] == "负责方差"
    assert submit(old, "submit_result", task_id=task)["state"] == "queued"
    old.finish("done")
    back = start(paths, lead)
    assert back.team["data"]["from"] == "方差"
    back.finish("done")
    post(team, "assign_task", [peer], revision=2)
    fresh = claim(paths)
    assert fresh.member["name"] == "新署名" and fresh.member["model"] == "next"
    assert fresh.member["instructions"] == "新方法" and fresh.team["data"]["my_duty"] == "新职责"
    assert rooms.detail(path, key)["posts"][1]["deliveries"][0]["session"]["member"]["name"] == "方差"


def test_chat_and_public_turns_keep_their_own_profile_with_live_grants(paths, team):
    path, key, form, lead, *_ = team
    before = service.create_chat(path, Chat(member_id=lead))
    chat = before["id"]
    files = form.members[1].materials
    service.set_access(path, chat, Access(revision=1, materials=files))
    service.send(path, chat, Message(id=new_id(), revision=2, body="之前"))
    post(team, "message")
    change(path, lead, name="知新", instructions="新口径", color="sky")
    with pytest.raises(Problem):
        service.send(path, chat, Message(id=new_id(), revision=2, body="过期"))
    service.send(path, chat, Message(id=new_id(), revision=3, body="之后"))
    post(team, "message", revision=2)
    change(path, lead, name="又一版")
    for name, role in [("知远", "只用获准资料"), ("知新", "新口径")]:
        for public in (False, True):
            job = claim(paths)
            assert job.member["name"] == name and job.member["instructions"] == role
            assert job.materials == ([] if public else files)
            assert bool(job.team) == public
            assert job.member["terminal"] == ("off" if public else "write")
            job.connected(job.native or new_id(), "isolated", "synthetic", "start")
            job.sending()
            job.finish("done", answer=name)
    current = service.conversation(path, chat)
    assert current["materials"] == files and current["session_id"] == before["session_id"]
    assert current["member"]["name"] == "又一版"
    assert [t["author"]["name"] for t in current["turns"]] == ["知远", "知新"]
    history = rooms.detail(path, key)["posts"]
    assert [p["deliveries"][0]["session"]["member"]["name"] for p in history] == ["知远", "知新"]
    with transaction(path, write=False) as db:
        context = rooms.recent_context(db, rooms.room(db, key))
        assert [c["author"] for c in context if c["kind"] == "answer"] == ["知远", "知新"]


def test_upgrade_v26_keeps_pending_messages_and_existing_room_versions(paths, team):
    path, _, _, lead, peer, _ = team
    post(team)
    with transaction(path) as db:
        db.execute("DROP VIEW IF EXISTS turn_sessions")
        db.execute("DROP TABLE IF EXISTS turn_profiles")
        db.execute("DROP TABLE IF EXISTS member_profiles")
        db.execute("PRAGMA user_version=26")
    init(path)
    change(path, peer, instructions="新口径")
    first = start(paths, lead)
    assert "id" in submit(first, "assign_task", member_id=peer)
    assert start(paths, peer).member["instructions"] == "只用获准资料"
    with transaction(path, write=False) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_acp_uses_new_role_only_for_next_message_and_keeps_checked_file(paths, team):
    from spur import antigravity
    from spur.workspace import workspace

    path, _, _, _, peer, _ = team
    chat = service.create_chat(path, Chat(member_id=peer))["id"]
    service.send(path, chat, Message(id=new_id(), revision=1, body="原来的问题", native_tools=False))
    first = start(paths, peer)
    folder = workspace(paths, first.session)
    text = antigravity.prepare_role(first, folder)
    first.finish("done", answer="核对中")
    change(path, peer, instructions="核对代号 K18")
    service.send(path, chat, Message(id=new_id(), revision=2, body="继续", native_tools=False))
    next_job = claim(paths)
    assert not next_job.native and next_job.handoff == [{"body": "原来的问题", "answer": "核对中"}]
    assert "K18" in antigravity.prepare_role(next_job, folder)
    assert antigravity.prepare_role(first, folder) == text and "K18" not in text


def test_group_permissions_never_inherit_personal_tools_on_rename(paths, team):
    path, key, _, lead, *_ = team
    post(team, "message")
    start(paths, lead).finish("done", answer="初次")
    change(path, lead, name="组长")
    post(team, "message", revision=2)
    fresh = start(paths, lead)
    assert fresh.member["terminal"] == "off"
    assert fresh.member["name"] == "组长"
    assert fresh.tools == ["read_material"]
    fresh.finish("done", answer="新答复")
    assert service.overview(path)["rooms"][0]["preview"] == "组长 · 新答复"


def test_auto_discussion_freezes_profile_and_access_even_before_person_speaks(paths, team):
    from spur.models import EditRoom

    from .test_group_chat import speak, switch

    path, key, form, lead, peer, other = team
    switch(team, "auto")
    post(team, "message", [lead, peer, other], discussion_mode="auto")
    first = speak(paths, lead)
    change(path, other, name="小数同学", instructions="晚些才生效")
    form.members[2].revision = 2
    original = list(form.members[2].materials)
    form.members[2].materials.extend(form.members[1].materials)
    rooms.save(path, EditRoom(**form.model_dump(), revision=2), key)
    first.finish("done", answer="@小数 请核对")
    invited = speak(paths, other)
    assert invited.materials == original and invited.member["name"] == "小数"
    assert invited.member["instructions"] == "只用获准资料"


def test_approved_handoff_keeps_original_instructions_and_route(paths, team):
    from .test_goals import continue_form, offer, report

    path, key, _, lead, *_ = team
    _, ref, _ = report(paths, team)
    rooms.send(path, key, continue_form(offer(team, ref), report=True))
    change(path, lead, name="新名字", instructions="先读引文", model="updated")
    original = start(paths, lead)
    assert original.member["instructions"] == "只用获准资料"
    assert original.team["data"]["previous_work"]["report"]["body"] == "只有 47 对"
    current = submit(original, "submit_report", "版本已确认")["id"]
    original.finish("done")
    assert offer(team, current, revision=2)["restriction"]


def test_bio_is_personal_display_only_and_legacy_forms_do_not_erase_it(paths, team):
    from spur import native

    path, key, _, lead, *_ = team
    bio = "擅长统计、量表和公开文献 F014"
    chat = service.create_chat(path, Chat(member_id=lead))["id"]
    change(path, lead, bio=bio)
    assert service.conversation(path, chat)["revision"] == 1
    room = rooms.detail(path, key)
    assert room["revision"] == 1 and bio not in str(room)
    form = edit(path, lead, name="新署名").model_dump(exclude={"bio"})
    assert service.save_member(path, EditMember(**form), lead)["bio"] == bio
    service.send(path, chat, Message(id=new_id(), revision=2, body="核对"))
    job = claim(paths)
    assert bio not in native.instructions(job.member) and bio not in native.prompt(job, [])
    assert "bio" not in job.member
    assert change(path, lead, bio="")["bio"] == ""
