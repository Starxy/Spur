"""Personal defaults, direct messages and project authorizations have separate lifetimes."""

import pytest

from spur import rooms, service
from spur.db import Problem, new_id, transaction
from spur.jobs import claim
from spur.models import Access, Chat, EditRoom, Message, Post

from .test_member_profiles import change, edit
from .test_teams import invoke, submit
from .test_work import lab as lab
from .test_work import skill, start


def send(path, key, who, text="核对", *, revision=1, kind="assign_task"):
    form = Post(
        id=new_id(), revision=revision, recipients=[who], body=text, kind=kind, native_tools=False
    )
    return rooms.send(path, key, form)["id"]


def test_new_capabilities_do_not_expand_room_or_interrupt_chat_or_pending_turns(paths, lab):
    key, form, lead, writer, *_ = lab
    path = paths.database
    extra = skill(path, name="新方法")["id"]
    chat = service.create_chat(path, Chat(member_id=lead))["id"]
    source = form.members[1].materials
    session = service.set_access(path, chat, Access(revision=1, materials=source))["session_id"]
    service.send(path, chat, Message(id=new_id(), revision=2, body="第一轮", native_tools=False))
    running = start(paths, lead)
    service.send(path, chat, Message(id=new_id(), revision=2, body="第二轮", native_tools=False))
    change(path, lead, skills=[extra], tools=["search_material", "request_review"])
    assert not running.stopping() and not invoke(running, "read_material", id=source[0]).get("error")
    assert invoke(running, "read_skill", id=extra).get("error")
    assert not invoke(running, "read_material", id=source[0]).get("error")
    running.finish("done")
    current = service.conversation(path, chat)
    assert current["materials"] == source and current["session_id"] == session
    service.send(
        path, chat, Message(id=new_id(), revision=current["revision"], body="新版", native_tools=False)
    )
    old = start(paths, lead)
    assert old.member["skills"] == [] and "search_material" not in old.tools
    old.finish("done")
    new = start(paths, lead)
    assert invoke(new, "read_skill", id=extra)["version"] == 1 and "search_material" in new.tools
    assert "request_review" not in new.tools
    new.finish("done")
    room = rooms.detail(path, key)
    assert room["members"][0]["skills"] == [] and room["members"][0]["tools"] == ["request_review"]
    assert room["lead_id"] == lead and room["epoch"] == 1
    send(path, key, lead, revision=room["revision"], kind="brief")
    commission = start(paths, lead)
    assert "read_skill" not in commission.tools and "search_material" not in commission.tools
    assert "id" in submit(commission, "assign_task", member_id=writer)


def test_withdrawing_tool_keeps_unrelated_rooms_duties_grants_and_work(paths, lab):
    key, form, lead, writer, reviewer, _ = lab
    path = paths.database
    other = form.model_copy(deep=True)
    other.members[1].tools.remove("search_material")
    other_key = rooms.save(path, other)["id"]
    affected = send(path, key, writer)
    running = start(paths, writer)
    send(path, key, reviewer)
    send(path, other_key, writer)
    change(path, writer, tools=other.members[1].tools)
    assert running.stopping()
    with pytest.raises(Problem):
        invoke(running, "read_material", id=form.members[1].materials[0])
    current = rooms.detail(path, key)
    assert current["lead_id"] == lead and current["epoch"] == 1
    person = current["members"][1]
    assert (
        person["materials"] == form.members[1].materials and person["skills"] == form.members[1].skills
    )
    assert person["environment"] == "python" and person["tools"] == other.members[1].tools
    with transaction(path, write=False) as db:
        assert rooms.terminal(db, affected)
        assert not db.execute(
            "SELECT 1 FROM grants g JOIN room_channels c USING (chat_id) WHERE c.scope=?", (affected,)
        ).fetchone()
    running.finish("cancelled")
    assert start(paths, reviewer)
    assert start(paths, writer).materials == form.members[1].materials
    send(path, key, writer, revision=current["revision"])
    fresh = start(paths, writer)
    assert "search_material" not in fresh.tools and "run_python" in fresh.tools


def test_removing_lead_review_tool_does_not_remove_lead_or_revoke_direct_material(paths, lab):
    key, form, lead, *_ = lab
    path = paths.database
    chat = service.create_chat(path, Chat(member_id=lead))["id"]
    direct = service.set_access(path, chat, Access(revision=1, materials=form.members[1].materials))
    service.send(path, chat, Message(id=new_id(), revision=2, body="另一项工作", native_tools=False))
    send(path, key, lead, kind="brief")
    change(path, lead, tools=[])
    info = rooms.detail(path, key)
    assert info["lead_id"] == lead and not info["members"][0]["tools"]
    assert info["posts"][0]["deliveries"][0]["status"] == "cancelled"
    current = service.conversation(path, chat)
    assert (
        current["session_id"] == direct["session_id"]
        and current["materials"] == form.members[1].materials
    )
    assert start(paths, lead)
    assert not claim(paths)


def test_project_expansion_only_applies_to_new_commissions_including_late_tasks(paths, lab):
    _, form, lead, writer, *_ = lab
    path = paths.database
    narrow = form.model_copy(deep=True)
    narrow.members[1].tools.remove("search_material")
    narrow.members[1].skills.clear()
    narrow.members[1].materials.clear()
    key = rooms.save(path, narrow)["id"]
    send(path, key, lead, kind="brief")
    first = start(paths, lead)
    saved = rooms.save(path, EditRoom(**form.model_dump(), revision=1), key)
    assert not first.stopping() and saved["epoch"] == 1
    original = next(m for m in invoke(first, "list_members")["members"] if m["id"] == writer)
    assert not original["skills"] and "search_material" not in original["tools"]
    assert "id" in submit(first, "assign_task", member_id=writer)
    first.finish("done")
    delegated = start(paths, writer)
    assert not delegated.materials and not delegated.skills and "search_material" not in delegated.tools
    send(path, key, writer, revision=2)
    fresh = start(paths, writer)
    assert fresh.materials and fresh.skills and "search_material" in fresh.tools


def test_revoke_material_or_disable_stops_dependent_work_and_keeps_separate_assignment(paths, lab):
    key, form, lead, writer, reviewer, _ = lab
    path = paths.database
    send(path, key, writer)
    running = start(paths, writer)
    independent = send(path, key, reviewer)
    send(path, key, writer, kind="message")
    send(path, key, lead, kind="brief")
    updated = EditRoom(**form.model_dump(), revision=1)
    updated.members[1].materials.clear()
    rooms.save(path, updated, key)
    assert running.stopping()
    running.finish("cancelled")
    protected = start(paths, reviewer)
    assert protected.team["data"]["id"] == independent
    assert not claim(paths)
    change(path, lead, disabled=True)
    assert not protected.stopping()
    assert "id" in submit(protected, "submit_result", task_id=independent)
    protected.finish("done")
    current = rooms.detail(path, key)
    assert current["epoch"] == 3 and not current["lead_id"]
    assert all(p["member_id"] != lead for p in current["members"])
    assert all(not m["can_ask"] for m in current["members"])
    change(path, lead, disabled=False)
    assert lead not in service.overview(path)["rooms"][0]["member_ids"]


def test_preview_rolls_back_and_stale_confirmation_cannot_stop_new_work(paths, lab):
    from .test_api import make_client

    key, _, lead, writer, reviewer, _ = lab
    path = paths.database
    url = f"/api/members/{writer}"
    body = edit(path, writer, tools=["write_output", "run_python"]).model_dump()
    root = send(path, key, writer, "核对初次数据")
    other = send(path, key, reviewer, "独立复查")
    api = make_client(paths)
    preview = api.post(url + "/impact", json=body).json()
    assert [item["root_id"] for item in preview["work"]] == [root]
    assert preview["rooms"][0]["members"][0]["tools"] == ["search_material"]
    assert rooms.detail(path, key)["revision"] == 1
    assert all(p["deliveries"][0]["status"] == "queued" for p in rooms.detail(path, key)["posts"])
    send(path, key, writer, "后来加入的工作")
    reject = api.put(url + "?impact=" + preview["token"], json=body)
    assert reject.status_code == 409 and "影响" in reject.text
    assert rooms.detail(path, key)["revision"] == 1
    confirmed = api.post(url + "/impact", json=body).json()
    assert len(confirmed["work"]) == 2 and "独立复查" not in str(confirmed)
    assert api.put(url + "?impact=" + confirmed["token"], json=body).status_code == 200
    assert start(paths, reviewer).team["data"]["id"] == other
    assert not claim(paths)
    assert rooms.detail(path, key)["lead_id"] == lead


def test_disabled_preview_includes_owned_tasks_decisions_and_lead_without_other_direct_tasks(paths, lab):
    from spur import agenda

    from .test_api import make_client

    key, _, lead, _, reviewer, _ = lab
    path = paths.database
    task = agenda.Question(id=new_id(), revision=1, version=0, title="整理检索结果", owner_id=lead)
    agenda.save(path, key, task)
    send(path, key, lead, kind="brief")
    first = start(paths, lead)
    submit(first, "request_decision", "需要哪一批材料？")
    first.finish("done")
    send(path, key, reviewer, "他人独立任务")
    body = edit(path, lead, disabled=True).model_dump()
    preview = make_client(paths).post(f"/api/members/{lead}/impact", json=body).json()
    assert preview["rooms"][0]["lead"] and preview["rooms"][0]["id"] == key
    assert preview["tasks"][0]["title"] == task.title and preview["tasks"][0]["id"] == task.id
    assert preview["work"][0]["status"] == "decision" and "他人独立任务" not in str(preview)
    assert rooms.detail(path, key)["lead_id"] == lead


def test_room_preview_is_specific_and_does_not_consume_a_revision(paths, lab):
    from .test_api import make_client

    key, form, _, writer, reviewer, _ = lab
    path = paths.database
    send(path, key, writer, "将受影响")
    send(path, key, reviewer, "另一份工作")
    form.members[1].materials.clear()
    api = make_client(paths)
    url = f"/api/rooms/{key}"
    body = EditRoom(**form.model_dump(), revision=1).model_dump()
    preview = api.post(url + "/impact", json=body).json()
    assert [row["title"] for row in preview["work"]] == ["将受影响"]
    assert len(preview["rooms"][0]["members"][0]["materials"]) == 1
    assert rooms.detail(path, key)["epoch"] == 1
    assert api.put(url + "?impact=" + preview["token"], json=body).status_code == 200
    assert start(paths, reviewer)


def test_direct_revocation_invalidates_ticket_and_retry_but_retains_material_grants(paths, lab):
    _, form, _, writer, *_ = lab
    path = paths.database
    chat = service.create_chat(path, Chat(member_id=writer))
    files = form.members[1].materials
    service.set_access(path, chat["id"], Access(revision=1, materials=files))
    for question in ("进行中", "下一轮"):
        service.send(
            path, chat["id"], Message(id=new_id(), revision=2, body=question, native_tools=False)
        )
    work = start(paths, writer)
    change(path, writer, terminal="off", environment="standard", tools=["search_material"])
    assert work.stopping()
    with pytest.raises(Problem):
        invoke(work, "read_material", id=files[0])
    current = service.conversation(path, chat["id"])
    assert current["session_id"] != work.session and current["materials"] == files
    assert current["turns"][1]["status"] == "cancelled"
    assert current["direct"]["tools"] == ["search_material"] and current["direct"]["terminal"] == "off"
    work.finish("cancelled")
    service.send(path, chat["id"], Message(id=new_id(), revision=3, body="收窄后", native_tools=False))
    fresh = start(paths, writer)
    assert fresh.materials == files and "run_python" not in fresh.tools and not fresh.handoff
    assert invoke(fresh, "read_material", id=files[0])["text"]


def test_new_group_attachment_only_reaches_later_messages(paths, lab):
    key, form, lead, *_ = lab
    path = paths.database
    send(path, key, lead, kind="message")
    form.members[0].materials = form.members[1].materials
    saved = rooms.save(path, EditRoom(**form.model_dump(), revision=1), key)
    assert saved["epoch"] == 1
    send(path, key, lead, kind="message", revision=2)
    original = start(paths, lead)
    assert not original.materials
    assert invoke(original, "read_material", id=form.members[0].materials[0]).get("error")
    original.finish("done")
    fresh = start(paths, lead)
    assert fresh.materials == form.members[0].materials and fresh.session == original.session


def test_direct_revocation_checks_the_list_seen_by_the_researcher(paths, lab):
    _, form, lead, *_ = lab
    path = paths.database
    chat = service.create_chat(path, Chat(member_id=lead))["id"]
    files = form.members[1].materials
    old = service.set_access(path, chat, Access(revision=1, materials=files))

    def verify(reviewed):
        return service.set_access(path, chat, Access(revision=2, materials=[], reviewed_turns=reviewed))

    first, later = new_id(), new_id()
    service.send(path, chat, Message(id=first, revision=2, body="等候处理"))
    with pytest.raises(Problem, match="受影响的消息已变化"):
        verify({})
    job = claim(paths)
    with pytest.raises(Problem, match="受影响的消息已变化"):
        verify({first: "queued"})
    service.send(path, chat, Message(id=later, revision=2, body="新消息"))
    with pytest.raises(Problem, match="受影响的消息已变化"):
        verify({first: "preparing"})
    before = service.conversation(path, chat)
    assert before["materials"] == files and before["session_id"] == old["session_id"]
    assert not job.stopping()
    changed = verify({first: "preparing", later: "queued"})
    assert job.stopping() and changed["session_id"] != old["session_id"]
    after = service.conversation(path, chat)
    assert not after["materials"]
    assert [t["status"] for t in after["turns"]] == ["stopping", "cancelled"]
