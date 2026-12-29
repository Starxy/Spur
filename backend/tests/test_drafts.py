"""Authoritative handoffs produce suggestions, never silent changes to memory or agency."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from spur import drafts, materials, memory, rooms
from spur.db import Problem, init, new_id, transaction
from spur.models import EditRoom
from spur.native import prompt

from .test_agenda import add
from .test_api import make_client
from .test_evidence import reviewed_sum
from .test_library import library
from .test_teams import invoke, post, start, submit
from .test_teams import team as team
from .test_work import lab as lab


def decision(team, source, **kwargs):
    return drafts.Review(
        **{
            **dict(
                room_id=team[1],
                room_revision=1,
                post_id=source,
                version=1,
                action="accept",
                scope="task",
                body="核实后修订",
            ),
            **kwargs,
        }
    )


def test_capture_bound_to_accepted_post_and_actual_sources(paths):
    team, _, _, secret = library(paths)
    db, key, _, lead, peer = team
    post(team)
    job = start(paths, lead)
    receipt = invoke(job, "search_library", terms=["轨迹1004"])["receipt"]
    second = invoke(job, "search_library", terms=["轨迹1005"])["receipt"]
    observation = invoke(
        job, "record_finding", kind="finding", body="可定位", request_id="f1", receipt=receipt, hit=1
    )["id"]
    for unsupported in ([secret["id"]], [new_id()], [receipt, receipt], receipt, {}, [1]):
        assert "error" in submit(job, "submit_report", "不能提交", source_ids=unsupported)
    assert len(rooms.detail(db, key)["posts"]) == 1
    task = submit(job, "assign_task", "请独立核对", member_id=peer)["id"]
    job.finish("done")
    other = start(paths, peer)
    assert "error" in submit(other, "submit_result", "不可越权", task_id=task, source_ids=[receipt])
    assert "error" in submit(other, "submit_result", "不可越权", task_id=task, source_ids=[observation])
    data = dict(task_id=task, request_id="answer", takeaway="只供研究者复查", limitations="需核实样本")
    saved = submit(other, "submit_result", "返回原文", **data)
    assert submit(other, "submit_result", "返回原文", **data)["duplicate"]
    assert "error" in submit(other, "submit_result", "返回原文", **{**data, "takeaway": "改写"})
    other.finish("done")
    owner = start(paths, lead)
    assert "只供研究者复查" not in prompt(owner, [])
    assert "返回原文" in prompt(owner, [])
    form = dict(source_ids=[receipt, observation, saved["id"]], request_id="final", takeaway="仍需复查")
    report = submit(owner, "submit_report", "待验证", **form)
    assert submit(owner, "submit_report", "待验证", **form)["duplicate"]
    owner.finish("done")
    result, final = rooms.detail(db, key)["posts"][-2:]
    assert result["draft"]["body"] == "只供研究者复查\n限制 · 需核实样本"
    assert final["id"] == report["id"]
    links = final["draft"]["sources"]
    assert all(r["relation"] == "cited" and len(r["sha256"]) == 64 for r in links)
    assert {r["id"]: r["kind"] for r in links} == {
        saved["id"]: "post",
        receipt: "research",
        observation: "finding",
    }
    assert second not in json.dumps(links)
    assert memory.search(db, memory.Search(room_id=key, view="available"))["items"] == []
    post(team)
    assert "仍需复查" not in prompt(start(paths, lead), [])


def test_automatic_excerpt_retains_limits_and_distinguishes_activity(paths):
    team, _, _, _ = library(paths)
    db, key, _, lead, _ = team
    post(team)
    job = start(paths, lead)
    receipt = invoke(job, "search_library", terms=["轨迹1004"])["receipt"]
    cited = invoke(job, "search_library", terms=["轨迹1007"])["receipt"]
    body = "回读 " + cited + "。" + "长" * 700
    submit(job, "submit_report", body, limitations="不能据此推断效果")
    job.finish("done")
    draft = rooms.detail(db, key)["posts"][-1]["draft"]
    assert draft["mode"] == "excerpt" and draft["state"] == "pending"
    assert draft["post_sha256"] == materials.digest(body.encode())
    assert len(draft["body"]) == 600 and draft["body"].endswith("…\n限制 · 不能据此推断效果")
    assert {s["id"]: s["relation"] for s in draft["sources"]} == {receipt: "activity", cited: "cited"}


def test_no_draft_on_bad_numbers_and_only_visible_incoming_versions(paths, lab):
    job, _, review = reviewed_sum(paths, lab)
    assert "冲突" in submit(job, "submit_report", "合计={{合计}}", takeaway="合计=300")["error"]
    assert not any(p["kind"] == "submit_report" for p in rooms.detail(job.path, lab[0])["posts"])
    submit(job, "submit_report", "合计={{合计}}", takeaway="合计={{合计}}，待重算")
    job.finish("done")
    draft = rooms.detail(job.path, lab[0])["posts"][-1]["draft"]
    assert draft["body"] == "合计=30，待重算"
    assert len(draft["sources"]) == 2
    assert {s["id"] for s in draft["sources"] if s["relation"] == "received"} == {review}


def report(paths, team, **kwargs):
    post(team, **kwargs)
    job = start(paths, team[3])
    result = submit(job, "submit_report", "以本轮材料为限")
    job.finish("done")
    return result["id"]


def test_approval_atomic_idempotent_and_scoped_to_exact_project_and_question(paths, team):
    db, key, form, lead, *_ = team
    q = add(team)
    source = report(
        paths, team, project_question={"id": q["id"], "version": 1}, goal={"question": "重新核对"}
    )
    other = rooms.save(db, form.model_copy(update={"title": "另一个课题"}))["id"]
    with pytest.raises(Problem):
        drafts.review(db, decision(team, source, room_id=other))
    with pytest.raises(ValidationError):
        decision(team, source, scope="team")
    with pytest.raises(ValidationError):
        decision(team, source, action="dismiss")
    request = decision(team, source, scope="question")
    with make_client(paths) as client:
        result = client.post("/api/memories/review", json=request.model_dump()).json()
        assert result["state"] == "accepted"
    assert drafts.review(db, request) == result
    with pytest.raises(Problem, match="已变"):
        drafts.review(db, decision(team, source, body="另一份"))
    assert not memory.search(db, memory.Search(room_id=key, view="available"))["items"]
    (note,) = memory.search(db, memory.Search(room_id=key, view="available", question_id=q["id"]))[
        "items"
    ]
    assert note["version"] == 1 and note["id"] == result["note_id"] and note["source_post"] == source
    assert note["body"] == "核实后修订" and note["question_id"] == q["id"]
    post(team, project_question={"id": q["id"], "version": 1}, goal={"question": "继续"})
    assert "核实后修订" not in prompt(start(paths, lead), [])
    original = rooms.detail(db, key)["posts"][1]
    assert original["draft"]["body"] == original["body"] == "以本轮材料为限"
    assert original["draft"]["note_id"] == note["id"] and original["draft"]["version"] == 2


def test_one_review_wins_and_restore_cannot_replay_old_acceptance(paths, team):
    db, key, *_ = team
    source = report(paths, team)
    with pytest.raises(Problem, match="没有关联"):
        drafts.review(db, decision(team, source, scope="question"))
    reject = decision(team, source, scope=None, body=None, action="dismiss")
    assert (
        drafts.review(db, reject) == drafts.review(db, reject) == {"state": "dismissed", "note_id": None}
    )
    drafts.review(db, decision(team, source, scope=None, body=None, action="restore", version=2))
    with pytest.raises(Problem):
        drafts.review(db, decision(team, source))

    def attempt(n):
        try:
            return drafts.review(db, decision(team, source, scope="project", body=str(n), version=3))
        except Problem:
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(bool(x) for x in pool.map(attempt, range(4))) == 1
    (note,) = memory.search(db, memory.Search(room_id=key, view="available"))["items"]
    assert note["scope"] == "project" and note["source_post"] == source


def test_revoke_or_changed_post_prevents_direct_approval(paths, team):
    db, key, form, *_ = team
    source = report(paths, team)
    with transaction(db) as conn:
        conn.execute("UPDATE room_posts SET body='不同' WHERE id=?", (source,))
    assert rooms.detail(db, key)["posts"][-1]["draft"]["changed"]
    with pytest.raises(Problem, match="原文"):
        drafts.review(db, decision(team, source))
    newer = report(paths, team)
    rooms.save(db, EditRoom(revision=1, **{**form.model_dump(), "goal": "变更范围"}), key)
    with pytest.raises(Problem, match="授权"):
        drafts.review(db, decision(team, newer, room_revision=2))
    assert memory.search(db, memory.Search(room_id=key))["items"] == []


def test_upgrade_keeps_prior_reports_without_retrospective_suggestions(paths, team):
    db, key, *_ = team
    source = report(paths, team)
    with transaction(db) as conn:
        conn.execute("DROP TABLE memory_drafts")
        conn.execute("PRAGMA user_version=19")
    init(db)
    init(db)
    old = rooms.detail(db, key)["posts"][-1]
    assert old["id"] == source and "draft" not in old
    report(paths, team)
    assert sum("draft" in p for p in rooms.detail(db, key)["posts"]) == 1
