"""Creating a team is a local, retryable action. Sending its brief remains separate."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from spur import example, resources, rooms, service
from spur.config import DEFAULT_MODELS
from spur.db import Problem, new_id, transaction
from spur.jobs import claim
from spur.models import Member, Post, Skill, Stage

from .test_api import make_client


def selection(plan, lead="codex", mixed=True):
    return example.Selection(version=plan["version"], lead=lead, mixed=mixed)


def test_preview_and_retry_do_not_queue_or_change_an_existing_project(paths):
    with make_client(paths) as client:
        plan = client.get("/api/example").json()
        for kind in ("skills", "members", "rooms", "materials", "chats"):
            assert not client.get("/api/state").json()[kind]
        form = selection(plan).model_dump()
        assert client.post("/api/example", json={**form, "tools": ["run_python"]}).status_code == 422
        created = client.post("/api/example", json=form).json()
        key = created["room_id"]
        room = client.get("/api/rooms/" + key).json()
        assert room["example_brief"] == plan["brief"] and not room["posts"]
        state = client.get("/api/state").json()
        assert len(state["skills"]) == len(state["members"]) == 3
        assert len(state["materials"]) == 6
        assert not state["chats"]
        files = {m["id"]: m["name"] for m in state["materials"]}
        assert room["lead_id"] == room["members"][0]["member_id"]
        for member, expected in zip(room["members"], plan["members"], strict=True):
            assert sorted(files[mid] for mid in member["materials"]) == sorted(expected["files"])
            assert member["tools"] == sorted(expected["tools"])
            assert member["runtime"] == (expected["runtime"] or "codex")
            assert member["model"] == DEFAULT_MODELS[member["runtime"]]
            assert member["terminal"] == "off" and "save_responses" not in member
            assert member["can_ask"] == (member["member_id"] == room["lead_id"])
        rooms.change_stage(paths.database, key, Stage(stage="archived", revision=1))
        assert client.get("/api/example").json() == created
        assert client.post("/api/example", json=form).json() == created
        old = client.get("/api/rooms/" + key).json()
        assert old["stage"] == "archived" and old["example_brief"] is None
        with transaction(paths.database, write=False) as db:
            assert db.execute("SELECT count(*) FROM turns").fetchone()[0] == 0


def test_stale_plan_conflicts_and_concurrent_create(paths):
    db = paths.database
    first = example.preview(db)
    name = first["members"][0]["name"]
    original = service.save_member(db, Member(name=name, role="已有", runtime="agy", model="other"))
    existing = resources.create_skill(db, Skill(**first["members"][1]["skill"]))
    with pytest.raises(Problem, match="重新预览"):
        example.create(db, selection(first))
    assert not service.overview(db)["materials"]
    plan = example.preview(db)
    assert plan["members"][0]["name"] != name
    assert plan["members"][1]["skill"]["name"] != existing["name"]
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: example.create(db, selection(plan, "agy", False)), range(2))
    assert a == b
    overview = service.overview(db)
    assert original in overview["members"] and len(overview["members"]) == 4
    assert existing in overview["skills"] and len(overview["skills"]) == 4
    room = rooms.detail(db, a["room_id"])
    assert all(p["runtime"] == "agy" for p in room["members"])
    assert all(original["id"] != p["member_id"] for p in room["members"])
    rooms.send(
        db,
        room["id"],
        Post(
            native_tools=False,
            id=new_id(),
            kind="brief",
            revision=1,
            recipients=[room["lead_id"]],
            body=plan["brief"],
        ),
    )
    job = claim(paths)
    assert job.member["id"] == room["lead_id"]
    assert not job.materials and "convene" in job.tools
    assert rooms.detail(db, room["id"])["example_brief"] is None


def test_failed_create_rolls_back_everything(paths, monkeypatch):
    db = paths.database

    def stop(*args):
        raise Problem("模拟保存失败")

    monkeypatch.setattr(rooms, "save", stop)
    with pytest.raises(Problem, match="模拟保存失败"):
        example.create(db, selection(example.preview(db)))
    after = service.overview(db)
    assert not any(after[key] for key in ("members", "skills", "materials", "rooms"))
