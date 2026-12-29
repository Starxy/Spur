"""Native source choices use isolated directories, ordinary material versions and explicit grants."""

import os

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


def test_upgrade_v14_opens_with_no_directory_connections(paths):
    with transaction(paths.database) as db:
        db.execute("DROP TABLE desktop_exports")
        db.execute("DROP TABLE desktop_sources")
        db.execute("DROP TABLE desktop_folders")
        db.execute("PRAGMA user_version=14")
    init(paths.database)
    assert folders.command(paths, {"action": "list"}) == []
