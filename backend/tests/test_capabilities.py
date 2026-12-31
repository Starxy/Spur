"""Compare projections with real queue claims, without a model connection."""

import pytest

from spur import capabilities, room_folders, rooms, service
from spur.db import Problem, encode, new_id, now, transaction
from spur.jobs import claim
from spur.models import Chat, EditRoom, Message, Post

from .test_member_profiles import change
from .test_teams import post, start, submit
from .test_teams import team as team
from .test_work import lab as lab
from .test_work import skill


def checks(python=True):
    return {
        runtime: {
            "models": [
                {"id": name, "effort": "high", "efforts": ["high"]} for name in ("model", "synthetic")
            ],
            "checking": False,
            "python": python if runtime == "codex" else False,
            "terminal": ["read", "write"] if runtime == "codex" else [],
        }
        for runtime in ("codex", "agy")
    }


def inspect(paths, mid, mode="chat", room=None, *, state=None, **extra):
    form = capabilities.Request(room_id=room, mode=mode, **extra)
    return capabilities.inspect(paths, mid, form, state if state is not None else checks())


@pytest.mark.parametrize("kind", ["chat", "assign_task", "message", "brief"])
def test_preview_matches_real_turn_and_receipt_without_sending_a_probe(paths, lab, kind):
    path = paths.database
    key, form, lead, writer, *_ = lab
    mid = lead if kind == "brief" else writer
    room = None if kind == "chat" else key
    before = inspect(paths, mid, kind, room)
    effective = before["effective"]
    assert not before["last"] and not effective["issues"]
    assert effective["native_tools"] and effective["effort"] == "high"
    assert not claim(paths) and not rooms.detail(path, key)["posts"]
    if kind == "chat":
        assert not service.overview(path)["chats"]
        chat = service.create_chat(path, Chat(member_id=mid))
        service.send(path, chat["id"], Message(id=new_id(), revision=1, body="测试", native_tools=True))
    else:
        rooms.send(
            path,
            key,
            Post(id=new_id(), kind=kind, revision=1, body="测试", recipients=[mid], native_tools=True),
        )
    job = claim(paths)
    assert effective["tools"] == job.tools
    assert effective["skills"] == job.member["skills"]
    assert effective["materials"] == job.materials
    if kind == "message":
        assert before["grant"]["skills"] and not effective["skills"]
        assert not effective["python"]
    if kind == "assign_task":
        assert effective["python"] and "search_material" in effective["tools"]
    assert not inspect(paths, mid, kind, room)["last"]
    job.connected(new_id(), "isolated", "model", "start")
    job.sending()
    job.finish("done")
    last = inspect(paths, mid, kind, room)["last"]
    assert last["tools"] == effective["tools"]
    assert last["skills"] == effective["skills"]
    assert last["actual_model"] == "model" and last["id"] == job.id
    assert job.ticket not in str(last) and "测试" not in str(last)


def test_personal_limits_project_subset_and_context_restrictions(paths, team):
    path, key, form, lead, peer, _ = team
    new_skill = skill(path)
    change(
        path,
        peer,
        tools=["search_material", "search_literature", "read_artifact"],
        skills=[new_skill["id"]],
    )
    personal = inspect(paths, peer)
    assert personal["effective"]["skills"] == [new_skill["id"]]
    assert "search_literature" not in personal["effective"]["tools"]
    narrowed = inspect(paths, peer, "brief", key)
    assert not narrowed["grant"]["skills"] and not narrowed["grant"]["tools"]
    form.members[1].revision = 2
    form.members[1].tools = ["search_material", "search_literature", "read_artifact"]
    form.members[1].library = form.members[2].materials
    rooms.save(path, EditRoom(**form.model_dump(), revision=1), key)
    team_scope = inspect(paths, peer, "brief", key)
    assert team_scope["grant"]["can_ask"] and team_scope["effective"]["can_ask"]
    assert {"search_library", "search_literature", "read_artifact"} <= set(
        team_scope["effective"]["tools"]
    )
    direct = inspect(paths, peer, "assign_task", key)
    assert direct["grant"]["can_ask"] and not direct["effective"]["can_ask"]
    assert "read_artifact" not in direct["effective"]["tools"]
    assert direct["effective"]["library"] == form.members[2].materials
    assert "read_artifact" in direct["grant"]["tools"]
    with pytest.raises(Problem, match="已更改"):
        inspect(paths, peer, "assign_task", key, revision=1)
    with pytest.raises(Problem, match="另一位成员"):
        inspect(paths, lead, "review", key)


@pytest.mark.parametrize("lab", [True], indirect=True)
def test_model_effort_and_python_checks_follow_mode_not_the_saved_profile(paths, lab):
    key, _, lead, writer, reviewer, _ = lab
    state = checks(False)
    direct = inspect(paths, reviewer, "assign_task", key, state=state)["effective"]
    assert not direct["issues"] and "replay_python" not in direct["tools"]
    isolated = inspect(paths, reviewer, "review", key, state=state)
    assert not isolated["review_issue"]
    assert isolated["effective"]["python"] and isolated["effective"]["issues"]["python"]
    assert "send_message" not in isolated["effective"]["tools"]
    assert inspect(paths, writer, "assign_task", key, state=state)["effective"]["issues"]["python"]
    assert not inspect(paths, writer, "message", key, state=state)["effective"]["issues"]
    for engine, issue in [
        ({"runtime": "agy", "model": "missing"}, "模型"),
        ({"runtime": "agy", "model": "model", "effort": "low"}, "推理强度"),
    ]:
        result = inspect(paths, lead, "brief", key, engine=engine)
        assert issue in result["effective"]["issues"]["model"]
    pending = inspect(paths, lead, "brief", key, state={})
    assert pending["effective"]["checking"]
    assert not inspect(paths, lead, "brief", key)["effective"]["issues"]


def test_directory_access_and_isolated_reviews_are_separate(paths, lab):
    key, _, lead, _, reviewer, _ = lab
    for access in ("read", "write"):
        with transaction(paths.database) as db:
            room_folders.attach(
                db,
                {"id": key},
                {"directory": "private-path", "identity": "test"},
                access,
                automatic=True,
            )
        team_scope = inspect(paths, lead, "brief", key)
        assert team_scope["effective"]["directory"] == access
        assert ("write_room_file" in team_scope["effective"]["tools"]) == (access == "write")
        review = inspect(paths, reviewer, "review", key)
        assert review["directory_grant"] == access and review["effective"]["directory"] is None
        assert "read_room_file" not in review["effective"]["tools"]
        assert "private-path" not in str(review)
    with transaction(paths.database) as db:
        db.execute("UPDATE room_folders SET managed=0")
    web = inspect(paths, lead, "brief", key)
    assert web["desktop_only"] and web["effective"]["directory"] is None


def test_followup_uses_the_frozen_grants_and_other_members_cannot_claim_them(paths, team):
    path, key, form, lead, peer, _ = team
    post(team)
    job = start(paths, lead)
    submit(job, "request_decision")
    job.finish("done")
    change(path, lead, model="missing")
    assert "model" in inspect(paths, lead, "brief", key)["effective"]["issues"]
    original = inspect(paths, lead, "brief", key, prior_turn=job.id)
    assert not original["effective"]["native_tools"]
    assert original["effective"]["tools"] == job.tools
    assert original["effective"]["model"] == "synthetic"
    with pytest.raises(Problem):
        inspect(paths, peer, "brief", key, prior_turn=job.id)
    chat = service.create_chat(path, Chat(member_id=peer))["id"]
    with pytest.raises(Problem):
        inspect(paths, lead, chat_id=chat)
    with pytest.raises(Problem):
        inspect(paths, lead, "brief", key, chat_id=chat)
    change(path, lead, disabled=True)
    assert "member" in inspect(paths, lead)["effective"]["issues"]
    with pytest.raises(Problem):
        inspect(paths, lead, "assign_task", key)


def test_mcp_availability_is_filtered_without_connecting_or_disclosing_configuration(paths, team):
    path, _, _, lead, *_ = team
    with transaction(path) as db:
        for key, enabled, field in [
            ("srv_off", False, "url"),
            ("srv_web", True, "url"),
            ("srv_local", True, "command"),
        ]:
            db.execute(
                "INSERT INTO mcp_servers VALUES(?,?,?,?,?,?)",
                (key, key, encode({field: "non-public-" + key}), "[]", enabled, now()),
            )
    change(path, lead, tools=["srv_off", "srv_web", "srv_local"])
    result = inspect(paths, lead)
    assert result["effective"]["servers"] == ["srv_web"]
    assert len(result["grant"]["tools"]) == 3
    assert "non-public" not in str(result)
