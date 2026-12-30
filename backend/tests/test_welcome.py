from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from spur import api, design_case, resources, rooms, service, skill_home, starters, welcome
from spur.config import model_option
from spur.db import new_id, transaction
from spur.jobs import claim
from spur.models import Chat, Member, Message, Post, Skill, Stage, Work
from spur.worker import Worker

from .simulator import SimulatedConnections
from .test_api import BASE, HEADERS


def test_startup_and_opening_a_second_time_do_not_start_the_brief(paths):
    for initial in (True, False):
        app = api.create_app(paths, worker=Worker(paths, SimulatedConnections(paths)), defaults=True)
        with TestClient(app, base_url=BASE, headers=HEADERS) as client:
            state = client.get("/api/state").json()
            assert state["setup_required"] is initial
            if initial:
                assert not state["members"] and not state["rooms"] and not state["materials"]
                state = client.post("/api/setup").json()
                assert not state["setup_required"]
                assert [m["runtime"] for m in state["members"]] == ["codex", "agy", "codex"]
                assert [m["model"] for m in state["members"]] == [
                    "gpt-6.2-sol",
                    "gemini-4-hydrogen",
                    "gpt-6.2-sol",
                ]
            assert len(state["members"]) == 3 and len(state["rooms"]) == 1
            assert len(state["skills"]) == len(starters.STARTERS)
            general = {s["starter"] for s in state["skills"] if s["category"] == "general"}
            assert general == starters.GENERAL
            assert all(s["short_description"] for s in state["skills"])
            assert not state["chats"]
            key = client.get("/api/design-example").json()["room_id"]
            assert state["rooms"][0]["id"] == key
            assert rooms.detail(paths.database, key)["posts"] == []
            assert client.get("/api/reading-example").status_code == 404
            assert client.post("/api/reading-example", json={}).status_code == 404


@pytest.mark.parametrize("runtime", ["codex", "agy"])
def test_first_team_can_all_reply_with_only_one_nonstandard_model(paths, runtime):
    welcome.install(paths, skills_only=True)
    conn = SimulatedConnections(paths)
    other = "agy" if runtime == "codex" else "codex"
    conn.refresh(other)
    conn.checks[other].update(error="需要登录", state="login")
    conn.refresh(runtime)
    conn.checks[runtime].update(
        models=[model_option(runtime, "older", "Older"), model_option(runtime, "usable", "Usable")],
        suggested="usable",
        checking_tools=runtime == "codex",
        python=False,
    )
    # Browser retries and two tabs must not create two sets of roles or sources.
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: welcome.first_team(paths, conn.snapshot()), range(2)))
    state = service.overview(paths.database)
    assert len(state["members"]) == 3 and len(state["materials"]) == 6 and len(state["rooms"]) == 1
    group = rooms.detail(paths.database, state["rooms"][0]["id"])
    assert not group["posts"] and not state["chats"]
    for person in state["members"] + group["members"]:
        assert person["runtime"] == runtime and person["model"] == "usable"
        assert "run_python" not in person["tools"] and person["environment"] == "standard"

    for person in state["members"]:
        chat = service.create_chat(paths.database, Chat(member_id=person["id"]))
        service.send(paths.database, chat["id"], Message(id=new_id(), body="测试", revision=1))
        job = claim(paths)
        conn.validate(job)
        job.finish("cancelled")
    rooms.send(
        paths.database,
        group["id"],
        Post(
            id=new_id(),
            kind="message",
            revision=1,
            body="请各位核对",
            recipients=[p["id"] for p in state["members"]],
        ),
    )
    for _ in range(3):
        job = claim(paths)
        conn.validate(job)
        assert job.member["model"] == "usable"
        job.finish("cancelled")
    conn.refresh(other)
    welcome.first_team(paths, conn.snapshot())
    assert service.overview(paths.database)["members"] == state["members"]


def test_no_usable_model_keeps_setup_pending_then_rechecks_without_dispatch(paths):
    conn = SimulatedConnections(paths)
    app = api.create_app(paths, worker=Worker(paths, conn), defaults=True)
    with TestClient(app, base_url=BASE, headers=HEADERS) as client:
        conn.checks["codex"]["checking"] = True
        conn.checks["agy"]["models"] = []
        assert client.post("/api/setup", json={"model": "pretend"}).status_code == 409
        state = client.get("/api/state").json()
        assert state["setup_required"] and not state["rooms"] and not state["members"]
        assert client.post("/api/runtimes/agy/check").is_success
        ready = client.post("/api/setup").json()
        assert not ready["setup_required"] and {m["runtime"] for m in ready["members"]} == {"agy"}
        assert {m["model"] for m in ready["members"]} == {"gemini-4-hydrogen"}
        assert client.post("/api/runtimes/codex/check").is_success
        assert client.post("/api/setup").json()["members"] == ready["members"]
        with transaction(paths.database, write=False) as db:
            assert db.execute("SELECT count(*) FROM room_folders").fetchone()[0] == 1
            assert not db.execute("SELECT 1 FROM turns").fetchone()


def test_existing_user_skips_setup_even_while_offline(paths):
    person = service.save_member(
        paths.database, Member(name="Miles", role="我的设置", runtime="agy", model="saved")
    )
    chat = service.create_chat(paths.database, Chat(member_id=person["id"]))
    conn = SimulatedConnections(paths)
    app = api.create_app(paths, worker=Worker(paths, conn), defaults=True)
    with TestClient(app, base_url=BASE, headers=HEADERS) as client:
        for check in conn.checks.values():
            check.update(models=[], error="未连接", state="login")
        assert not client.get("/api/state").json()["setup_required"]
        saved = client.post("/api/setup").json()
        assert [m["model"] for m in saved["members"]] == ["saved"]
        assert saved["members"][0]["role"] == "我的设置"
        assert not saved["rooms"] and not saved["materials"]
        assert saved["chats"][0]["session_id"] == chat["session_id"]


def test_first_start_installs_reusable_versions_without_dispatch(paths):
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(
            lambda _: welcome.install(paths, runtime="codex", mixed=True, python=True), range(2)
        )
    key = first["room_id"]
    assert key == second["room_id"]
    assert first["added"] + second["added"] == len(starters.STARTERS)
    project = rooms.detail(paths.database, key)
    assert project["posts"] == [] and project["example_brief"]
    assert project["title"] == design_case.TITLE
    lead, review, data = project["members"]
    assert [p["name"] for p in project["members"]] == ["Miles", "Nora", "Zoe"]
    assert [p["runtime"] for p in project["members"]] == ["codex", "agy", "codex"]
    assert lead["can_ask"] and project["lead_id"] == lead["member_id"]
    assert len(lead["materials"]) == 2 and set(data["materials"]) != set(review["materials"])
    assert data["environment"] == "python" and all(m["terminal"] == "off" for m in project["members"])
    assert all(item["state"] == "same" for item in skill_home.scan(paths)["items"])
    with transaction(paths.database, write=False) as db:
        assert not db.execute("SELECT 1 FROM turns").fetchone()
        for participant in project["members"]:
            member = service.member(db, participant["member_id"])
            assert set(participant["skills"]) < set(member["skills"])
            role = welcome.TEAM[member["name"]]
            assert len(member["skills"]) == len(
                set(design_case.ASSIGNMENTS[member["name"]][1]) | set(role["personal"])
            )
            assert not any(tool.startswith("export_") for tool in member["tools"])
        assert all(resources.skill_snapshot(db, i)[1] for p in project["members"] for i in p["skills"])
        assert db.execute("SELECT count(*) FROM materials").fetchone()[0] == len(design_case.sources())
    file = paths.skills / "evidence-budget/scripts/audit.py"
    file.write_text("raise RuntimeError", encoding="utf-8")
    rooms.change_stage(paths.database, key, Stage(stage="archived", revision=1))
    assert welcome.install(paths) == {"room_id": key, "added": 0}
    assert file.read_text() == "raise RuntimeError"
    assert rooms.detail(paths.database, key)["stage"] == "archived"


def test_can_grant_additional_packs_without_dropping_default_methods():
    keys = [new_id() for _ in range(24)]
    assert Work(skills=keys).skills == sorted(keys)
    with pytest.raises(ValidationError):
        Work(skills=keys + [new_id()])
    with pytest.raises(ValidationError):
        Work(skills=keys[:-1] + [keys[0]])


def test_no_implicit_enrollment_or_execution_of_user_skill(paths):
    service.save_member(paths.database, Member(name="Miles", role="私有", model="m", runtime="agy"))
    name = starters.package("evidence").method.name
    private = resources.create_skill(paths.database, Skill(name=name, description="x", body="x"))
    user = paths.skills / "sample-coverage" / "SKILL.md"
    user.parent.mkdir(parents=True)
    user.write_text("do not touch", encoding="utf-8")
    assert welcome.install(paths)["room_id"] is None
    assert "starter" not in next(
        s for s in service.overview(paths.database)["skills"] if s["id"] == private["id"]
    )
    assert user.read_text() == "do not touch"
    key = welcome.install(paths, request_team=True, python=False, mixed=False, runtime="agy")["room_id"]
    project = rooms.detail(paths.database, key)
    assert project["members"][0]["name"] == "Owen"
    assert all(
        private["id"] not in p["skills"] and "run_python" not in p["tools"] for p in project["members"]
    )
    assert all(p["runtime"] == "agy" for p in project["members"])
    assert project["example_brief"] == design_case.BRIEF
    assert welcome.install(paths, request_team=True)["room_id"] == key


def test_existing_roster_previews_resolved_grants_and_returns_to_saved_example(paths):
    app = api.create_app(paths, worker=Worker(paths, SimulatedConnections(paths)))
    with TestClient(app, base_url=BASE, headers=HEADERS) as client:
        preview = client.get("/api/design-example").json()
        assert len(preview["members"]) == 3 and len(preview["sources"]) == 6
        assert not paths.skills.exists()
        assert not service.overview(paths.database)["members"]
        service.save_member(paths.database, Member(name="Miles", role="已有", model="m", runtime="agy"))
        stale = client.post("/api/design-example", json={"version": preview["version"]})
        assert stale.status_code == 409
        before = service.overview(paths.database)
        assert len(before["members"]) == 1 and not before["skills"] and not before["materials"]
        plan = client.get("/api/design-example").json()
        assert plan["members"][0]["name"] == "Owen"
        result = client.post("/api/design-example", json={"version": plan["version"]}).json()
        saved = rooms.detail(paths.database, result["room_id"])
        assert not saved["posts"] and saved["example_brief"] == plan["brief"]
        for actual, shown in zip(saved["members"], plan["members"], strict=True):
            assert actual["name"] == shown["name"]
            assert actual["runtime"] == shown["runtime"]
            assert sorted(actual["tools"]) == sorted(shown["tools"])
            assert len(actual["materials"]) == len(shown["files"])
        assert client.get("/api/design-example").json() == {"room_id": saved["id"]}
        assert client.post("/api/design-example", json={"version": plan["version"]}).json()["added"] == 0
        assert len(service.overview(paths.database)["members"]) == 4


def test_use_current_suggestion_only_for_untouched_original_design_draft(paths):
    key = welcome.install(paths)["room_id"]
    initial = rooms.detail(paths.database, key)
    question = next(q for q in initial["questions"] if q["prompt"] == design_case.BRIEF)
    old = "下次组会要决定，是否值得为联合衰老时钟做一轮验证。" + design_case.BRIEF.split("？", 1)[1]
    with transaction(paths.database) as db:
        db.execute("UPDATE example_projects SET brief=? WHERE room_id=?", (old, key))
        db.execute("UPDATE project_questions SET prompt=? WHERE id=?", (old, question["id"]))
    after = rooms.detail(paths.database, key)
    assert after["example_brief"] == design_case.BRIEF
    saved = next(q for q in after["questions"] if q["id"] == question["id"])
    assert saved["prompt"] == old and saved["suggested_prompt"] == design_case.BRIEF
    for custom, version in [(old + " 我自己核对。", 1), (old, 2)]:
        with transaction(paths.database) as db:
            db.execute(
                "UPDATE project_questions SET prompt=?,version=? WHERE id=?",
                (custom, version, question["id"]),
            )
        after = rooms.detail(paths.database, key)
        assert all("suggested_prompt" not in q for q in after["questions"])


def test_saved_starter_labels_do_not_change_skill_versions_or_user_edits(paths, monkeypatch):
    from spur import skill_packages

    current = starters.package("brief")
    original = current.method.name

    def prepare(title):
        files = dict(current.files)
        files["SKILL.md"] = files["SKILL.md"].replace(original.encode(), title.encode())
        return skill_packages.Package(current.slug, files, skill_packages.parse(files["SKILL.md"]))

    prior = prepare("原来的简报名称")
    monkeypatch.setitem(starters.PREVIOUS, prior.checksum, "brief")
    old = resources.create_skill(paths.database, prior.method, package=prior)
    catalog = service.overview(paths.database)["skills"]
    assert len(catalog) == 1
    display = catalog[0]
    assert display["starter"] == "brief" and display["category"] == "research"
    assert display["catalog_name"] == original and display["name"] == "原来的简报名称"
    assert display["sha256"] == prior.checksum and display["id"] == old["id"]
    with transaction(paths.database, write=False) as db:
        saved, files = resources.skill_snapshot(db, old["id"])
        assert saved["name"] == prior.method.name and files == prior.files
    user = prepare("我的简报")
    created = resources.create_skill(
        paths.database, user.method.model_copy(update={"previous": old["id"]}), package=user
    )
    item = next(s for s in service.overview(paths.database)["skills"] if s["id"] == created["id"])
    assert "starter" not in item and "catalog_name" not in item
