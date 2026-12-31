from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from spur import api, resources, service, skill_home, starters, welcome
from spur.config import model_option
from spur.db import new_id, transaction
from spur.jobs import claim
from spur.models import Chat, Member, Message, Skill, Work
from spur.worker import Worker

from .simulator import SimulatedConnections
from .test_api import BASE, HEADERS


def test_startup_and_reopening_have_no_sample_data(paths):
    for initial in (True, False):
        app = api.create_app(paths, worker=Worker(paths, SimulatedConnections(paths)), defaults=True)
        with TestClient(app, base_url=BASE, headers=HEADERS) as client:
            state = client.get("/api/state").json()
            assert state["setup_required"] is initial
            if initial:
                assert not state["members"] and not state["rooms"] and not state["materials"]
                state = client.post("/api/setup").json()
                assert not state["setup_required"]
                assert [m["runtime"] for m in state["members"]] == ["codex", "agy", "codex", "agy"]
                assert [m["model"] for m in state["members"]] == [
                    "gpt-6.2-sol",
                    "gemini-4-hydrogen",
                    "gpt-6.2-sol",
                    "gemini-4-hydrogen",
                ]
            assert [m["name"] for m in state["members"]] == list(welcome.TEAM)
            assert not state["rooms"] and not state["materials"]
            assert len(state["skills"]) == len(starters.STARTERS)
            general = {s["starter"] for s in state["skills"] if s["category"] == "general"}
            assert not general and not any(s.get("legacy") for s in state["skills"])
            assert all(s["short_description"] for s in state["skills"])
            assert not state["chats"]
            for template, member in zip(state["role_templates"], state["members"], strict=True):
                assert template["role"] == member["role"]
                assert set(template["skills"]) == set(member["skills"]) and member["skills"]
            for url in ("/api/design-example", "/api/reading-example", "/api/example"):
                assert client.get(url).status_code == 404
                assert client.post(url, json={}).status_code == 404


@pytest.mark.parametrize("runtime", ["codex", "agy"])
def test_first_team_can_all_reply_with_only_one_nonstandard_model(paths, runtime):
    welcome.install(paths)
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
    assert len(state["members"]) == 4 and not state["materials"] and not state["rooms"]
    assert not state["chats"]
    for person in state["members"]:
        assert person["runtime"] == runtime and person["model"] == "usable"
        assert "run_python" not in person["tools"] and person["environment"] == "standard"

    for person in state["members"]:
        chat = service.create_chat(paths.database, Chat(member_id=person["id"]))
        service.send(paths.database, chat["id"], Message(id=new_id(), body="测试", revision=1))
        job = claim(paths)
        conn.validate(job)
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
            assert db.execute("SELECT count(*) FROM room_folders").fetchone()[0] == 0
            assert not db.execute("SELECT 1 FROM turns").fetchone()


def test_existing_user_skips_setup_even_while_offline(paths):
    person = service.save_member(
        paths.database, Member(name="沈言", role="我的设置", runtime="agy", model="saved")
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
        counts = pool.map(lambda _: welcome.install(paths), range(2))
    assert sum(counts) == len(starters.STARTERS)
    assert all(item["state"] == "same" for item in skill_home.scan(paths)["items"])
    with transaction(paths.database, write=False) as db:
        for table in ("turns", "members", "rooms", "materials", "project_questions"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchone()
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='example_projects'").fetchone()
    file = paths.skills / "hypothesis-generation/scripts/validate_prediction_matrix.py"
    file.write_text("raise RuntimeError", encoding="utf-8")
    assert welcome.install(paths) == 0
    assert file.read_text() == "raise RuntimeError"


def test_can_grant_additional_packs_without_dropping_default_methods():
    keys = [new_id() for _ in range(24)]
    assert Work(skills=keys).skills == sorted(keys)
    with pytest.raises(ValidationError):
        Work(skills=keys + [new_id()])
    with pytest.raises(ValidationError):
        Work(skills=keys[:-1] + [keys[0]])


def test_no_implicit_enrollment_or_execution_of_user_skill(paths):
    name = starters.package("sources").method.name
    private = resources.create_skill(paths.database, Skill(name=name, description="x", body="x"))
    user = paths.skills / "ccf-idea-optimizer" / "SKILL.md"
    user.parent.mkdir(parents=True)
    user.write_text("do not touch", encoding="utf-8")
    assert welcome.install(paths) == len(starters.STARTERS) - 1
    assert "starter" not in next(
        s for s in service.overview(paths.database)["skills"] if s["id"] == private["id"]
    )
    assert user.read_text() == "do not touch"
    conn = SimulatedConnections(paths)
    conn.refresh("agy")
    welcome.first_team(paths, conn.snapshot())
    members = service.overview(paths.database)["members"]
    assert all(private["id"] not in m["skills"] and "run_python" not in m["tools"] for m in members)
    assigned = next(m for m in members if m["role"] == "证据溯源")["skills"]
    assert assigned and private["id"] not in assigned


def test_only_exact_workflow_checksum_gets_a_starter_label(paths):
    from spur import skill_packages

    current = starters.package("synthesize")
    original = current.method.name

    def prepare(title):
        files = dict(current.files)
        files["SKILL.md"] = files["SKILL.md"].replace(original.encode(), title.encode())
        return skill_packages.Package(current.slug, files, skill_packages.parse(files["SKILL.md"]))

    prior = current
    old = resources.create_skill(paths.database, prior.method, package=prior)
    (display,) = service.overview(paths.database)["skills"]
    assert display["starter"] == "synthesize" and display["category"] == "research"
    assert display["name"] == original and display["sha256"] == current.checksum
    with transaction(paths.database, write=False) as db:
        saved, files = resources.skill_snapshot(db, old["id"])
        assert saved["name"] == prior.method.name and files == prior.files
    user = prepare("我的评议")
    created = resources.create_skill(
        paths.database, user.method.model_copy(update={"previous": old["id"]}), package=user
    )
    item = next(s for s in service.overview(paths.database)["skills"] if s["id"] == created["id"])
    assert "starter" not in item
