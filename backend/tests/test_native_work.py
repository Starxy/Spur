"""Exercise native and controlled delivery through the same queue and ticket API."""

from spur import bridge, native, rooms, service
from spur.db import new_id
from spur.jobs import claim
from spur.models import Chat, Member, Message
from spur.workspace import prepare_files

from .test_teams import post
from .test_teams import team as team
from .test_turn_engines import finish


def test_native_input_edit_keeps_a_separate_revision_and_does_not_block_followup(paths, chat_id):
    from spur import materials
    from spur.db import transaction
    from spur.models import Access

    path = paths.database
    source = materials.upload(path, "draft.md", b"original")
    service.set_access(path, chat_id, Access(revision=1, materials=[source["id"]]))
    service.send(path, chat_id, Message(id=new_id(), body="edit", revision=2, native_tools=True))
    job = claim(paths)
    folder, records = prepare_files(paths, job.session, job.materials, True)
    (folder / "outputs" / "draft.md").write_bytes(b"earlier output")
    (folder / records[0]["path"]).write_bytes(b"edited")
    sid = finish(job)
    service.send(path, chat_id, Message(id=new_id(), body="continue", revision=2, native_tools=True))
    second = claim(paths)
    assert second.native == sid
    _, records = prepare_files(paths, second.session, second.materials, True)
    assert (folder / records[0]["path"]).read_bytes() == b"original"
    with transaction(path, write=False) as db:
        assert materials.original(db, source["id"])["data"] == b"original"
        files = dict(db.execute("SELECT name,data FROM artifacts WHERE turn_id=?", (job.id,)))
    assert files.pop("draft.md") == b"earlier output"
    [(name, data)] = files.items()
    assert name.endswith("/draft.md") and data == b"edited"
    assert (folder / "outputs" / name).read_bytes() == data


def test_only_an_explicitly_invoked_manual_package_needs_the_reader(paths):
    from spur import resources
    from spur.workspace import workspace

    from .test_skill_versions import FILES, install

    config = b"policy:\n  allow_implicit_invocation: false\n"
    skill = install(paths, {**FILES, "agents/openai.yaml": config})
    person = service.save_member(
        paths.database,
        Member(name="A", role="核查", runtime="codex", model="model", skills=[skill["id"]]),
    )
    chat = service.create_chat(paths.database, Chat(member_id=person["id"]))["id"]
    for body, tools in (("你好", []), ("$sample-review", ["read_skill"]), ("问题", [])):
        service.send(
            paths.database, chat, Message(id=new_id(), revision=1, body=body, native_tools=True)
        )
        job = claim(paths)
        resources.prepare_skills(job, workspace(paths, job.session))
        assert job.tools == tools
        assert [
            t["name"] for t in bridge.handle(job.path, job.ticket, "tools/list", {})["tools"]
        ] == tools
        if tools:
            assert "read_skill" in native.prompt(job, []) and skill["id"] in native.prompt(job, [])
        else:
            assert native.prompt(job, []) == body
        finish(job)


def test_codex_native_profile_enables_live_search_shell_and_workspace_only(paths):
    from spur import codex

    paths.codex.mkdir()
    args, _, flags = codex.command(paths, paths.root, "native")
    assert 'web_search="live"' in args and "permissions.spur.network.enabled=true" in args
    assert flags["shell_tool"]
    assert not any(flags.get(key) is False for key in ("view_image", "image_generation", "js_repl"))
    spec = next(a for a in args if a.startswith("permissions.spur.filesystem="))
    assert '":workspace_roots"="write"' in spec and '":root"="deny"' in spec


def test_native_model_without_effort_uses_provider_default(paths):
    from spur import codex

    paths.codex.mkdir()
    args, _, _ = codex.command(paths, paths.root, "native", effort=None)
    assert not any(a.startswith("model_reasoning_effort=") for a in args)
    assert "project_doc_max_bytes=0" not in args


def test_native_windows_tools_are_readable_without_granting_the_entire_path(
    paths, monkeypatch, tmp_path
):
    import os

    import pytest

    from spur import codex

    if os.name != "nt":
        pytest.skip("Windows PATH")
    paths.codex.mkdir()
    install = tmp_path / "Programs"
    python = install / "Python"
    (python / "Lib" / "encodings").mkdir(parents=True)
    for name in ("python.exe", "python3.dll", "Lib/encodings/__init__.py"):
        (python / name).touch()
    shims = install / "shims"
    shims.mkdir()
    (shims / "uv.exe").touch()
    uv = install / "apps" / "uv" / "current"
    uv.mkdir(parents=True)
    (uv / "uv.exe").touch()
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, (shims, python))))
    for mode in ("off", "read", "write", "native"):
        args, env, _ = codex.command(paths, paths.root, mode)
        spec = next(a for a in args if a.startswith("permissions.spur.filesystem="))
        assert f'"{install.as_posix()}"' not in spec and shims.as_posix() not in spec
        for directory in (python, uv):
            assert (f'"{directory.as_posix()}"="read"' in spec) == (mode == "native")
        if mode == "native":
            assert str(uv) in env["PATH"].split(os.pathsep)


def test_direct_native_assignment_can_submit_real_file_without_write_output(paths, team):
    from .test_teams import invoke

    _, _, _, _, peer, _ = team
    task = post(team, "assign_task", [peer], native_tools=True)
    job = claim(paths)
    folder, records = prepare_files(paths, job.session, job.materials, True)
    job.connected(new_id(), "test", "synthetic", "test")
    job.sending()
    assert "write_output" not in job.tools
    (folder / "outputs" / "result.csv").write_text("A\n1\n")
    result = invoke(
        job, "submit_result", request_id=new_id(), task_id=task.id, body="ok", files=["result.csv"]
    )
    assert "error" not in result
    assert "limitations 只接受" not in native.prompt(job, records)


def test_native_group_uses_shared_directory_but_never_stages_private_attachments(paths, team):
    from spur import room_folders
    from spur.db import transaction

    path, key, _, _, peer, _ = team
    room_folders.provision(paths)
    with transaction(path, write=False) as db:
        grant = room_folders.binding(db, key)
    assert grant["access"] == "write"
    post(team, "message", [peer], native_tools=True)
    job = claim(paths)
    assert job.shared_cwd and job.tools == ["read_material"]
    assert "read_material" in native.prompt(job, [{"name": "test.txt"}])
    assert [s["name"] for s in bridge.handle(path, job.ticket, "tools/list", {})["tools"]] == job.tools


def test_shared_native_edit_is_recoverable_without_internal_mcp(paths, team):
    from pathlib import Path

    from spur import room_files, room_folders
    from spur.db import transaction

    path, key, *_ = team
    room_folders.provision(paths)
    with transaction(path, write=False) as db:
        folder = Path(room_folders.binding(db, key)["path"])
    draft = folder / "note.md"
    draft.write_text("old")
    post(team, "message", native_tools=True)
    job = claim(paths)
    assert job.shared_cwd and job.tools == []
    with room_files.native_directory(job) as cwd:
        assert cwd == folder
        job.connected(new_id(), "test", "synthetic", "test")
        job.sending()
        draft.write_text("new")
    job.finish("done", answer="edited")
    with transaction(path, write=False) as db:
        changes = room_files.history(db, key, job.id)
    assert len(changes) == 1 and changes[0]["path"] == "note.md"
    room_files.restore(paths, key, changes[0]["id"], 1)
    assert draft.read_text() == "old"


def test_empty_native_chat_omits_bridge_and_method_manuals(paths):
    person = service.save_member(
        paths.database,
        Member(
            name="Alex",
            role="统计",
            runtime="codex",
            model="test",
            tools=["record_finding", "inspect_tables", "write_output", "search_literature"],
        ),
    )
    path = paths.database
    chat = service.create_chat(path, Chat(member_id=person["id"]))["id"]
    service.send(path, chat, Message(id=new_id(), revision=1, body="你好", native_tools=True))
    job = claim(paths)
    assert job.tools == []
    assert bridge.handle(path, job.ticket, "tools/list", {})["tools"] == []
    assert native.prompt(job, []) == "你好"
    assert "不访问其他目录和网络" not in native.instructions(job.member)
    finish(job)
    assert service.conversation(path, chat)["turns"][0]["native_tools"] is True
    service.send(path, chat, Message(id=new_id(), revision=1, body="限制", native_tools=False))
    limited = claim(paths)
    assert limited.native is None and "inspect_tables" in limited.tools
    assert "不访问其他目录和网络" in native.instructions(limited.member)


def test_native_research_tools_require_grants_and_current_sources(paths):
    from spur import materials
    from spur.models import Access

    path = paths.database
    source = materials.upload(path, "sample.csv", b"id,value\n1,42\n")["id"]
    for grants in ([], ["record_finding", "inspect_tables"]):
        person = service.save_member(
            path,
            Member(
                name="Alex" + str(len(grants)), role="统计", runtime="codex", model="test", tools=grants
            ),
        )
        chat = service.create_chat(path, Chat(member_id=person["id"]))["id"]
        for revision, files in ((1, [source]), (2, [])):
            service.set_access(path, chat, Access(revision=revision, materials=files))
            service.send(path, chat, Message(id=new_id(), revision=revision + 1, body="核查样本"))
            job = claim(paths)
            assert job.native_tools
            expected = (
                {"record_finding", "recall_findings", "inspect_tables"} if grants and files else set()
            )
            assert set(job.tools) == expected
            listing = bridge.handle(path, job.ticket, "tools/list", {})
            assert {tool["name"] for tool in listing["tools"]} == expected
            finish(job)


def test_reconciling_a_shared_turn_checks_recorded_cwd_not_private_staging(paths, team, monkeypatch):
    from spur import room_folders, worker

    room_folders.provision(paths)
    post(team, "message", native_tools=True)
    job = claim(paths)
    assert job.shared_cwd
    job.connected(new_id(), "test", "synthetic", "test")
    job.sending()
    job.accepted(new_id())
    job.finish("unknown")
    previous = []

    def read_only(paths, request):
        previous.append(request)
        return {"status": "done", "answer": "resolved"}

    monkeypatch.setattr(worker.codex, "receipt", read_only)
    assert worker.reconcile(paths, job.id)["status"] == "done"
    assert previous[0]["shared_cwd"] == rooms.detail(paths.database, team[1])["directory"]["path"]
