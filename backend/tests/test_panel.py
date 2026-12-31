"""Independent project discussions use immutable packets and a real synthesis barrier."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from spur import agenda, materials, native, room_folders, rooms, service, skill_home, welcome
from spur.db import Problem, new_id, transaction
from spur.jobs import claim, recover
from spur.models import DiscussionMode, EditRoom, Participant, Post, Room, Stage

from .simulator import SimulatedConnections
from .test_teams import invoke


@pytest.fixture
def panel(paths):
    welcome.install(paths)
    checks = SimulatedConnections(paths)
    for name in ("codex", "agy"):
        checks.refresh(name)
    welcome.first_team(paths, checks.snapshot())
    state = service.overview(paths.database)
    packet = materials.upload(paths.database, "背景.md", b"shared")["id"]
    private = materials.upload(paths.database, "私人.md", b"secret")["id"]
    people = [
        Participant(
            member_id=m["id"],
            revision=m["revision"],
            skills=m["skills"],
            tools=m["tools"],
            materials=[packet] if i else [packet, private],
            library=[] if not i else [private],
        )
        for i, m in enumerate(state["members"])
    ]
    lead = people[0].member_id
    config = Room(kind="project", title="甲", goal="原目标", members=people, lead_id=lead)
    key = room_folders.create(paths, config)["id"]
    task = agenda.save(
        paths.database, key, agenda.Question(id=new_id(), revision=1, version=0, title="想法")
    )
    message = Post(
        id=new_id(),
        revision=1,
        kind="message",
        body="哪个解释更好？",
        panel=True,
        topic_id=task["id"],
        recipients=[p.member_id for p in people],
    )
    return key, message, config, packet, private


def run(job):
    job.connected(job.native or new_id(), "fake", job.member["model"], "start", "high")
    job.sending()
    job.accepted(new_id())
    return job


def test_fresh_readers_one_packet_and_barrier_before_synthesis(paths, panel):
    key, message, config, packet, private = panel
    db = paths.database
    original = message.model_copy(
        update={
            "id": new_id(),
            "panel": False,
            "body": "EARLIER",
            "recipients": message.recipients[1:2],
            "native_tools": False,
        }
    )
    rooms.send(db, key, original)
    earlier = run(claim(paths))
    earlier.finish("done", answer="PRIOR")
    with ThreadPoolExecutor(max_workers=2) as pool:
        x, y = pool.map(lambda _: rooms.send(db, key, message), range(2))
    assert x == y
    room = rooms.detail(db, key)
    current = room["posts"][-1]
    assert current["panel_lead"] == config.lead_id and len(current["deliveries"]) == 4
    assert current["topic_id"] == original.topic_id
    first = run(claim(paths))
    assert first.session != earlier.session and first.team["data"]["project_task"] == "想法"
    assert invoke(first, "read_material", id=packet)["text"] == "shared"
    assert "error" in invoke(first, "read_material", id=private)
    assert "error" in invoke(first, "list_room_files")
    first.finish("done", answer="R1独立意见")
    with ThreadPoolExecutor(max_workers=3) as pool:
        rest = [j for j in pool.map(lambda _: claim(paths), range(3)) if j]
    assert len(rest) == 2
    for j in [first, *rest]:
        assert not j.native_tools and not j.directory and not j.servers and j.materials == [packet]
        assert set(j.tools) == {"read_skill", "read_material", "search_material"}
        assert j.team["data"]["panel_role"] == "reviewer"
        assert "opinions" not in j.team["data"] and "addressed" not in j.team["data"]
        assert not any(x in native.prompt(j, []) for x in ("PRIOR", "EARLIER", "R1独立意见", private))
        assert j.member["id"] != config.lead_id
    run(rest[0]).finish("done", answer="R2")
    assert not claim(paths)
    run(rest[1]).finish("done", answer="R3")
    chair = run(claim(paths))
    assert chair.member["id"] == config.lead_id
    assert chair.materials == [packet] and not chair.native_tools and not chair.directory
    assert chair.team["data"]["panel_role"] == "chair"
    assert {r["body"] for r in chair.team["data"]["opinions"]} == {"R1独立意见", "R2", "R3"}
    assert len({j.session for j in [first, *rest, chair]}) == 4
    assert "PRIOR" not in native.prompt(chair, [])
    chair.finish("done", answer="综合")
    rooms.send(db, key, message)
    assert not claim(paths)
    deliveries = rooms.detail(db, key)["posts"][-1]["deliveries"]
    roles = [t["attempts"][0]["scope"]["panel_role"] for t in deliveries]
    assert roles == ["reviewer"] * 3 + ["chair"]
    assert deliveries[-1]["attempts"][0]["scope"]["opinions"] == [
        {"turn_id": t["id"], "sha256": materials.digest(t["answer"].encode())} for t in deliveries[:-1]
    ]
    rooms.send(db, key, original.model_copy(update={"id": new_id()}))
    after = claim(paths)
    assert after.session == earlier.session
    assert "综合" in native.prompt(after, [])


def test_withdrawal_does_not_forward_partial_opinions_and_recovery_never_resends(paths, panel):
    key, message, config, *_ = panel
    db = paths.database
    rooms.send(db, key, message)
    a, b, c = [claim(paths) for _ in range(3)]
    run(a).finish("failed", answer="partial-failure")
    b.finish("blocked", error="retry later")
    run(c)
    recover(paths)
    assert not claim(paths)
    service.action(db, c.id, "close")
    assert not claim(paths)
    service.action(db, b.id, "retry")
    retry = run(claim(paths))
    assert retry.id == b.id
    retry.finish("done", answer="complete")
    chair = claim(paths)
    assert chair.member["id"] == config.lead_id
    assert [r["body"] for r in chair.team["data"]["opinions"]] == [None, "complete", None]
    assert "partial-failure" not in native.prompt(chair, [])
    chair.finish("cancelled")


def test_review_cannot_be_silently_replaced_or_widened(paths, panel):
    key, message, _, *_ = panel
    for changes in (
        {"discussion_mode": "auto"},
        {"native_tools": True},
        {"quote_turn": new_id()},
        {"quote_post": new_id()},
        {"kind": "brief"},
        {"recipients": message.recipients[:2]},
        {"recipients": [new_id() for _ in range(6)]},
    ):
        with pytest.raises(ValidationError):
            Post(**{**message.model_dump(), **changes})
    with pytest.raises(Problem, match="负责人"):
        rooms.send(
            paths.database, key, message.model_copy(update={"recipients": message.recipients[1:]})
        )
    rooms.send(paths.database, key, message)
    with pytest.raises(Problem, match="操作编号"):
        rooms.send(paths.database, key, message.model_copy(update={"panel": False}))


def test_panel_stops_active_discussion_without_inheriting_or_changing_its_mode(paths, panel):
    key, message, config, *_ = panel
    db = paths.database
    mode = DiscussionMode(revision=1, mode="auto", topic_id=message.topic_id)
    rooms.set_discussion_mode(db, key, mode)
    discussion = Post(
        id=new_id(),
        revision=1,
        kind="message",
        body="先讨论",
        topic_id=message.topic_id,
        recipients=message.recipients,
        discussion_mode="auto",
        native_tools=True,
    )
    rooms.send(db, key, discussion)
    first = run(claim(paths))
    first.finish("done", answer="仅供普通讨论参考")
    rooms.send(db, key, message)
    previous, review = rooms.detail(db, key)["posts"]
    assert previous["stopped_at"] and previous["deliveries"][-1]["status"] == "cancelled"
    assert review["panel_lead"] == config.lead_id and review["discussion_mode"] == "named"
    for role in ["reviewer"] * 3 + ["chair"]:
        job = run(claim(paths))
        assert job.team["data"]["panel_role"] == role
        assert "group_discussion" not in job.team["data"] and not job.native_tools
        assert "仅供普通讨论参考" not in native.prompt(job, [])
        job.finish("done", answer="独立答复")
    assert not claim(paths)
    rooms.send(db, key, discussion.model_copy(update={"id": new_id(), "native_tools": None}))
    resumed = claim(paths)
    assert resumed.team["data"]["group_discussion"]["opening"] and resumed.native_tools
    assert resumed.session == first.session and "panel_role" not in resumed.team["data"]
    rooms.send(db, key, message)
    assert not rooms.detail(db, key)["posts"][-1]["stopped_at"]


def test_scoped_panel_freezes_goal_and_abandons_stale_assignments(paths, panel):
    key, message, config, *_ = panel
    db = paths.database
    rooms.send(db, key, message)
    edited = EditRoom(**{**config.model_dump(), "goal": "修改后的目标"}, revision=1)
    rooms.save(db, edited, key)
    reviewer = claim(paths)
    assert reviewer.team["data"]["goal"] == "原目标"
    run(reviewer).finish("done", answer="one")
    rooms.change_stage(db, key, Stage(revision=2, stage="paused"))
    assert not claim(paths)
    rooms.change_stage(db, key, Stage(revision=3, stage="active"))
    edited.revision = 4
    edited.members[1].materials = []
    rooms.save(db, edited, key)
    assert not claim(paths)
    assert [t["status"] for t in rooms.detail(db, key)["posts"][0]["deliveries"]] == [
        "done",
        "cancelled",
        "cancelled",
        "cancelled",
    ]
    with transaction(db, write=False) as conn:
        assert not conn.execute("SELECT * FROM grants").fetchall()


@pytest.mark.parametrize("shared_count", [0, 2])
def test_panel_uses_only_explicit_common_files_even_across_multiple_grants(paths, panel, shared_count):
    key, message, config, packet, private = panel
    db = paths.database
    extra = materials.upload(db, "补充.md", b"extra")["id"]
    expected = sorted([packet, extra][:shared_count])
    edited = EditRoom(**config.model_dump(), revision=1)
    for participant in edited.members:
        participant.materials = list(expected)
        participant.skills = []
    edited.members[0].materials.append(private)
    rooms.save(db, edited, key)
    message.revision = 2
    message.topic_id = None
    rooms.send(db, key, message)
    for _ in range(4):
        job = run(claim(paths))
        assert sorted(job.materials) == expected and not job.member["library"]
        assert set(job.tools) == {"read_material", "search_material"}
        assert "error" in invoke(job, "read_material", id=private)
        assert "error" in invoke(job, "search_library", terms=["secret"])
        job.finish("done", answer="建议")


def test_templates_do_not_replace_modified_methods(paths, panel):
    state = service.overview(paths.database)
    saved = next(s for s in state["skills"] if s["starter"] == "frame")
    entry = paths.skills / saved["slug"] / "SKILL.md"
    entry.write_text(entry.read_text("utf-8") + "\n本地自编方法", "utf-8")
    preview = skill_home.review(paths, saved["slug"])
    skill_home.review(paths, saved["slug"], checksum=preview["sha256"], previous=saved["id"], save=True)
    catalog = service.overview(paths.database)["skills"]
    assert saved["id"] not in {k for t in welcome.role_templates(catalog) for k in t["skills"]}
