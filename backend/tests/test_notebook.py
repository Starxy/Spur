"""A finding is private working context, not a formal team delivery."""

import pytest

from spur import materials, resources, rooms, service
from spur.db import Problem, new_id, transaction
from spur.models import Access, Member, Message, Participant, Post, Room

from .test_goals import continue_form
from .test_literature import desk
from .test_teams import invoke, submit
from .test_work import start

TOOLS = ["record_finding", "search_literature"]


def record(job, kind="finding", body="不支持扩大样本", request_id="entry", **kwargs):
    return invoke(job, "record_finding", request_id=request_id, kind=kind, body=body, **kwargs)


def test_grounded_record_with_retry_and_negative_observations(paths):
    job, ids, chat = desk(paths, {"preprint.txt": "x x with one matching result."}, TOOLS)
    assert "recall_findings" in job.tools
    assert "error" in record(job)
    assert "error" in record(job, material_id=ids[0], quote="x")
    assert "error" in record(job, material_id=ids[0], quote="invented")
    assert "error" in record(job, material_id=ids[0], quote="with", receipt=new_id())
    args = {"material_id": ids[0], "quote": "one matching result", "next_step": "核对编号"}
    first = record(job, "counterexample", **args)
    assert record(job, "counterexample", **args) == {"id": first["id"], "duplicate": True}
    assert "error" in record(job, "finding", **args)
    result = invoke(job, "search_literature", terms=["matching"])
    assert "error" in record(job, "negative", request_id="x", receipt=result["receipt"], hit=2)
    second = record(job, "negative", request_id="x", receipt=result["receipt"], hit=1)
    retrieved = invoke(job, "recall_findings", query="编号")["findings"]
    assert [r["id"] for r in retrieved] == [first["id"]]
    assert retrieved[0]["source"]["start"] == 9 and retrieved[0]["source"]["id"] == ids[0]
    job.finish("done")
    turn = service.conversation(job.path, chat)["turns"][0]
    assert [n["id"] for n in turn["findings"]] == [first["id"], second["id"]]
    assert turn["findings"][1]["source"]["hit"] == 1
    assert len(turn["research"]) == 1


def test_recall_is_current_session_only_even_after_restoring_original_grant(paths):
    job, ids, chat = desk(paths, {"paper.md": "Turn one"}, TOOLS)
    receipt = invoke(job, "search_literature", terms=["one"])["receipt"]
    record(job, receipt=receipt)
    job.finish("done")

    def follow(revision):
        service.send(
            job.path, chat, Message(native_tools=False, id=new_id(), revision=revision, body="继续")
        )
        return start(paths, job.member["id"])

    next_turn = follow(2)
    assert len(invoke(next_turn, "recall_findings")["findings"]) == 1
    next_turn.finish("done")
    service.set_access(job.path, chat, Access(revision=2, materials=[]))
    service.set_access(job.path, chat, Access(revision=3, materials=ids))
    fresh = follow(4)
    assert invoke(fresh, "recall_findings")["findings"] == []
    assert "error" in record(fresh, receipt=receipt)
    assert "error" in record(fresh, experiment_id=new_id())


def test_gap_is_not_a_report_and_cannot_impersonate_a_human_decision(paths):
    job, _, _ = desk(paths, {}, ["record_finding"])
    for i in range(9):
        assert record(job, "gap", str(i), str(i))["status"] == "recorded"
    assert "error" in record(job, "decision", "已同意", "9")
    page = invoke(job, "recall_findings")
    assert page["next_offset"] == 8 and len(page["findings"]) == 8
    assert invoke(job, "recall_findings", offset=8)["findings"][0]["body"] == "0"
    with transaction(job.path, write=False) as db:
        assert not db.execute("SELECT 1 FROM room_posts").fetchall()
        assert db.execute("SELECT count(*) FROM turns").fetchone()[0] == 1


def test_no_notebook_access_via_ungranted_or_hidden_tools(paths):
    job, _, _ = desk(paths, {}, [])
    assert not {"record_finding", "recall_findings"}.intersection(job.tools)
    assert "error" in invoke(job, "recall_findings")
    assert "error" in record(job, "gap")


def test_native_member_can_correct_malformed_fields_without_logging_private_input(paths):
    job, _, _ = desk(paths, {}, ["record_finding"])
    invalid = record(job, kind="untrusted", hit=[1], receipt="untrusted", private_key="private_data")
    assert all(s in invalid["error"] for s in ("counterexample", "整数", "32 位", "可用字段"))
    assert "untrusted" not in str(invalid) and "private" not in str(invalid)
    assert "600 字" in record(job, "gap", "x" * 601)["error"]
    assert record(job, "gap", "没有同条件的独立证据")["status"] == "recorded"
    with transaction(job.path, write=False) as db:
        assert db.execute("SELECT count(*) FROM findings").fetchone()[0] == 1
        assert not db.execute(
            "SELECT 1 FROM events WHERE detail LIKE '%private%' OR detail LIKE '%untrusted%'"
        ).fetchone()


@pytest.mark.parametrize("include", [True, False])
def test_handoff_selects_only_authors_own_findings_and_requires_reconfirmation(paths, include):
    db = paths.database
    records = [materials.upload(db, f"p{i}.txt", f"draft {i}".encode()) for i in range(2)]
    members = [
        service.save_member(
            db, Member(name=name, role="科研", model="model", runtime="codex", tools=TOOLS)
        )
        for name in ("主持", "同伴")
    ]
    lead, other = [m["id"] for m in members]
    form = Room(
        kind="project",
        title="组会",
        goal="比较",
        lead_id=lead,
        members=[
            Participant(
                member_id=m["id"], revision=1, materials=[records[i]["id"]], **resources.policy(m)
            )
            for i, m in enumerate(members)
        ],
    )
    key = rooms.save(db, form)["id"]
    rooms.send(
        db,
        key,
        Post(native_tools=False, id=new_id(), revision=1, kind="brief", recipients=[lead], body="核对"),
    )
    first = start(paths, lead)
    note = record(first, "gap", "原作者缺口")["id"]
    task = submit(first, "assign_task", member_id=other)["id"]
    first.finish("done")
    peer = start(paths, other)
    assert invoke(peer, "recall_findings")["findings"] == []
    secret = record(peer, body="绝不能共享", material_id=records[1]["id"], quote="draft 1")["id"]
    assert submit(peer, "submit_result", "公开结论", task_id=task)["state"] == "queued"
    peer.finish("done")
    next_turn = start(paths, lead)
    assert "绝不能共享" not in str(invoke(next_turn, "recall_findings"))
    report = submit(next_turn, "submit_report", "正式意见")["id"]
    next_turn.finish("done")
    preview = rooms.preview_continuation(db, key, report, lead, 1, team=True)
    assert [p["id"] for p in preview["notes"]] == [note]
    assert secret not in str(preview) and "绝不能共享" not in str(preview)
    with pytest.raises(Problem):
        rooms.send(db, key, continue_form(preview, notes=[secret]))
    other_preview = rooms.preview_continuation(db, key, report, other, 1, team=False)
    assert other_preview["restriction"] and not other_preview["notes"]
    rooms.send(db, key, continue_form(preview, notes=[note] if include else []))
    follow = start(paths, lead)
    assert ("原作者缺口" in str(follow.team)) == include
    assert "绝不能共享" not in str(follow.team)
    assert invoke(follow, "recall_findings")["findings"] == []
