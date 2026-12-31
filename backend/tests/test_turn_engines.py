"""A model belongs to the next delivery, not a change of identity or grants."""

import pytest

from spur import materials, native, rooms, service
from spur.db import Problem, new_id
from spur.jobs import claim
from spur.models import Access, Chat, EditMember, Member, Message

from .test_teams import post
from .test_teams import team as team

FIRST = {"runtime": "codex", "model": "first", "effort": "medium"}
SECOND = {"runtime": "codex", "model": "second", "effort": "low"}
OTHER = {"runtime": "agy", "model": "third", "effort": "high"}


def finish(job, answer="A"):
    job.connected(job.native or new_id(), "test", job.member["model"], "test", job.requested_effort)
    job.sending()
    job.finish("done", answer=answer)
    return job.native


def test_direct_preference_is_independent_of_audited_history(paths, chat_id):
    from spur.db import transaction

    path = paths.database
    assert service.conversation(path, chat_id)["native_tools"] is True
    service.send(path, chat_id, Message(id=new_id(), body="first", revision=1, native_tools=False))
    finish(claim(paths), "previous reply")
    assert service.conversation(path, chat_id)["native_tools"] is False
    with transaction(path) as db:
        db.execute("UPDATE chats SET native_tools=1 WHERE id=?", (chat_id,))
    view = service.conversation(path, chat_id)
    assert view["native_tools"] is True and view["turns"][0]["native_tools"] is False
    service.send(path, chat_id, Message(id=new_id(), body="next", revision=1))
    job = claim(paths)
    assert job.native_tools and job.handoff == [{"body": "first", "answer": "previous reply"}]


def test_group_preference_is_independent_of_private_commissions(paths, team):
    path, room, _, lead, *_ = team
    assert rooms.detail(path, room)["native_tools"] is True
    post(team, "message", [lead], native_tools=False)
    post(team, "brief", native_tools=True)
    assert rooms.detail(path, room)["native_tools"] is False
    post(team, "message", [lead], native_tools=True)
    assert rooms.detail(path, room)["native_tools"] is True


def test_researcher_can_switch_a_followup_without_changing_the_commission(paths, team):
    _, _, _, lead, *_ = team
    root = post(team, "brief", engines={lead: FIRST}, native_tools=True)
    first = claim(paths)
    sid = finish(first)
    post(team, "follow_up", reply_to=root.id, engines={lead: SECOND})
    second = claim(paths)
    assert second.member["model"] == "second" and second.native == sid and second.native_tools
    finish(second)
    post(team, "follow_up", reply_to=root.id)
    assert claim(paths).member["model"] == "second"


def test_queued_switch_is_sticky_keeps_grants_and_retries_are_idempotent(paths, chat_id):
    path = paths.database
    source = materials.upload(path, "test.txt", b"sample")
    chat = service.set_access(path, chat_id, Access(revision=1, materials=[source["id"]]))

    def send(**kw):
        return service.send(path, chat_id, Message(revision=2, body="question", **kw))

    send(id=new_id(), engine=FIRST)
    job = claim(paths)
    key = new_id()
    send(id=key, engine=SECOND)
    send(id=key, engine=SECOND)
    with pytest.raises(Problem):
        send(id=key, engine=FIRST)
    send(id=new_id())
    assert job.member["model"] == "first" and job.requested_effort == "medium"
    sid = finish(job)
    for _ in range(2):
        job = claim(paths)
        assert job.member["model"] == "second" and job.requested_effort == "low"
        assert job.native == sid and job.materials == [source["id"]]
        finish(job)
    history = service.conversation(path, chat_id)
    assert history["engine"] == SECOND
    assert history["session_id"] == chat["session_id"] and history["member"]["model"] == "synthetic"
    assert [t["engine"]["model"] for t in history["turns"]] == ["first", "second", "second"]
    send(id=new_id(), engine=None)
    assert claim(paths).member["model"] == "synthetic"
    assert service.conversation(path, chat_id)["engine"] is None


def test_switch_provider_transfers_completed_context_only_until_revocation(paths, chat_id):
    path = paths.database
    version = materials.upload(path, "sample.txt", b"private")["id"]
    service.set_access(path, chat_id, Access(revision=1, materials=[version]))
    for route, rev in ((FIRST, 2), (OTHER, 2), (SECOND, 2), (OTHER, 3)):
        service.send(path, chat_id, Message(id=new_id(), revision=rev, body="continue", engine=route))
        job = claim(paths)
        assert job.native is None and job.identity is None
        assert ("only-this-session" in native.prompt(job, [])) == (rev == 2 and route != FIRST)
        finish(job, "only-this-session")
        if route == SECOND:
            service.set_access(path, chat_id, Access(revision=2, materials=[]))


def test_each_recipient_can_switch_without_interrupting_work_or_changing_the_team(paths, team):
    path, room, _, lead, peer, _ = team
    post(team)
    underway = claim(paths)
    msg = post(team, "message", [lead, peer], engines={lead: OTHER, peer: FIRST})
    rooms.send(path, room, msg)
    with pytest.raises(Problem):
        rooms.send(path, room, msg.model_copy(update={"engines": {}}))
    post(team, "message", [peer])
    assert not underway.stopping()
    finish(underway)
    for choice in (OTHER, FIRST, FIRST):
        job = claim(paths)
        assert job.member["model"] == choice["model"]
        finish(job)
    detail = rooms.detail(path, room)
    assert detail["epoch"] == 1 and detail["lead_id"] == lead
    assert detail["engines"] == {lead: OTHER, peer: FIRST}
    assert [t["engine"] for t in detail["posts"][1]["deliveries"]] == [OTHER, FIRST]
    assert detail["members"][0]["model"] == "synthetic"


def test_renewed_session_keeps_restricted_mode_without_handing_off_old_material(paths, chat_id):
    path = paths.database
    key = materials.upload(path, "private.txt", b"private")["id"]
    service.set_access(path, chat_id, Access(revision=1, materials=[key]))
    service.send(path, chat_id, Message(id=new_id(), body="restricted", revision=2, native_tools=False))
    finish(claim(paths))
    service.set_access(path, chat_id, Access(revision=2, materials=[]))
    detail = service.conversation(path, chat_id)
    assert not detail["native_tools"]
    service.send(path, chat_id, Message(id=new_id(), body="new", revision=3, native_tools=True))
    job = claim(paths)
    assert not job.handoff and not job.materials and not job.native
    assert service.conversation(path, chat_id)["native_tools"]


def test_changing_default_does_not_cancel_or_revoke_prior_queues(paths, team):
    path, key, form, lead, _, _ = team
    profile = next(m for m in service.overview(path)["members"] if m["id"] == lead)
    chat = service.create_chat(path, Chat(member_id=lead))["id"]
    source = form.members[1].materials
    service.set_access(path, chat, Access(revision=1, materials=source))
    service.send(path, chat, Message(id=new_id(), revision=2, body="first"))
    change = {k: profile[k] for k in Member.model_fields}
    change["model"] = "replacement"
    service.save_member(path, EditMember(**change, revision=1, disabled=False), lead)
    assert service.conversation(path, chat)["materials"] == source
    assert rooms.detail(path, key)["lead_id"] == lead
    with pytest.raises(Problem):
        service.set_access(path, chat, Access(revision=2, materials=[]))
    service.send(path, chat, Message(id=new_id(), revision=3, body="next"))
    first = claim(paths)
    assert first.member["model"] == "synthetic"
    finish(first)
    assert claim(paths).member["model"] == "replacement"
