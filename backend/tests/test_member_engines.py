"""Runtime and model choices are scoped, explicit and preserved on receipts."""

import pytest
from pydantic import ValidationError

from spur import design_case, example, rooms, service, welcome
from spur.db import Problem, new_id, transaction
from spur.jobs import claim
from spur.models import Chat, EditRoom, Message

from .test_teams import post, submit
from .test_teams import team as team

AGY = {"runtime": "agy", "model": "gemini-4-neon"}
CODEX = {"runtime": "codex", "model": "gpt-6.3-astra"}


def edit(form, **changes):
    raw = form.model_dump()
    raw["members"][0].update(changes)
    raw["members"][1]["engine"] = CODEX
    return EditRoom(**raw, revision=1)


def test_room_member_model_applies_to_private_and_group_turns_and_keeps_defaults(paths, team):
    path, key, form, lead, peer, _ = team
    another = rooms.save(path, form)["id"]
    settings = edit(form, engine=AGY)
    saved = rooms.save(path, settings, key)
    assert saved["lead_id"] == lead and saved["epoch"] == 1
    assert saved["members"][1]["materials"] == form.members[1].materials
    assert saved["members"][1]["can_ask"]
    assert saved["members"][0]["runtime"] == "agy" and saved["members"][1]["runtime"] == "codex"
    assert rooms.save(path, settings.model_copy(update={"revision": 2}), key)["revision"] == 2
    with transaction(path, write=False) as db:
        assert service.member(db, lead)["model"] == "synthetic"
        assert service.member(db, peer)["runtime"] == "agy"
    assert rooms.detail(path, another)["members"][0]["model"] == "synthetic"
    post(team, revision=2)
    job = claim(paths)
    assert job.member["model"] == AGY["model"] and job.member["runtime"] == "agy"
    with pytest.raises(Problem, match="实际模型"):
        job.connected(new_id(), "fake", "synthetic", "start")
    job.connected(new_id(), "fake", AGY["model"], "start")
    job.sending()
    job.accepted(new_id())
    target = submit(job, "assign_task", member_id=peer)
    assert target["id"]
    job.finish("done")
    peer_job = claim(paths)
    assert peer_job.member["runtime"] == "codex" and peer_job.member["model"] == CODEX["model"]
    assert peer_job.materials == form.members[1].materials
    peer_job.finish("cancelled")
    reset = rooms.save(path, EditRoom(**form.model_dump(), revision=2), key)
    assert reset["members"][0]["engine"] is None and reset["epoch"] == 1
    old = rooms.detail(path, key)["posts"][0]["deliveries"][0]
    assert old["attempts"][0]["actual_model"] == AGY["model"]
    assert old["session"]["member"]["runtime"] == "agy"
    rooms.save(path, settings.model_copy(update={"revision": 3}), key)
    post(team, kind="message", revision=4, recipients=[lead])
    # Changing defaults must not silently discard the failed delegation notification.
    followup = claim(paths)
    assert followup.team["data"]["kind"] == "delivery_failure"
    assert followup.member["model"] == AGY["model"]
    followup.finish("done", answer="已记录")
    chat = claim(paths)
    assert chat.member["runtime"] == "agy" and chat.member["model"] == AGY["model"]
    assert chat.tools == ["read_material"] and chat.member["terminal"] == "off"
    chat.finish("cancelled")
    private = service.create_chat(path, Chat(member_id=lead))
    service.send(path, private["id"], Message(id=new_id(), revision=1, body="单聊"))
    assert claim(paths).member["model"] == "synthetic"


def test_override_cannot_add_terminal_rights_or_accept_untrusted_model_strings(team):
    path, key, form, _, _, _ = team
    with pytest.raises(ValidationError):
        edit(form, engine=AGY, terminal="read")
    with pytest.raises(ValidationError):
        edit(form, engine={"runtime": "agy", "model": "--test"})
    with pytest.raises(ValidationError):
        edit(form, engine={"runtime": "unknown", "model": "guess"})
    invalid = edit(form, engine=AGY)
    invalid.members[1].terminal = "read"
    with pytest.raises(Problem):
        rooms.save(path, invalid, key)
    assert rooms.detail(path, key)["revision"] == 1


def test_example_choices_require_current_preview_and_named_members(paths):
    planned = welcome.preview(paths, design_case)
    a, b, c = planned["members"]
    settings = {a["name"]: AGY, b["name"]: CODEX}
    for issue in ({"ghost": AGY}, {a["name"]: AGY}):
        with pytest.raises(Problem):
            welcome.install(
                paths,
                request_team=True,
                version=planned["version"] if "ghost" in issue else None,
                case=design_case,
                engines=issue,
            )
    made = welcome.install(
        paths, request_team=True, version=planned["version"], case=design_case, engines=settings
    )
    room = rooms.detail(paths.database, made["room_id"])
    assert not room["posts"] and claim(paths) is None
    for p in room["members"]:
        source = settings.get(p["name"], c)
        assert (p["runtime"], p["model"]) == (source["runtime"], source["model"])
    welcome.install(
        paths,
        request_team=True,
        case=design_case,
        engines={a["name"]: CODEX},
        version=planned["version"],
    )
    assert rooms.detail(paths.database, made["room_id"])["members"] == room["members"]


def test_station_preview_allows_different_models_on_one_runtime(paths):
    plan = example.preview(paths.database)
    options = example.Selection(
        version=plan["version"], lead="codex", mixed=False, engines={plan["members"][1]["name"]: CODEX}
    )
    result = example.create(paths.database, options)
    members = rooms.detail(paths.database, result["room_id"])["members"]
    assert members[0]["model"] == plan["models"]["codex"]
    assert members[1]["model"] == CODEX["model"] and members[2]["model"] == members[0]["model"]
    assert claim(paths) is None
