"""Exercise native picks, job receipts, both MCP clients and real temporary files together."""

import io
import json
import os
import subprocess
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from spur import antigravity, jobs, native, room_files, room_folders, rooms
from spur.db import Problem, new_id, transaction
from spur.models import Participant, Post, Room

from .office_fixture import BOOK, DOC, SLIDES, archive
from .test_api import make_client
from .test_teams import invoke, member, start
from .test_work import lab as lab


@pytest.fixture
def chosen(paths, monkeypatch, tmp_path_factory):
    monkeypatch.setenv("LOCALAPPDATA", str(paths.root / "appdata"))
    return tmp_path_factory.mktemp("papers")


def create(paths, *, folder=None, access="write", kind="project"):
    a = member(paths.database, "林")
    b = member(paths.database, "夏", "agy")
    form = Room(
        title="研究/草稿?",
        goal="对照最新定义",
        lead_id=a if kind == "project" else None,
        kind=kind,
        members=[Participant(member_id=key, revision=1) for key in [a, b]],
    )
    if folder:
        draft = room_folders.command(paths, {"action": "inspect", "directory": str(folder)})
        result = room_folders.command(
            paths, {"action": "create", "form": form.model_dump(), "draft": draft, "access": access}
        )
    else:
        result = room_folders.create(paths, form)
    return result, a, b


def ask(paths, group, recipients, *, kind="message"):
    return rooms.send(
        paths.database,
        group["id"],
        Post(
            native_tools=False,
            id=new_id(),
            revision=group["revision"],
            kind=kind,
            recipients=recipients,
            body="请改下这一段",
        ),
    )


def edit(job, name, result, old, new):
    return invoke(
        job, "edit_room_file", path=name, version=result["version"], old_text=old, new_text=new
    )


@pytest.mark.parametrize("kind", ["group", "project"])
def test_default_shared_folder_without_upload_or_terminal(paths, kind):
    room, a, b = create(paths, kind=kind)
    root = Path(room["directory"]["path"])
    assert root.is_dir() and root.parent == paths.skills.parent / "projects"
    assert root.name.endswith("研究-草稿-")
    ask(paths, room, [a, b])
    first, second = start(paths, a), start(paths, b)
    for job in (first, second):
        assert set(room_files.TOOLS) <= set(job.tools)
        assert not job.team["tools"] and not job.materials
        role = native.instructions(job.member, job.team)
        assert "终端关闭" in role and "目录工具" in role and "不能修改文件" not in role
        assert "submit_report" not in role + native.prompt(job, [])
        assert "edit_room_file" in native.prompt(job, [])
        assert str(root) not in native.prompt(job, [])
        assert "edit_room_file(path, version, old_text, new_text)" in antigravity.tool_guide(job)
    name = "稿件/研究.md"
    result = invoke(first, "write_room_file", path=name, text="前文\n方法 v1\n后文")
    assert "version" in result, result
    assert (root / name).read_text("utf-8") == "前文\n方法 v1\n后文"
    assert "error" in invoke(first, "write_room_file", path=name, text="抢写")
    assert invoke(second, "list_room_files")["entries"][0]["path"] == "稿件"
    assert invoke(first, "list_room_files", path="稿件")["entries"][0]["path"] == name
    hit = invoke(second, "search_room_files", query="V1")["matches"][0]
    assert hit["line"] == 2 and hit["path"] == name
    view = invoke(second, "read_room_file", path=name)
    assert view["version"] == result["version"]
    changed = edit(second, name, view, "v1", "v2")
    assert "version" in changed, changed
    assert "已变化" in edit(first, name, view, "v1", "重写")["error"]
    assert (root / name).read_text("utf-8") == "前文\n方法 v2\n后文"
    with transaction(paths.database, write=False) as db:
        history = room_files.history(db, room["id"])
        assert [(x["author"], x["edited"]) for x in history] == [("夏", 1), ("林", 0)]
        for table in ("materials", "grants", "artifacts"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchone()
    for job in (first, second):
        job.finish("done", answer="完成")
    with make_client(paths) as api:
        url = "/api/rooms/" + room["id"]
        assert api.get(url).json()["directory"] == room["directory"]
        assert api.get(url + "/changes").json() == history
        assert api.get(url + "/changes?turn=" + second.id).json() == history[:1]
        assert api.get(url + "/changes?turn=" + new_id()).json() == []
        assert [t["changed_files"] for t in api.get(url).json()["posts"][0]["deliveries"]] == [1, 1]
        before = "前文\n方法 v1\n后文"
        preview = url + "/changes/" + history[0]["id"]
        assert api.get(preview).json() == {"before": before, "after": before.replace("v1", "v2")}
        assert api.get(url + "/changes/" + history[1]["id"]).json() == {"before": "", "after": before}
        assert api.get(preview.replace(room["id"], new_id())).status_code == 404
        undo = preview + "/restore"
        assert api.post(undo, json={"revision": 2}).status_code == 409
        assert api.post(undo, json={"revision": 1}).status_code == 200
        assert (root / name).read_text("utf-8") == "前文\n方法 v1\n后文"
        assert api.post(undo, json={"revision": 1}).status_code == 404
        assert api.get(preview).status_code == 404
        assert api.get(url + "/changes").json()[0]["reverted_at"]
        assert (
            api.post(url + "/changes/" + history[1]["id"] + "/restore", json={"revision": 1}).status_code
            == 404
        )


def test_composer_suggests_only_current_relative_names_without_reading_files(paths, monkeypatch):
    room, _, _ = create(paths)
    key = room["id"]
    folder = room["directory"]
    root = Path(folder["path"])
    (root / "初稿").mkdir()
    (root / "初稿/正文.md").write_bytes(b"private")
    (root / ".hidden.md").write_bytes(b"hidden")
    (root / "ignore.bin").write_bytes(b"ignored")
    url = f"/api/rooms/{key}/directory/{folder['id']}/files"
    with make_client(paths) as api:
        monkeypatch.setattr(room_files, "read", lambda *_: pytest.fail("must not read contents"))
        assert api.get(url).json() == {"files": [{"path": "初稿/正文.md", "size": 7}], "more": False}
        assert api.get(url.replace(key, new_id())).status_code == 404
        (root / "草稿.txt").write_bytes(b"second")
        assert len(api.get(url).json()["files"]) == 2
        assert not jobs.claim(paths) and not rooms.detail(paths.database, key)["posts"]
        room_folders.change(paths, {"key": key, "revision": 1, "access": "read"})
        assert api.get(url).status_code == 404


def test_directory_grants_rotate_sessions_and_never_follow_a_replacement(paths, chosen):
    paths = replace(paths, desktop=True)
    (chosen / "old.md").write_text("secret", "utf-8")
    room, a, b = create(paths, folder=chosen, access="read")
    ask(paths, room, [a, b])
    first = start(paths, a)
    assert not set(room_files.WRITE).intersection(first.tools)
    assert "error" in invoke(first, "write_room_file", path="n.md", text="no")
    assert invoke(first, "read_room_file", path="old.md")["text"] == "secret"
    change = dict(action="change", key=room["id"], revision=1, access="write")
    changed = room_folders.command(paths, change)
    assert changed["path"] == str(chosen) and changed["id"] != room["directory"]["id"]
    with pytest.raises(Problem, match="已更改"):
        room_folders.command(paths, change)
    with pytest.raises(Problem, match="已结束"):
        invoke(first, "read_room_file", path="old.md")
    first.finish("cancelled")
    assert jobs.claim(paths) is None
    group = rooms.detail(paths.database, room["id"])
    assert group["epoch"] == group["revision"] == 2 and group["posts"]
    ask(paths, group, [a], kind="brief")
    job = start(paths, a)
    assert job.session != first.session
    assert "edit_room_file" in job.tools and "submit_report" in job.tools
    assert room_folders.command(paths, dict(action="open", key=room["id"])) == {"directory": str(chosen)}
    chosen.rename(chosen.with_name(chosen.name + "-old"))
    chosen.mkdir()
    (chosen / "old.md").write_text("unrelated", "utf-8")
    assert "已被替换" in invoke(job, "read_room_file", path="old.md")["error"]
    assert "error" in invoke(job, "write_room_file", path="n.md", text="no")
    assert not (chosen / "n.md").exists()
    job.finish("done", answer="已更换")
    fresh = room_folders.command(paths, {**change, "revision": 2, "empty": True})
    assert fresh["managed"] and Path(fresh["path"]).is_dir()
    assert (chosen / "old.md").read_text("utf-8") == "unrelated"


def test_existing_folder_is_native_only_and_validated_twice(paths, chosen):
    original = room_folders.picked(paths, chosen)
    room, a, _ = create(paths, folder=chosen)
    ask(paths, room, [a])
    web = start(paths, a)
    assert not web.directory and not set(web.tools).intersection(room_files.TOOLS)
    assert "error" in invoke(web, "list_room_files")
    web.finish("done", answer="无权访问")
    with make_client(paths) as api:
        url = "/api/rooms/" + room["id"]
        assert api.get(url).json()["directory"] == {"desktop_only": True}
        assert str(chosen) not in api.get(url).text
        assert api.put(url, json={"directory": str(chosen)}).status_code == 422
        assert api.post("/api/rooms", json={"directory": str(chosen)}).status_code == 422
        assert api.get(url + "/changes").json() == []
        assert api.get(url + "/directory/" + room["directory"]["id"] + "/files").status_code == 404
    chosen.rename(chosen.with_name(chosen.name + "-before"))
    chosen.mkdir()
    with pytest.raises(Problem, match="已更换"):
        room_folders.command(
            paths, dict(action="change", key=room["id"], revision=1, access="read", draft=original)
        )
    for location in (paths.root, paths.root.parent, Path.home(), Path(paths.root.anchor)):
        with pytest.raises(Problem):
            room_folders.picked(paths, location)


def test_human_edits_win_and_the_original_encoding_survives(paths):
    room, a, _ = create(paths)
    root = Path(room["directory"]["path"])
    file = root / "real.txt"
    file.write_bytes(b"\xef\xbb\xbfAlpha\r\nBeta\r\nBeta\r\n")
    ask(paths, room, [a])
    job = start(paths, a)
    view = invoke(job, "read_room_file", path=file.name)
    assert view["text"].startswith("Alpha\r\n")
    assert "唯一" in edit(job, file.name, view, "Beta", "other")["error"]
    assert "version" in edit(job, file.name, view, "Alpha", "omega")
    assert file.read_bytes() == b"\xef\xbb\xbfomega\r\nBeta\r\nBeta\r\n"
    latest = invoke(job, "read_room_file", path=file.name)
    file.write_bytes(b"new manual work")
    assert "已变化" in edit(job, file.name, latest, "omega", "wrong")["error"]
    with transaction(paths.database, write=False) as db:
        history = room_files.history(db, room["id"])
    assert len(history) == 1
    with pytest.raises(Problem, match="当时的版本"):
        room_files.compare(paths, room["id"], history[0]["id"])
    with pytest.raises(Problem, match="又有变化"):
        room_files.restore(paths, room["id"], history[0]["id"], 1)
    assert file.read_bytes() == b"new manual work"
    assert list(root.iterdir()) == [file]


def test_files_are_bounded_paged_and_private(paths):
    room, a, _ = create(paths)
    root = Path(room["directory"]["path"])
    file = root / "long.md"
    file.write_text("a" * 16000 + "tail", "utf-8")
    (root / ".env.md").write_text("private")
    (root / ".config").mkdir()
    (root / ".config" / "secret.md").write_text("private")
    (root / "~$broken.docx").write_text("bad")
    (root / "a.txt").write_bytes(b"\xff")
    with (root / "huge.txt").open("wb") as fp:
        fp.truncate(15 * 1024 * 1024)
    outside = root.parent / "unrelated.txt"
    outside.write_text("private")
    os.link(outside, root / "link.txt")
    ask(paths, room, [a])
    job = start(paths, a)
    assert {e["path"] for e in invoke(job, "list_room_files")["entries"]} == {
        "long.md",
        "a.txt",
        "huge.txt",
    }
    assert invoke(job, "search_room_files", query="private") == {
        "matches": [],
        "scanned": 3,
        "skipped": 2,
        "nextOffset": None,
    }
    first = invoke(job, "read_room_file", path=file.name)
    assert first["nextOffset"] == 16000
    assert "error" in invoke(job, "read_room_file", path=file.name, offset=16000)
    assert (
        invoke(job, "read_room_file", path=file.name, offset=16000, version=first["version"])["text"]
        == "tail"
    )
    file.write_text("other")
    assert "error" in invoke(
        job, "read_room_file", path=file.name, offset=16000, version=first["version"]
    )
    for name in [
        "../unrelated.txt",
        "x/../../outside.md",
        "a/./b.md",
        "C:/not-here.md",
        str(outside),
        "/tmp/no.txt",
        r"a\..\b.md",
        "name.md:raw.md",
        ".env.md",
        ".config/secret.md",
        "~$broken.docx",
        "link.txt",
        "NUL.txt",
        "bad . /research.md",
        "run.exe",
        "new.bat",
        "folder//a.md",
        "a.txt",
        "huge.txt",
    ]:
        assert "error" in invoke(job, "read_room_file", path=name), name
        assert "error" in invoke(job, "write_room_file", path=name, text="bad"), name
    assert "error" in invoke(job, "list_room_files", path="../")
    assert "error" in invoke(job, "list_room_files", offset=True)
    assert "error" in invoke(job, "read_room_file", path="long.md", extra="bad")
    assert "error" in invoke(job, "search_room_files", query="")
    assert "error" in invoke(job, "write_room_file", path="new.md", text="x" * 64001)
    assert outside.read_text() == "private"


@pytest.mark.parametrize(
    "name,parts,old,new",
    [
        (
            "proposal.docx",
            {"word/document.xml": DOC, "word/media/image1.bin": "same"},
            "一段原话",
            "一段 <新内容> & 引文",
        ),
        ("slides.pptx", SLIDES, "第二", "补充证据"),
    ],
)
def test_office_keeps_other_parts_and_only_replaces_exact_text(paths, name, parts, old, new):
    room, a, _ = create(paths)
    target = Path(room["directory"]["path"]) / name
    original = archive(parts)
    target.write_bytes(original)
    book = target.with_name("table.xlsx")
    book.write_bytes(archive(BOOK))
    ask(paths, room, [a])
    job = start(paths, a)
    view = invoke(job, "read_room_file", path=name)
    assert view["format"] == "extracted"
    assert old in view["text"]
    changed = edit(job, name, view, old, new)
    assert "version" in changed, changed
    assert invoke(job, "read_room_file", path=name)["text"] == view["text"].replace(old, new)
    with zipfile.ZipFile(io.BytesIO(original)) as before, zipfile.ZipFile(target) as after:
        assert before.namelist() == after.namelist()
        assert len([n for n in before.namelist() if before.read(n) != after.read(n)]) == 1
    sheet = invoke(job, "read_room_file", path=book.name)
    assert "原文" in sheet["text"]
    assert "仅支持读取" in edit(job, book.name, sheet, "原文", "改过")["error"]
    with transaction(paths.database, write=False) as db:
        history = room_files.history(db, room["id"])
    room_files.restore(paths, room["id"], history[0]["id"], 1)
    assert target.read_bytes() == original


def test_two_simultaneous_writers_only_one_can_publish(paths):
    group, a, b = create(paths)
    path = Path(group["directory"]["path"]) / "共同草稿.md"
    path.write_text("original")
    ask(paths, group, [a, b])
    first, second = start(paths, a), start(paths, b)
    view = invoke(first, "read_room_file", path=path.name)
    with ThreadPoolExecutor(2) as pool:
        attempts = [
            pool.submit(edit, j, path.name, view, "original", value)
            for j, value in [(first, "first"), (second, "second")]
        ]
        results = [future.result() for future in attempts]
    assert len([item for item in results if "version" in item]) == 1
    assert len([item for item in results if "error" in item]) == 1
    assert path.read_text() in ("first", "second")
    with transaction(paths.database, write=False) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert len(room_files.history(db, group["id"])) == 1


def test_trusted_pick_can_return_to_previous_managed_folder(paths):
    group, *_ = create(paths)
    original = Path(group["directory"]["path"])
    (original / "my.txt").write_bytes(b"here")
    info = {"key": group["id"], "access": "write", "action": "change"}
    fresh = room_folders.command(paths, {**info, "revision": 1, "empty": True})
    assert Path(fresh["path"]) != original
    again = room_folders.command(
        paths, {**info, "revision": 2, "draft": room_folders.picked(paths, original)}
    )
    assert again["path"] == str(original) and (original / "my.txt").read_bytes() == b"here"


def test_no_directory_for_blind_review(paths, lab):
    from .test_followthrough import brief
    from .test_work import start as begin
    from .test_work import submit

    room_folders.provision(paths)
    _, _, lead, writer, peer, _ = lab
    _, owner = brief(paths, lab, require_review=True, isolated_review=True)
    task = submit(owner, "assign_task", "核实", member_id=writer)["id"]
    owner.finish("done")
    w = begin(paths, writer)
    assert "read_room_file" in w.tools
    invoke(w, "write_output", name="sum.csv", text="x\n30")
    files = submit(w, "submit_result", task_id=task, files=["sum.csv"])["files"]
    w.finish("done")
    owner = begin(paths, lead)
    submit(owner, "request_review", member_id=peer, artifact_ids=[files[0]["id"]])
    owner.finish("done")
    reviewer = begin(paths, peer)
    assert reviewer.team["data"]["isolated_review"]
    assert not reviewer.directory and not set(room_files.TOOLS).intersection(reviewer.tools)
    assert "error" in invoke(reviewer, "list_room_files")


def test_linked_child_cannot_redirect_reads_or_creates(paths):
    room, a, _ = create(paths)
    root = Path(room["directory"]["path"])
    child = root / "shortcut"
    outside = paths.root / "private"
    outside.mkdir()
    (outside / "private.txt").write_bytes(b"unrelated")
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(outside), str(child))
    else:
        child.symlink_to(outside, target_is_directory=True)
    ask(paths, room, [a])
    job = start(paths, a)
    assert invoke(job, "list_room_files")["entries"] == []
    assert invoke(job, "search_room_files", query="unrelated")["matches"] == []
    assert "error" in invoke(job, "read_room_file", path="shortcut/private.txt")
    assert "error" in invoke(job, "write_room_file", path="shortcut/new/a.md", text="bad")
    assert not (outside / "new").exists()


def test_stdio_mcp_scopes_follow_durable_attempt_and_end_with_ticket(paths):
    room, a, _ = create(paths)
    ask(paths, room, [a])
    job = start(paths, a)
    spec = native.mcp(job)

    def run():
        request = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "write_room_file", "arguments": {"path": "稿件.md", "text": "final"}},
        }
        reply = subprocess.run(
            [spec["command"], *spec["args"]],
            env={**os.environ, **spec["env"]},
            capture_output=True,
            check=True,
            timeout=20,
            input=(json.dumps(request) + "\n").encode(),
        )
        return json.loads(reply.stdout)

    assert not run()["result"]["isError"]
    job.finish("done", answer="已写入")
    assert "error" in run()
    assert (Path(room["directory"]["path"]) / "稿件.md").read_bytes() == b"final"
