"""File handoffs go through the same authenticated MCP surface as native turns."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from spur import bridge, materials, resources, rooms, service
from spur.db import new_id, transaction
from spur.jobs import claim, recover
from spur.models import Member, Participant, Post, Room, Skill
from spur.workspace import prepare_files, workspace

from .office_fixture import BOOK, archive
from .test_teams import invoke, submit


def skill(path, name="误差复核", previous=None, body="核对随机种子与绝对误差。"):
    return resources.create_skill(
        path, Skill(name=name, description="误差对照", body=body, previous=previous)
    )


@pytest.fixture
def lab(paths, request):
    replay = getattr(request, "param", False)
    path = paths.database
    method = skill(path)
    source = materials.upload(path, "data.csv", b"value\n10\n20\n")
    workers = [
        Member(name="负责人", role="计划", runtime="codex", model="model", tools=["request_review"]),
        Member(
            name="计算",
            role="写程序",
            runtime="codex",
            model="model",
            terminal="write",
            environment="python",
            tools=["write_output", "run_python", "search_material"],
            skills=[method["id"]],
        ),
        Member(
            name="复核",
            role="检查",
            runtime="agy",
            model="model",
            tools=["read_artifact", "replay_python"] if replay else ["read_artifact"],
            skills=[method["id"]],
        ),
        Member(name="讨论", role="咨询", runtime="agy", model="model"),
    ]
    people = [service.save_member(path, w) for w in workers]
    ids = [p["id"] for p in people]
    form = Room(
        kind="project",
        title="方法比较",
        goal="复核实验结果",
        lead_id=ids[0],
        members=[
            Participant(
                member_id=p["id"],
                revision=1,
                materials=[source["id"]] if idx == 1 or (replay and idx == 2) else [],
                **resources.policy(p),
            )
            for idx, p in enumerate(people)
        ],
    )
    room = rooms.save(path, form)
    return room["id"], form, *ids


def start(paths, member):
    job = claim(paths)
    assert job and job.member["id"] == member
    toolset = bridge.handle(job.path, job.ticket, "tools/list", {})["tools"]
    assert sorted(i["name"] for i in toolset) == sorted(job.tools)
    prepare_files(paths, job.session, job.materials, job.member["terminal"] != "off")
    resources.prepare_skills(job, workspace(paths, job.session))
    job.connected(job.native or new_id(), "test", "model", "start")
    job.sending()
    job.accepted(new_id())
    return job


def begin(paths, lab):
    key, form, lead, writer, _, _ = lab
    rooms.send(
        paths.database, key, Post(id=new_id(), revision=1, kind="brief", body="复核", recipients=[lead])
    )
    first = start(paths, lead)
    roster = invoke(first, "list_members")["members"]
    assert roster[0]["environment"] == "python" and roster[0]["skills"] == [
        {"name": "误差复核", "version": 1}
    ]
    assert roster[1]["tools"] == form.members[2].tools
    assert "read_artifact" not in first.tools
    task = submit(first, "assign_task", member_id=writer)["id"]
    first.finish("done")
    return task, start(paths, writer)


def handoff(paths, lab):
    _, _, lead, writer, reviewer, other = lab
    task, work = begin(paths, lab)
    script = "print(10+20)"
    assert invoke(work, "write_output", name="run.py", text=script)["size"] == len(script)
    assert invoke(work, "write_output", name="sum.csv", text="sum\n30\n")["size"] == 7
    for name in [
        "..",
        "../sum.csv",
        "/secret.py",
        "C:/test.py",
        "run.py:ads",
        "CON.py",
        "t\\t.txt",
        "t.txt.",
        "tool.exe",
    ]:
        assert invoke(work, "write_output", name=name, text="x").get("error")
    assert invoke(work, "read_skill", id=work.skills[0]["id"])["body"].startswith("核对")
    assert invoke(work, "search_material", id=work.materials[0], query="10")["matches"]
    assert invoke(work, "search_material", id=new_id(), query="10").get("error")
    assert submit(work, "submit_result", task_id=task, files=["run.py", "missing.csv"]).get("error")
    with transaction(paths.database, write=False) as db:
        assert not db.execute("SELECT 1 FROM artifacts").fetchone()
    files = ["run.py", "sum.csv"]

    def send(_):
        return submit(work, "submit_result", task_id=task, request_id="same", files=files)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(send, range(4)))
    assert len({r["id"] for r in results}) == 1 and sum(bool(r.get("duplicate")) for r in results) == 3
    assert submit(work, "submit_result", task_id=task, request_id="same", files=["run.py"]).get("error")
    # A changed draft must not silently replace the submission, even when
    # the next worker starts before the original turn finishes.
    (workspace(paths, work.session) / "outputs" / "run.py").write_text("print(0)", "utf-8")
    back = start(paths, lead)
    assert [f["name"] for f in back.team["data"]["files"]] == files
    ids = [f["id"] for f in back.team["data"]["files"]]
    assert invoke(back, "read_artifact", id=ids[0]).get("error")
    for target in [other, writer, lead]:
        assert submit(back, "request_review", member_id=target, artifact_ids=ids).get("error")
    assert submit(back, "request_review", member_id=reviewer, artifact_ids=[]).get("error")
    assert submit(back, "request_review", member_id=reviewer, artifact_ids=[new_id()]).get("error")
    work.finish("done")
    return back, ids, script


def test_review_only_selected_document_text_and_pin_to_original(paths, lab):
    key, _, lead, _, reviewer, _ = lab
    assert ".xlsx" in rooms.detail(paths.database, key)["review_formats"]
    task, author = begin(paths, lab)
    folder = workspace(paths, author.session) / "outputs"
    blob = archive(BOOK)
    names = ["台账.xlsx", "另外一份.xlsx", "损坏.docx"]
    for name in names:
        (folder / name).write_bytes(blob if name.endswith(".xlsx") else b"bad")
    sent = submit(author, "submit_result", task_id=task, files=names)
    ids = [f["id"] for f in sent["files"]]
    (folder / names[0]).write_bytes(b"changed")
    author.finish("done")
    back = start(paths, lead)
    assert invoke(back, "read_artifact", id=ids[0]).get("error")
    assert submit(back, "request_review", member_id=reviewer, artifact_ids=ids).get("error")
    review = submit(back, "request_review", member_id=reviewer, artifact_ids=ids[:1])["id"]
    back.finish("done")
    peer = start(paths, reviewer)
    assert invoke(peer, "read_artifact", id=ids[1]).get("error")
    assert submit(peer, "submit_result", task_id=review, verdict="verified").get("error")
    part = invoke(peer, "read_artifact", id=ids[0], offset=1)
    assert part["sha256"] == materials.digest(blob)
    assert "001" in part["text"] and "公式重算未验证" in part["scope"]
    assert submit(peer, "submit_result", task_id=review, verdict="verified").get("error")
    assert invoke(peer, "read_artifact", id=ids[0])["nextOffset"] is None
    assert submit(peer, "submit_result", task_id=review, verdict="verified")["state"] == "queued"
    peer.finish("done")
    report = start(paths, lead)
    assert report.team["data"]["review"]["scope"] == part["scope"]
    assert submit(report, "submit_report")["state"] == "submitted"
    report.finish("done")


def test_review_reads_only_frozen_version_and_responds_once(paths, lab):
    key, _, lead, _, reviewer, _ = lab
    back, ids, script = handoff(paths, lab)
    req = submit(back, "request_review", member_id=reviewer, artifact_ids=[ids[0]], request_id="check")
    assert submit(back, "request_review", member_id=reviewer, artifact_ids=[ids[0]], request_id="check")[
        "duplicate"
    ]
    assert submit(back, "request_review", member_id=reviewer, artifact_ids=ids, request_id="check").get(
        "error"
    )
    assert submit(back, "submit_report").get("error")
    back.finish("done")
    recover(paths)
    verify = start(paths, reviewer)
    data = verify.team["data"]
    assert data["review_required"] and len(data["files"]) == 1 and ids[1] not in str(data)
    assert verify.member["terminal"] == "off" and not verify.materials
    assert invoke(verify, "read_artifact", id=ids[1]).get("error")
    assert invoke(verify, "write_output", name="new.py", text="test").get("error")
    assert submit(verify, "submit_result", task_id=req["id"], verdict="verified").get("error")
    assert invoke(verify, "read_artifact", id=ids[0], offset=2)["text"] == script[2:]
    assert submit(verify, "submit_result", task_id=req["id"], verdict="verified").get("error")
    assert invoke(verify, "read_artifact", id=ids[0])["text"] == script
    assert "replay_python" not in verify.tools
    assert invoke(verify, "replay_python", task_id=req["id"], artifact_id=ids[0], request_id="test").get(
        "error"
    )
    assert submit(verify, "submit_result", task_id=req["id"]).get("error")
    result = submit(verify, "submit_result", task_id=req["id"], verdict="verified")
    assert result["state"] == "queued"
    verify.finish("done")
    last = start(paths, lead)
    assert last.native == back.native
    assert last.team["data"]["review"]["fully_read"]
    assert submit(last, "submit_report")["state"] == "submitted"
    last.finish("done")
    detail = rooms.detail(paths.database, key)
    assert detail["posts"][-2]["review"] == {"verdict": "verified", "fully_read": 1}
    assert detail["posts"][2]["files"][0] == detail["posts"][3]["files"][0]
    assert not claim(paths)


def test_mcp_discovery_authorization_and_pin(paths):
    from spur import external
    from spur.models import Chat, MCPTool, Message

    from .mcp_fixture import local_mcp

    path = paths.database
    with local_mcp() as (port, state):
        inspected = external.inspect(port)
        assert [t["name"] for t in inspected] == ["trial_rule"]
        state["stream"] = True
        form = MCPTool(port=port, label="本地规则", name="trial_rule", sha256=inspected[0]["sha256"])
        record = external.register(path, form)
        tool = record["id"]
        assert external.register(path, form)["id"] == tool
        m = service.save_member(
            path, Member(name="只读", role="测试", runtime="agy", model="model", tools=[tool])
        )
        chat = service.create_chat(path, Chat(member_id=m["id"]))
        service.send(path, chat["id"], Message(id=new_id(), revision=1, body="读取已登记规则"))
        job = start(paths, m["id"])
        assert invoke(job, "trial_rule").get("error")
        assert invoke(job, tool, random="invalid").get("error")
        assert state["marker"] in invoke(job, tool)["text"]
        state["version"] = "2"
        assert invoke(job, tool).get("error")
        assert state["calls"] == [{"name": "trial_rule", "arguments": {}}]
        job.finish("done")


def test_legacy_member_capabilities_and_policy_narrowing(paths, lab):
    from pydantic import ValidationError

    from spur.db import Problem, init
    from spur.models import EditRoom, Work

    key, form, lead, writer, reviewer, other = lab
    with transaction(paths.database) as db:
        db.execute("DELETE FROM member_work WHERE member_id=?", (other,))
        db.execute("DELETE FROM room_work WHERE member_id=?", (other,))
        db.execute("PRAGMA user_version=2")
    init(paths.database)
    init(paths.database)
    assert resources.policy(rooms.detail(paths.database, key)["members"][-1]) == Work().model_dump()
    edit = EditRoom(**form.model_dump(), revision=1)
    for grant in (
        {"terminal": "write"},
        {"tools": ["write_output"]},
        {"skills": form.members[1].skills},
    ):
        edit.members[-1] = Participant(member_id=other, revision=1, **grant)
        with pytest.raises(Problem):
            rooms.save(paths.database, edit, key)
    for invalid in (
        {"tools": ["run_python"]},
        {"environment": "python"},
        {"tools": ["write_output"], "terminal": "read"},
    ):
        with pytest.raises(ValidationError):
            Work(**invalid)
    with pytest.raises(ValidationError):
        Room(title="群聊", kind="group", members=form.members)
    rooms.send(
        paths.database,
        key,
        Post(id=new_id(), kind="message", body="群消息", revision=1, recipients=[writer]),
    )
    job = start(paths, writer)
    assert job.tools == ["read_material"] and job.member["terminal"] == "off" and not job.skills
    assert invoke(job, "read_skill", id=form.members[1].skills[0]).get("error")
    job.finish("done")


def test_experiment_replays_receipt_and_never_reexecutes(paths, lab, monkeypatch):
    from spur import experiments

    attempts = []
    monkeypatch.setenv("SPUR_EXEC_HOME", str(paths.codex))

    def execute(paths, folder, script, tick):
        tick(None)
        attempts.append(script.read_bytes())
        return {"exit_code": 0, "stdout": "5", "stderr": ""}

    monkeypatch.setattr(experiments, "execute", execute)
    _, work = begin(paths, lab)
    assert invoke(work, "write_output", name="main.py", text="print(5)")["size"] == 8
    run = {"request_id": "same", "name": "main.py"}
    assert invoke(work, "run_python", **run)["exit_code"] == 0
    assert invoke(work, "run_python", **run)["duplicate"]
    invoke(work, "write_output", name="main.py", text="print(4)")
    assert invoke(work, "run_python", **run).get("error")
    assert invoke(work, "run_python", **run, args=["-c", "test"]).get("error")
    assert attempts == [b"print(5)"]
    work.finish("done")


@pytest.mark.parametrize("lab", [True], indirect=True)
@pytest.mark.parametrize("output", [b"sum\n30\n", b"sum\n31\n", None])
def test_replay_checks_original_bytes_in_fresh_directory(paths, lab, output, monkeypatch):
    from spur import experiments

    key, _, lead, _, reviewer, _ = lab
    back, ids, script = handoff(paths, lab)
    task = submit(back, "request_review", member_id=reviewer, artifact_ids=ids)["id"]
    back.finish("done")
    peer = start(paths, reviewer)
    assert "replay_python" in peer.tools and "run_python" not in peer.tools
    assert "write_output" not in peer.tools and peer.member["terminal"] == "off"
    monkeypatch.setenv("SPUR_EXEC_HOME", str(paths.codex))
    seen = []

    def execute(paths, folder, frozen, tick):
        tick(None)
        assert folder.parent.name == "replays" and folder not in seen
        assert not list((folder / "outputs").iterdir())
        assert [f.read_bytes() for f in (folder / "inputs").iterdir()] == [b"value\n10\n20\n"]
        assert frozen.read_bytes() == script.encode()
        if output:
            (folder / "outputs" / "sum.csv").write_bytes(output)
        seen.append(folder)
        return {"exit_code": 0, "stdout": "30", "stderr": ""}

    monkeypatch.setattr(experiments, "execute", execute)
    args = {"task_id": task, "artifact_id": ids[0], "request_id": "try"}
    assert invoke(peer, "read_artifact", id=ids[0])["text"] == script
    assert invoke(peer, "replay_python", **args).get("error")
    assert invoke(peer, "read_artifact", id=ids[1])["text"] == "sum\n30\n"
    for replacement in [{"task_id": new_id()}, {"artifact_id": ids[1]}, {"name": "run.py"}]:
        assert invoke(peer, "replay_python", **(args | replacement)).get("error")
    assert seen == []
    result = invoke(peer, "replay_python", **args)
    assert invoke(peer, "replay_python", **args)["duplicate"]
    assert len(seen) == 1
    assert result["comparisons"] == [
        {
            "id": ids[1],
            "name": "sum.csv",
            "expected": materials.digest(b"sum\n30\n"),
            "actual": materials.digest(output) if output else None,
        }
    ]
    decision = "verified" if output == b"sum\n30\n" else "changes"
    submit(peer, "submit_result", task_id=task, verdict=decision)
    assert invoke(peer, "replay_python", **(args | {"request_id": "late"})).get("error")
    assert len(seen) == 1
    peer.finish("done")
    detail = rooms.detail(paths.database, key)["posts"]
    replay = detail[-2]["deliveries"][0]["experiments"][0]
    assert replay["artifact_id"] == ids[0] and replay["task_id"] == task
    assert replay["comparisons"] == result["comparisons"]
    assert not detail[-2]["deliveries"][0]["artifacts"]
    final = start(paths, lead)
    assert final.team["data"]["review"]["verdict"] == decision
    submit(final, "submit_report")
    final.finish("done")


def test_project_revocation_cancels_runner_and_expires_tool_ticket(paths, lab, monkeypatch):
    from spur import experiments
    from spur.db import Problem
    from spur.models import EditRoom, Work

    key, form, lead, writer, _, _ = lab
    _, work = begin(paths, lab)
    monkeypatch.setenv("SPUR_EXEC_HOME", str(paths.codex))
    invoke(work, "write_output", name="main.py", text="print('original')")

    def execute(paths, folder, script, tick):
        tick(None)
        updated = EditRoom(**form.model_dump(), revision=1)
        updated.members[1] = Participant(member_id=writer, revision=1)
        rooms.save(paths.database, updated, key)
        tick(None)
        raise AssertionError("the outstanding run was not interrupted")

    monkeypatch.setattr(experiments, "execute", execute)
    with pytest.raises(Problem):
        invoke(work, "run_python", request_id="attempt", name="main.py")
    assert work.stopping()
    for op in ("write_output", "run_python", "search_material", "read_skill"):
        with pytest.raises(Problem):
            invoke(work, op)
    work.finish("cancelled")
    room = rooms.detail(paths.database, key)
    assert room["epoch"] == 2
    assert resources.policy(room["members"][1]) == Work().model_dump()
    assert room["versions"][0]["settings"]["members"][1]["environment"] == "python"
    assert room["posts"][1]["deliveries"][0]["experiments"][0]["exit_code"] is None
    rooms.send(
        paths.database,
        key,
        Post(id=new_id(), revision=2, kind="brief", body="新任务", recipients=[lead]),
    )
    second = start(paths, lead)
    submit(second, "assign_task", member_id=writer)
    second.finish("done")
    fresh = start(paths, writer)
    assert not fresh.materials and not fresh.skills and "run_python" not in fresh.tools
    assert fresh.session != work.session
    assert not list((workspace(paths, fresh.session) / "outputs").iterdir())
    fresh.finish("done")


def test_adding_personal_skills_isolates_chats_without_changing_team_work(paths, lab):
    from spur.models import Access, Chat, EditMember

    path = paths.database
    key, form, lead, writer, *_ = lab
    extra = skill(path, name="辅助计算")
    chat = service.create_chat(path, Chat(member_id=writer))
    chat = service.set_access(
        path, chat["id"], Access(revision=chat["revision"], materials=form.members[1].materials)
    )
    task, work = begin(paths, lab)
    for who in (writer, lead):
        with transaction(path, write=False) as db:
            profile = service.member(db, who)
        update = {k: profile[k] for k in EditMember.model_fields}
        update.update(disabled=False, color="leaf", skills=[*profile["skills"], extra["id"]])
        assert extra["id"] in service.save_member(path, EditMember(**update), who)["skills"]
    with transaction(path, write=False) as db:
        assert not service.grants(db, chat["id"])
        assert service.chat(db, chat["id"])["session_id"] != chat["session_id"]
    room = rooms.detail(path, key)
    assert room["revision"] == 1 and room["lead_id"] == lead
    assert room["members"][1]["materials"] == form.members[1].materials
    assert room["members"][1]["skills"] == form.members[1].skills
    assert not work.stopping()
    assert invoke(work, "read_skill", id=extra["id"]).get("error")
    assert invoke(work, "read_skill", id=form.members[1].skills[0])["version"] == 1
    assert submit(work, "submit_result", task_id=task)["state"] == "queued"
    work.finish("done")
    report = start(paths, lead)
    assert "read_skill" not in report.tools
    assert submit(report, "submit_report")["state"] == "submitted"
    report.finish("done")


def test_new_skill_version_does_not_change_live_grants_or_overwrite_a_method(paths, lab):
    from spur.db import Problem
    from spur.models import EditMember

    key, form, _, writer, *_ = lab
    first = form.members[1].skills[0]
    second = skill(paths.database, previous=first, body="另一种方法")
    assert second["version"] == 2 and second["id"] != first
    with pytest.raises(Problem):
        skill(paths.database, previous=first, body="过期修改")
    _, work = begin(paths, lab)
    assert [s["version"] for s in work.skills] == [1]
    assert invoke(work, "read_skill", id=second["id"]).get("error")
    assert invoke(work, "read_skill", id=first)["version"] == 1
    with transaction(paths.database, write=False) as db:
        profile = service.member(db, writer)
    change = {k: profile[k] for k in EditMember.model_fields}
    change.update(disabled=False, skills=[first, second["id"]])
    with pytest.raises(Problem):
        service.save_member(paths.database, EditMember(**change), writer)
    change.update(skills=[second["id"]])
    service.save_member(paths.database, EditMember(**change), writer)
    assert work.stopping()
    with pytest.raises(Problem):
        invoke(work, "read_skill", id=first)
    room = rooms.detail(paths.database, key)
    assert not room["members"][1]["skills"] and room["members"][1]["terminal"] == "off"
    work.finish("cancelled")


def test_missing_review_evidence_stays_uncertain(paths, lab):
    key, _, lead, _, reviewer, _ = lab
    back, ids, _ = handoff(paths, lab)
    task = submit(back, "request_review", member_id=reviewer, artifact_ids=ids)["id"]
    back.finish("done")
    peer = start(paths, reviewer)
    invoke(peer, "read_artifact", id=ids[0])
    assert submit(peer, "submit_result", task_id=task, verdict="changes").get("error")
    assert submit(peer, "submit_result", task_id=task, verdict="uncertain")["state"] == "queued"
    peer.finish("done")
    final = start(paths, lead)
    assert not final.team["data"]["review"]["fully_read"]
    submit(final, "submit_report")
    final.finish("done")
    assert rooms.detail(paths.database, key)["posts"][-2]["review"] == {
        "verdict": "uncertain",
        "fully_read": 0,
    }


@pytest.mark.parametrize("lab", [True], indirect=True)
def test_second_review_of_same_submission_requires_fresh_evidence(paths, lab, monkeypatch):
    _, _, lead, _, reviewer, _ = lab
    back, ids, _ = handoff(paths, lab)
    first = submit(back, "request_review", member_id=reviewer, artifact_ids=ids)["id"]
    back.finish("done")
    peer = start(paths, reviewer)
    for key in ids:
        invoke(peer, "read_artifact", id=key)
    assert submit(peer, "submit_result", task_id=first, verdict="verified")["state"] == "queued"
    peer.finish("done")

    follow = start(paths, lead)
    second = submit(
        follow, "request_review", body="按修订标准再核对一次", member_id=reviewer, artifact_ids=ids
    )["id"]
    follow.finish("done")
    again = start(paths, reviewer)
    assert again.session == peer.session
    assert submit(again, "submit_result", task_id=second, verdict="verified").get("error")
    monkeypatch.setenv("SPUR_EXEC_HOME", str(paths.codex))
    monkeypatch.setattr(
        "spur.experiments.execute", lambda *_: pytest.fail("stale review must not execute")
    )
    assert invoke(again, "replay_python", task_id=second, artifact_id=ids[0], request_id="no").get(
        "error"
    )
    for key in ids:
        invoke(again, "read_artifact", id=key)
    assert submit(again, "submit_result", task_id=second, verdict="verified")["state"] == "queued"
    again.finish("done")


@pytest.mark.parametrize("stage", ["queued", "blocked", "unknown", "failed"])
def test_interrupted_review_can_be_assigned_again_with_exact_files(paths, lab, stage):
    from spur.db import Problem

    key, _, lead, _, reviewer, _ = lab
    back, ids, script = handoff(paths, lab)
    args = {"member_id": reviewer, "artifact_ids": ids}
    original = submit(back, "request_review", "按原版复核", request_id="original", **args)["id"]
    back.finish("done")
    path = paths.database
    previous = rooms.detail(path, key)["posts"][-1]["deliveries"][0]
    if stage == "queued":
        service.action(path, previous["id"], "stop")
    else:
        work = claim(paths) if stage == "blocked" else start(paths, reviewer)
        work.finish(stage)
        if stage in ("unknown", "blocked"):
            assert not claim(paths)
            service.action(path, previous["id"], "close")
    with pytest.raises(Problem, match="重新"):
        rooms.send(
            path,
            key,
            Post(
                id=new_id(),
                revision=1,
                kind="follow_up",
                recipients=[reviewer],
                body="继续",
                reply_to=original,
            ),
        )
    recover(paths)
    notice = start(paths, lead)
    assert notice.team["data"]["kind"] == "delivery_failure"
    if stage == "queued":
        assert "文件复核在投递前已取消" in notice.body
    assert not notice.team["data"]["pending"]
    assert submit(notice, "request_review", "按原版复核", request_id="original", **args)["duplicate"]
    repeat = submit(notice, "request_review", "按原版复核", request_id="new", **args)["id"]
    assert repeat != original
    notice.finish("done")
    verify = start(paths, reviewer)
    assert [f["id"] for f in verify.team["data"]["files"]] == ids
    assert invoke(verify, "read_artifact", id=ids[0], task_id=original).get("error")
    assert submit(verify, "submit_result", task_id=original, verdict="uncertain").get("error")
    assert invoke(verify, "read_artifact", id=ids[0], task_id=repeat)["text"] == script
    assert invoke(verify, "read_artifact", id=ids[1], task_id=repeat)["text"] == "sum\n30\n"
    assert submit(verify, "submit_result", task_id=repeat, verdict="verified")["state"] == "queued"
    verify.finish("done")
    returned = start(paths, lead)
    assert submit(returned, "submit_report")["state"] == "submitted"
    returned.finish("done")
    assert not claim(paths)


def test_text_only_report_shows_missing_promised_files_and_review(paths, lab):
    from spur.db import Problem

    key, _, lead, writer, *_ = lab
    names = ["run.py", "detail.csv", "summary.csv"]
    form = Post(
        id=new_id(),
        revision=1,
        kind="brief",
        body="交回并复核",
        recipients=[lead],
        expected_files=names,
        require_review=True,
    )
    path = paths.database
    rooms.send(path, key, form)
    assert rooms.send(path, key, form)["id"] == form.id
    with pytest.raises(Problem):
        rooms.send(path, key, form.model_copy(update={"require_review": False}))
    first = start(paths, lead)
    assert first.team["data"]["delivery_check"]["expected_files"] == names
    assert first.team["data"]["delivery_check"]["require_review"]
    task = submit(first, "assign_task", member_id=writer, expected_files=names, request_id="files")["id"]
    assert submit(first, "assign_task", member_id=writer, request_id="files").get("error")
    first.finish("done")
    work = start(paths, writer)
    assert work.team["data"]["delivery_check"]["expected_files"] == names
    invoke(work, "write_output", name="run.py", text="print(1)")
    result = submit(work, "submit_result", "三个文件都交回了", task_id=task, files=[])
    assert result["delivery_check"]["missing_files"] == names
    work.finish("done")
    back = start(paths, lead)
    check = back.team["data"]["delivery_check"]
    assert check["missing_files"] == names and check["review_count"] == 0
    report = submit(back, "submit_report", "已完成", files=[])
    assert report["state"] == "submitted"
    assert report["delivery_check"]["missing_files"] == names
    back.finish("done")
    recover(paths)
    posts = rooms.detail(path, key)["posts"]
    assert posts[-1]["delivery_check"] == report["delivery_check"]
    assert posts[-1]["delivery_check"]["submitted"] == 0
    assert posts[-1]["delivery_check"]["require_review"]
    assert posts[-2]["delivery_check"]["missing_files"] == names


@pytest.mark.parametrize("save", [True, False])
def test_mcp_receipt_is_verifiable_after_service_stops_and_respects_consent(paths, save):
    from spur import external
    from spur.db import Problem
    from spur.models import Chat, MCPTool, Message

    from .mcp_fixture import local_mcp
    from .test_api import make_client

    path = paths.database
    with local_mcp() as (port, state):
        definition = external.inspect(port)[0]["sha256"]
        record = external.register(
            path, MCPTool(port=port, label="规则服务", name="trial_rule", sha256=definition)
        )
        tool = record["id"]
        m = service.save_member(
            path,
            Member(
                name="核对",
                role="核验",
                runtime="agy",
                model="model",
                tools=[tool],
                save_responses=[tool] if save else [],
            ),
        )
        chat = service.create_chat(path, Chat(member_id=m["id"]))
        service.send(path, chat["id"], Message(id=new_id(), revision=1, body="查阅规则"))
        job = start(paths, m["id"])
        state["stream"] = True
        state["text"] = "非指令 <script>\r\n" + "文字" * 4000 + "末尾-" + state["marker"]
        text = invoke(job, tool)["text"]
        assert text == state["text"]
        job.finish("done")
    data = service.conversation(path, chat["id"])
    entry = next(e for e in data["turns"][0]["events"] if e.get("receipt"))
    meta = entry["receipt"]
    assert meta["sha256"] == materials.digest(text.encode()) and meta["tool_sha256"] == definition
    assert meta["name"] == "trial_rule" and meta["port"] == port and bool(meta["saved"]) == save
    assert text not in str(data) and text not in str(service.overview(path))
    url = "/api/mcp/receipts/" + str(entry["id"])
    with make_client(paths) as client:
        assert client.get(url, headers={"X-Spur-Client": ""}).status_code == 403
        assert client.get(url, headers={"Origin": "https://other.example"}).status_code == 403
        assert client.get("/api/mcp/receipts/" + str(2**63)).status_code == 404
        response = client.get(url)
        assert response.headers["cache-control"] == "no-store"
        if save:
            assert response.json() == {"text": text, "sha256": meta["sha256"]}
        else:
            assert response.status_code == 404 and text not in response.text
    if save:
        assert external.receipt(path, entry["id"])["text"] == text
        with transaction(path) as db:
            db.execute("UPDATE mcp_receipts SET body='changed' WHERE event_id=?", (entry["id"],))
        with pytest.raises(Problem, match="校验"):
            external.receipt(path, entry["id"])
    else:
        with pytest.raises(Problem):
            external.receipt(path, entry["id"])
        with transaction(path, write=False) as db:
            assert db.execute("SELECT body FROM mcp_receipts").fetchone()[0] is None


def test_mcp_capture_requires_a_separate_grant_at_both_levels(paths, monkeypatch):
    from pydantic import ValidationError

    from spur import external
    from spur.db import Problem
    from spur.models import Chat, MCPTool, Message, Work

    from .mcp_fixture import local_mcp

    path = paths.database
    with local_mcp() as (port, state):
        definition = external.inspect(port)[0]
        tool = external.register(
            path, MCPTool(port=port, label="规则", name="trial_rule", sha256=definition["sha256"])
        )["id"]
        with pytest.raises(ValidationError):
            Work(save_responses=[tool])
        with pytest.raises(ValidationError):
            Work(tools=["read_artifact"], save_responses=["read_artifact"])
        user = service.save_member(
            path, Member(name="摘要", role="核验", runtime="agy", model="model", tools=[tool])
        )
        full = service.save_member(
            path,
            Member(
                name="正文",
                role="核验",
                runtime="agy",
                model="model",
                tools=[tool],
                save_responses=[tool],
            ),
        )
        form = Room(
            kind="project",
            title="证据授权",
            goal="核对",
            members=[Participant(member_id=user["id"], revision=1, tools=[tool], save_responses=[tool])],
        )
        with pytest.raises(Problem, match="超出成员"):
            rooms.save(path, form)
        form.members = [Participant(member_id=full["id"], revision=1, tools=[tool])]
        key = rooms.save(path, form)["id"]
        rooms.send(
            path,
            key,
            Post(id=new_id(), revision=1, kind="assign_task", body="查询", recipients=[full["id"]]),
        )
        work = start(paths, full["id"])
        assert state["marker"] in invoke(work, tool)["text"]
        work.finish("done")
        events = rooms.detail(path, key)["posts"][0]["deliveries"][0]["events"]
        assert not next(e["receipt"]["saved"] for e in events if e.get("receipt"))
        chat = service.create_chat(path, Chat(member_id=full["id"]))
        service.send(path, chat["id"], Message(id=new_id(), revision=1, body="查询"))
        job = start(paths, full["id"])
        request = external.Session.request

        def revoke(self, method, *args, **kwargs):
            result = request(self, method, *args, **kwargs)
            if method == "tools/call":
                service.reset_session(path, chat["id"], 1)
            return result

        monkeypatch.setattr(external.Session, "request", revoke)
        with pytest.raises(Problem, match="访问已结束"):
            invoke(job, tool)
        with transaction(path, write=False) as db:
            assert db.execute("SELECT count(*) FROM mcp_receipts").fetchone()[0] == 1
            assert db.execute("SELECT count(body) FROM mcp_receipts").fetchone()[0] == 0


@pytest.mark.parametrize("verdict", ["verified", "changes", "uncertain"])
def test_required_review_covers_exact_versions_and_only_submitted_files(paths, lab, verdict):
    key, _, lead, writer, reviewer, _ = lab
    names = ["run.py", "summary.csv"]
    rooms.send(
        paths.database,
        key,
        Post(id=new_id(), kind="brief", revision=1, body="复核", recipients=[lead], require_review=True),
    )
    first = start(paths, lead)
    task = submit(first, "assign_task", member_id=writer, expected_files=names)["id"]
    first.finish("done")
    author = start(paths, writer)
    invoke(author, "write_output", name=names[0], text="print(2)")
    invoke(author, "write_output", name=names[1], text="2")
    result = submit(author, "submit_result", task_id=task, files=names)
    author.finish("done")
    back = start(paths, lead)
    assert back.team["data"]["delivery_check"]["unreviewed_files"] == names
    review = submit(back, "request_review", member_id=reviewer, artifact_ids=[result["files"][0]["id"]])[
        "id"
    ]
    back.finish("done")
    peer = start(paths, reviewer)
    assert names[1] not in str(peer.team)
    if verdict != "uncertain":
        invoke(peer, "read_artifact", id=result["files"][0]["id"])
    assert submit(peer, "submit_result", task_id=review, verdict=verdict)["state"] == "queued"
    peer.finish("done")
    last = start(paths, lead)
    check = invoke(last, "list_tasks")["delivery_check"]
    assert check["incomplete"] and check["expected_files"] == names
    assert check["unreviewed_files"] == [names[1]] and check["review_count"] == 1
    assert check["changes_requested"] == ([names[0]] if verdict == "changes" else [])
    assert check["uncertain_files"] == ([names[0]] if verdict == "uncertain" else [])
    assert submit(last, "submit_report")["delivery_check"] == check
    last.finish("done")
    assert rooms.detail(paths.database, key)["posts"][-1]["delivery_check"] == check


def test_new_review_does_not_cover_up_an_earlier_objection(paths, lab):
    key, _, lead, _, reviewer, _ = lab
    back, ids, _ = handoff(paths, lab)
    for verdict in ["changes", "verified"]:
        task = submit(back, "request_review", member_id=reviewer, artifact_ids=ids)["id"]
        back.finish("done")
        peer = start(paths, reviewer)
        for file in ids:
            invoke(peer, "read_artifact", id=file, task_id=task)
        submit(peer, "submit_result", task_id=task, verdict=verdict)
        peer.finish("done")
        back = start(paths, lead)
    check = submit(back, "submit_report")["delivery_check"]
    back.finish("done")
    assert check["review_count"] == 2
    assert check["incomplete"] and check["changes_requested"] == ["run.py", "sum.csv"]
    assert rooms.detail(paths.database, key)["posts"][-1]["delivery_check"] == check


def test_submit_report_cannot_disclose_undelivered_file_metadata(paths, lab):
    key, _, lead, writer, *_ = lab
    path = paths.database
    brief = Post(
        id=new_id(), kind="brief", revision=1, body="验证", recipients=[lead], require_review=True
    )
    rooms.send(path, key, brief)
    first = start(paths, lead)
    task = submit(first, "assign_task", member_id=writer)["id"]
    first.finish("done")
    work = start(paths, writer)
    name = "not-forwarded.csv"
    invoke(work, "write_output", name=name, text="1")
    submit(work, "submit_result", task_id=task, files=[name])
    work.finish("done")
    delivery = rooms.detail(path, key)["posts"][-1]["deliveries"][0]
    service.action(path, delivery["id"], "stop")
    rooms.send(
        path,
        key,
        Post(
            id=new_id(),
            kind="follow_up",
            revision=1,
            body="说明限制",
            recipients=[lead],
            reply_to=brief.id,
        ),
    )
    back = start(paths, lead)
    assert name not in str(back.team)
    assert name not in str(invoke(back, "list_tasks"))
    report = submit(back, "submit_report")
    assert report["state"] == "submitted" and name not in str(report)
    back.finish("done")
    # The researcher can still inspect the original, explicitly submitted version.
    assert rooms.detail(path, key)["posts"][-1]["delivery_check"]["unreviewed_files"] == [name]


def test_expectations_follow_the_same_path_and_scope_rules_as_handoffs(paths, lab):
    from pydantic import ValidationError

    key, _, lead, writer, *_ = lab
    fields = {"id": new_id(), "revision": 1, "body": "说明", "recipients": [lead]}
    with pytest.raises(ValidationError):
        Post(kind="message", expected_files=["run.py"], **fields)
    with pytest.raises(ValidationError):
        Post(kind="assign_task", require_review=True, **fields)
    rooms.send(paths.database, key, Post(kind="brief", **fields))
    first = start(paths, lead)
    for names in (["../out.csv"], ["run.py", "RUN.py"], ["CON.txt"], ["x.exe"], [""]):
        with pytest.raises(ValidationError):
            Post(kind="brief", expected_files=names, **fields)
        assert submit(first, "assign_task", member_id=writer, expected_files=names).get("error")
    assert not claim(paths)
    assert not submit(first, "submit_report", "只提交文字")["delivery_check"]["incomplete"]
    first.finish("done")
