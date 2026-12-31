"""Only exact shipped versions are eligible for retirement."""

import json

from spur import resources, service, skill_home, skill_packages, skill_upgrade, welcome
from spur.db import new_id, transaction
from spur.models import Chat, Member, Message
from spur.workspace import workspace

from .test_work import start


def legacy(paths, monkeypatch):
    # A synthetic retired distribution. Keep the removed instructions out of fixtures.
    bundle = skill_packages.write_new(
        paths,
        "retired-demo",
        {
            "SKILL.md": b"---\nname: retired-demo\ndescription: Synthetic\n---\nBefore upgrade.",
            "references/notes.md": b"Old version.",
        },
    )
    monkeypatch.setattr(skill_upgrade, "REPLACEMENTS", {bundle.checksum: ("frame",)})
    item = resources.create_skill(paths.database, bundle.method, package=bundle)
    member = service.save_member(
        paths.database,
        Member(
            name="甲",
            role="讨论",
            model="model",
            runtime="codex",
            skills=[item["id"]],
            tools=["search_material"],
        ),
    )
    chat = service.create_chat(paths.database, Chat(member_id=member["id"]))
    service.send(
        paths.database, chat["id"], Message(id=new_id(), revision=1, native_tools=False, body="想法")
    )
    job = start(paths, member["id"])
    return item, job


def test_completed_session_gets_new_grants_without_changing_history(paths, monkeypatch):
    item, job = legacy(paths, monkeypatch)
    entry = resources.skill_path(workspace(paths, job.session), resources.skill_name(item["id"]))
    assert entry.exists()
    # A live job must keep its original frozen version until it finishes.
    welcome.install(paths)
    with transaction(paths.database, write=False) as db:
        before = db.execute("SELECT member_json FROM sessions WHERE id=?", (job.session,)).fetchone()[0]
        assert resources.skill_snapshot(db, item["id"])[1]
    job.finish("done")
    assert welcome.install(paths) == 0
    state = service.overview(paths.database)
    assert not entry.parent.exists() and not (paths.skills / item["slug"]).exists()
    assert all(s["id"] != item["id"] for s in state["skills"])
    (member,) = state["members"]
    assert member["tools"] == ["search_material"]
    assert {s["starter"] for s in state["skills"] if s["id"] in member["skills"]} == {
        "frame",
        "humanization",
        "common",
        "literature",
        "critique",
    }
    with transaction(paths.database, write=False) as db:
        assert (
            db.execute("SELECT member_json FROM sessions WHERE id=?", (job.session,)).fetchone()[0]
            == before
        )
        (current,) = db.execute(
            "SELECT member_json FROM sessions JOIN chats ON session_id=sessions.id"
        ).fetchone()
        assert json.loads(current)["skills"] == member["skills"]
        assert not db.execute("SELECT 1 FROM skill_sources WHERE slug=?", (item["slug"],)).fetchone()
        assert not db.execute("PRAGMA foreign_key_check").fetchone()
    assert welcome.install(paths) == 0
    assert state["members"] == service.overview(paths.database)["members"]


def test_edited_version_and_directories_survive(paths, monkeypatch):
    item, job = legacy(paths, monkeypatch)
    job.finish("done")
    root = paths.skills / item["slug"]
    (root / "references/notes.md").write_text("My notes", encoding="utf-8")
    preview = skill_home.review(paths, item["slug"])
    updated = skill_home.review(
        paths, item["slug"], previous=item["id"], checksum=preview["sha256"], save=True
    )
    entry = resources.skill_path(workspace(paths, job.session), resources.skill_name(item["id"]))
    extra = entry.parent / "personal.txt"
    extra.write_text("Mine", encoding="utf-8")
    welcome.install(paths)
    assert (root / "references/notes.md").read_text("utf-8") == "My notes"
    assert entry.exists() and extra.read_text("utf-8") == "Mine"
    with transaction(paths.database, write=False) as db:
        saved, files = resources.skill_snapshot(db, updated["id"])
        assert saved["version"] == 2 and files["references/notes.md"] == b"My notes"
        assert not db.execute("SELECT 1 FROM skills WHERE id=?", (item["id"],)).fetchone()
