"""Native source choices use isolated directories, ordinary material versions and explicit grants."""

import os
from pathlib import Path

import pytest

from spur import desktop_folders as folders
from spur.db import Problem, init, transaction
from tests.test_api import make_client


@pytest.fixture
def chosen(paths, monkeypatch):
    # The default Windows pytest temp directory itself lives inside LocalAppData.
    # Give the synthetic profile a dedicated app area and a sibling research folder.
    monkeypatch.setenv("LOCALAPPDATA", str(paths.root / "appdata"))
    source = paths.root.parent / (paths.root.name + "-inputs")
    source.mkdir()
    return source


def count(paths, table):
    with transaction(paths.database, write=False) as db:
        return db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_source_versions_are_selected_and_do_not_change_chat_access(paths, chosen):
    (chosen / "sample.csv").write_bytes(b"id,score\n1,0\n")
    (chosen / "notes.md").write_text("测试", "utf-8")
    (chosen / ".env").write_text("ignored")
    (chosen / "next").mkdir()
    (chosen / "next" / "more.md").write_text("hidden")
    (chosen / "raw.bin").write_bytes(b"x")
    os.link(chosen / "notes.md", chosen / "linked.md")
    files = folders.inspect(paths, chosen, "source")
    assert [f["name"] for f in files["files"]] == ["sample.csv"]
    assert files["skipped"] == 5
    assert count(paths, "materials") == 0
    with pytest.raises(Problem, match="已经预览"):
        folders.confirm(paths, files, "测量目录", ["next/more.md"])
    result = folders.confirm(paths, files, "测量目录", ["sample.csv"])
    folder = result["id"]
    old = result["materials"][0]
    assert folders.inspect(paths, key=folder)["files"][0]["state"] == "same"
    assert count(paths, "materials") == 1 and count(paths, "grants") == 0
    (chosen / "sample.csv").write_bytes(b"id,score\n1,2\n")
    (chosen / "extra.md").write_text("extra")
    repeat = folders.inspect(paths, key=folder)
    assert [f["state"] for f in repeat["files"]] == ["new", "changed"]
    next_id = folders.confirm(paths, repeat, "测量目录", ["sample.csv"])["materials"][0]
    assert next_id != old
    folders.command(paths, {"action": "revoke", "key": folder})
    assert folders.command(paths, {"action": "list"}) == []
    with pytest.raises(Problem, match="撤回"):
        folders.inspect(paths, key=folder)
    with pytest.raises(Problem, match="撤回"):
        folders.confirm(paths, repeat, "测量目录", ["sample.csv"])
    with make_client(paths) as api:
        assert api.get(f"/api/materials/{old}/file").content.endswith(b"1,0\n")
        assert api.get(f"/api/materials/{next_id}/file").content.endswith(b"1,2\n")
        assert str(chosen) not in api.get("/api/state").text
        assert api.get("/api/folders").status_code == 404
    assert count(paths, "materials") == 2 and count(paths, "turns") == 0


def test_reject_changes_and_roll_back_whole_import(paths, chosen):
    (chosen / "a.md").write_text("A")
    (chosen / "b.md").write_bytes(b"\xff")
    draft = folders.inspect(paths, chosen, "source")
    with pytest.raises(Problem, match="UTF-8"):
        folders.confirm(paths, draft, "原件", ["a.md", "b.md"])
    assert count(paths, "materials") == count(paths, "desktop_folders") == 0
    (chosen / "a.md").write_text("B")
    with pytest.raises(Problem, match="原件有变化"):
        folders.confirm(paths, draft, "原件", ["a.md"])
    with pytest.raises(Problem):
        folders.confirm(paths, draft, "原件", [])
    chosen.rename(chosen.with_name(chosen.name + "-archived"))
    chosen.mkdir()
    (chosen / "a.md").write_text("A")
    with pytest.raises(Problem, match="目录发生变化"):
        folders.confirm(paths, draft, "原件", ["a.md"])


def test_delivery_selection_never_enumerates_existing_documents(paths, chosen, monkeypatch):
    (chosen / "private.md").write_text("unrelated")
    monkeypatch.setattr(folders, "inventory", lambda *_: pytest.fail("delivery cannot list contents"))
    draft = folders.inspect(paths, chosen, "delivery")
    assert draft["files"] == [] and draft["skipped"] == 0
    with pytest.raises(Problem, match="不接受"):
        folders.confirm(paths, draft, "存稿", ["private.md"])
    registered = folders.confirm(paths, draft, "存稿", [])
    assert folders.command(paths, {"action": "open", "key": registered["id"]})["directory"] == str(
        chosen
    )
    assert folders.command(paths, {"action": "list"})[0]["exports"] == 0
    with pytest.raises(Problem, match="已在使用"):
        folders.confirm(paths, draft, "存稿", [])
    with transaction(paths.database) as db:
        assert db.execute("SELECT count(*) FROM members").fetchone()[0] == 0
    assert (chosen / "private.md").read_text() == "unrelated"


def test_forbid_profile_and_outside_names(paths, chosen):
    for item in (
        paths.root,
        paths.codex,
        paths.skills.parent,
        paths.root / "appdata",
        chosen.parents[-1],
    ):
        with pytest.raises(Problem):
            folders.inspect(paths, item, "source")
    for name in ("../a.txt", "bad.exe", ".hidden.txt", "con.txt", "C:/a.txt"):
        with pytest.raises(Problem):
            folders.source_file(chosen, name)


def test_never_inventory_provider_or_login_folders(paths, chosen, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: chosen))
    for name in (".codex", ".gemini", ".ssh", ".aws", ".gnupg", ".kube"):
        folder = chosen / name / "private"
        folder.mkdir(parents=True)
        (folder / "sample.json").write_text("{}")
        for mode in ("source", "delivery"):
            with pytest.raises(Problem, match="登录目录"):
                folders.inspect(paths, folder, mode)
    papers = chosen / "论文"
    papers.mkdir()
    assert folders.inspect(paths, papers, "source")["files"] == []


def test_upgrade_v14_opens_with_no_directory_connections(paths):
    with transaction(paths.database) as db:
        db.execute("DROP TABLE desktop_exports")
        db.execute("DROP TABLE desktop_sources")
        db.execute("DROP TABLE desktop_folders")
        db.execute("PRAGMA user_version=14")
    init(paths.database)
    assert folders.command(paths, {"action": "list"}) == []


def delivery_job(paths, chosen, **other):
    from dataclasses import replace

    from spur import service
    from spur.db import new_id
    from spur.models import Chat, Member, Message
    from tests.test_work import start

    paths = replace(paths, desktop=True)
    key = folders.confirm(paths, folders.inspect(paths, chosen, "delivery"), "统计表", [])["id"]
    person = service.save_member(
        paths.database,
        Member(
            name="核对员",
            role="核查",
            runtime="codex",
            model="model",
            tools=["write_output", key],
            **other,
        ),
    )
    chat = service.create_chat(paths.database, Chat(member_id=person["id"]))
    service.send(paths.database, chat["id"], Message(revision=1, id=new_id(), body="写出汇总"))
    return start(paths, person["id"]), key


def test_delivery_authorized_verified_deduplicated_and_revocable(paths, chosen, monkeypatch):
    from dataclasses import replace

    from spur import native
    from spur.materials import digest
    from spur.worker import Connections
    from tests.test_teams import invoke

    job, key = delivery_job(paths, chosen)
    assert native.mcp(job)["env"]["SPUR_DESKTOP_EXPORT"] == "1"
    assert str(chosen) not in native.prompt(job, [])
    assert "统计表" in native.prompt(job, [])
    web_job = replace(job, paths=paths)
    assert "SPUR_DESKTOP_EXPORT" not in native.mcp(web_job)["env"]
    with pytest.raises(Problem, match="桌面版"):
        Connections(paths).validate(web_job)
    args = {"name": "复核结论.md"}
    text = "配对仍有缺失。\n"
    invoke(job, "write_output", **args, text=text)
    monkeypatch.delenv("SPUR_DESKTOP_EXPORT", raising=False)
    assert "error" in invoke(job, key, **args)
    monkeypatch.setenv("SPUR_DESKTOP_EXPORT", "1")
    result = invoke(job, key, **args)
    file = chosen / result["path"]
    assert text.encode() == file.read_bytes()
    assert result["sha256"] == digest(text.encode())
    assert str(chosen) not in str(result)
    duplicate = invoke(job, key, **args)
    assert duplicate["duplicate"] and duplicate["artifact_id"] == result["artifact_id"]
    invoke(job, "write_output", **args, text="changed")
    assert "error" in invoke(job, key, **args)
    assert file.read_bytes() == text.encode()
    assert count(paths, "desktop_exports") == count(paths, "artifacts") == 1
    folders.command(paths, {"action": "revoke", "key": key})
    invoke(job, "write_output", name="next.md", text="new")
    assert "撤回" in invoke(job, key, name="next.md")["error"]
    assert len(list(chosen.rglob("*.md"))) == 1


def test_export_cannot_redirect_or_overwrite_files(paths, chosen, monkeypatch):
    from spur.db import now
    from tests.test_teams import invoke

    job, key = delivery_job(paths, chosen)
    monkeypatch.setenv("SPUR_DESKTOP_EXPORT", "1")
    invoke(job, "write_output", name="file.md", text="new")
    old = chosen / "Spur-交付" / f"{now()[:10]}-{job.id[:12]}" / "file.md"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"original")
    assert "未覆盖" in invoke(job, key, name="file.md")["error"]
    assert old.read_bytes() == b"original"
    for bad in ["../file.md", ".env", "aux.txt", "file.py", "x.cmd", "script.r", r"C:\file.md"]:
        assert "error" in invoke(job, key, name=bad)
    assert "error" in invoke(job, key, name="file.md", folder=str(paths.root))
    assert "error" in invoke(job, "export_" + "f" * 16, name="file.md")
    assert count(paths, "desktop_exports") == count(paths, "artifacts") == 0


def test_revoke_hides_destination_without_blocking_other_tools_and_future_turns(paths, chosen):
    import json

    from spur import bridge, native, service
    from spur.db import new_id, one
    from spur.models import Message
    from tests.test_teams import invoke
    from tests.test_work import start

    original, key = delivery_job(paths, chosen)
    with transaction(paths.database, write=False) as db:
        chat = one(db, "SELECT chat_id FROM turns WHERE id=?", (original.id,))["chat_id"]
    folders.command(paths, {"action": "revoke", "key": key})
    listing = bridge.handle(original.path, original.ticket, "tools/list", {})["tools"]
    assert {tool["name"] for tool in listing} == {"read_material", "write_output"}
    assert "error" not in invoke(original, "write_output", name="kept.md", text="仅在工作区")
    original.finish("done", answer="已完成")
    service.send(paths.database, chat, Message(revision=1, id=new_id(), body="接着核对"))
    later = start(original.paths, original.member["id"])
    assert later.session == original.session and key not in later.tools
    assert "SPUR_DESKTOP_EXPORT" not in native.mcp(later)["env"]
    with transaction(paths.database, write=False) as db:
        receipts = [
            json.loads(
                db.execute(
                    "SELECT scope_json FROM context_receipts WHERE turn_id=?", (job.id,)
                ).fetchone()[0]
            )["tools"]
            for job in [original, later]
        ]
    assert key in receipts[0] and key not in receipts[1]
    assert not list(chosen.iterdir())


def test_destination_needs_per_person_and_project_write_access(paths, chosen):
    from spur import resources
    from spur.models import Work

    key = folders.confirm(paths, folders.inspect(paths, chosen, "delivery"), "只写测试", [])["id"]
    with transaction(paths.database, write=False) as db:
        catalog = resources.catalog(db)
        assert str(chosen) not in str(catalog)
        assert next(t for t in catalog["tools"] if t["id"] == key)["destination"] == "只写测试"
        with pytest.raises(Problem, match="保存文件"):
            resources.validate(db, Work(tools=[key]))
        with pytest.raises(Problem, match="超出"):
            resources.validate(
                db, Work(tools=[key, "write_output"]), Work(tools=["write_output"]).model_dump()
            )
        resources.validate(db, Work(terminal="write", tools=[key]))
        resources.validate(db, Work(tools=[key, "write_output"]))
