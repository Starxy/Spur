"""Synthetic cross-commission isolation, result receipts and revision races."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from spur import antigravity, bridge, goals, materials, rooms, service
from spur.db import Problem, new_id, transaction
from spur.jobs import GoalChanged, claim, recover
from spur.models import ContinueWork, EditRoom, Post, ResearchGoal, ReviseGoal, Stage
from spur.native import instructions, prompt
from spur.worker import deliver
from spur.workspace import workspace

from .test_teams import invoke, post, start, submit
from .test_teams import team as team
from .test_work import lab as lab
from .test_work import start as lab_start


def offer(team, report, revision=1, recipient=None, brief=True):
    path, key, _, lead, *_ = team
    return rooms.preview_continuation(path, key, report, recipient or lead, revision, brief)


def continue_form(view, body="补表后呢？", **kwargs):
    goal = kwargs.pop("goal", view["goal"])
    return Post(
        id=new_id(),
        revision=view["revision"],
        kind=view["kind"],
        body=body,
        recipients=[view["recipient"]],
        goal=goal,
        continuation=ContinueWork(
            source_report_id=view["source_report_id"], preview_sha256=view["preview_sha256"], **kwargs
        ),
    )


def report(paths, team, brief=True, **kwargs):
    original = post(team, kind="brief" if brief else "assign_task", body="旧门槛 0.41", **kwargs)
    first = start(paths, team[3])
    if brief:
        result = submit(first, "submit_report", "只有 47 对")
    else:
        result = submit(first, "submit_result", "只有 47 对", task_id=original.id)
    first.finish("done", answer="原会话私有文字，不随接续转交。")
    return original, result["id"], first


@pytest.mark.parametrize("brief", [True, False])
def test_new_authorized_map_carries_only_selected_context(paths, team, brief):
    path, key, form, lead, *_ = team
    initial, ref, first = report(paths, team, brief)
    mapping = materials.upload(path, "registry.csv", b"U048,Z719,REG-314")
    form.members[0].materials.append(mapping["id"])
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    with pytest.raises(Problem):
        offer(team, ref, 1, brief=brief)
    preview = offer(team, ref, 2, brief=brief)
    assert preview["materials"] == [mapping["id"]]
    assert preview["goal"]["question"] == initial.body and preview["report"]["body"] == "只有 47 对"
    assert not rooms.detail(path, key)["posts"][0].get("research_goal")
    new = continue_form(preview, report=True)
    with ThreadPoolExecutor(2) as pool:
        first_send, retry = pool.map(lambda _: rooms.send(path, key, new), (1, 2))
    assert first_send == retry
    with pytest.raises(Problem):
        rooms.send(path, key, continue_form(preview))
    with pytest.raises(Problem):
        rooms.send(path, key, new.model_copy(update={"continuation": None, "goal": None}))
    recover(paths)
    second = start(paths, lead)
    assert first.session != second.session and first.native != second.native
    assert second.materials == [mapping["id"]]
    sent = prompt(second, [])
    assert "0.41" in sent and "只有 47 对" in sent and ref in sent and "原会话私有文字" not in sent
    assert second.team["data"]["research_goal"]["revision"] == 2
    assert second.team["data"]["previous_work"]["report"]["sha256"] == materials.digest(
        "只有 47 对".encode()
    )
    result = (
        submit(second, "submit_report", "补齐 48 对")
        if brief
        else submit(second, "submit_result", "补齐 48 对", task_id=new.id)
    )
    second.finish("done")
    assert rooms.send(path, key, new) == retry
    assert not claim(paths)
    posts = rooms.detail(path, key)["posts"]
    assert posts[0]["research_goal"]["versions"][0]["revision"] == 1
    assert posts[1]["continued_by"] == new.id
    assert posts[2]["research_goal"]["source_report_id"] == ref
    receipt = posts[2]["deliveries"][0]["attempts"][0]
    assert receipt["scope"]["goal_revision"] == 2 and receipt["scope"]["source_report_id"] == ref
    assert receipt["scope"]["materials"][0]["sha256"] == mapping["sha256"]
    # A second continuation keeps the original criterion without replaying all earlier reports.
    third = offer(team, result["id"], 2, brief=brief)
    assert third["goal"]["question"] == initial.body
    rooms.send(path, key, continue_form(third))
    final = start(paths, lead)
    assert "0.41" in prompt(final, []) and "只有 47 对" not in prompt(final, [])
    assert "补齐 48 对" not in prompt(final, [])
    final.finish("done")


def test_report_can_never_be_a_public_quote_or_cross_room_memory(paths, team):
    path, key, form, lead, reviewer, _ = team
    original, ref, _ = report(paths, team)
    second = rooms.save(path, form)
    with pytest.raises(Problem):
        rooms.preview_continuation(path, second["id"], ref, lead, 1, True)
    with pytest.raises(Problem):
        post(team, quote_post=ref)
    with pytest.raises(Problem):
        offer(team, original.id)
    with pytest.raises(Problem):
        offer(team, ref, recipient=reviewer)
    with pytest.raises(ValidationError):
        post(team, kind="message", goal=ResearchGoal(question="no"))
    with pytest.raises(ValidationError):
        Post.model_validate({**continue_form(offer(team, ref)).model_dump(), "quote_post": ref})
    changed = offer(team, ref, recipient=reviewer, brief=False)
    assert not changed["report"] and not changed["goal"] and "0.41" not in str(changed)
    safe = ResearchGoal(question="请独立判断")
    with pytest.raises(Problem):
        rooms.send(path, key, continue_form(changed, report=True, goal=safe))
    with pytest.raises(Problem):
        rooms.send(path, key, continue_form(changed, notes=[original.id], goal=safe))
    rooms.send(path, key, continue_form(changed, goal=safe))
    new = start(paths, reviewer)
    assert "请独立判断" in prompt(new, [])
    assert not any(x in prompt(new, []) for x in ("0.41", "47 对", ref, original.id))
    new.finish("done")


@pytest.mark.parametrize("restore", [False, True])
def test_revoke_or_regrant_cannot_resurrect_old_summary(paths, team, restore):
    path, key, form, lead, *_ = team
    old = materials.upload(path, "old.csv", b"restricted")
    form.members[0].materials.append(old["id"])
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    _, ref, _ = report(paths, team, revision=2)
    before = offer(team, ref, 2)
    form.members[0].materials.clear()
    rooms.save(path, EditRoom(revision=2, **form.model_dump()), key)
    if restore:
        form.members[0].materials.append(old["id"])
        rooms.save(path, EditRoom(revision=3, **form.model_dump()), key)
    rev = 4 if restore else 3
    with pytest.raises(Problem):
        rooms.send(path, key, continue_form(before, report=True).model_copy(update={"revision": rev}))
    blocked = offer(team, ref, rev)
    assert blocked["restriction"] and not blocked["report"] and not blocked["goal"]
    assert not blocked["files"] and not blocked["notes"]
    rooms.send(path, key, continue_form(blocked, goal=ResearchGoal(question="请给研究建议")))
    j = start(paths, lead)
    assert "只有 47 对" not in prompt(j, [])
    assert not j.team["data"].get("previous_work")
    j.finish("done")


def test_revoke_a_peer_and_check_transitive_provenance(paths, team):
    path, key, form, lead, peer, _ = team
    post(team)
    j = start(paths, lead)
    task = submit(j, "assign_task", member_id=peer)
    j.finish("done")
    p = start(paths, peer)
    peer_ref = submit(p, "submit_result", "私有方法", task_id=task["id"])
    p.finish("done")
    j = start(paths, lead)
    rep = submit(j, "submit_report", "上次依据")
    j.finish("done")
    with pytest.raises(Problem):
        offer(team, peer_ref["id"])
    rooms.send(path, key, continue_form(offer(team, rep["id"]), report=True))
    j = start(paths, lead)
    assert "私有方法" not in prompt(j, [])
    rep2 = submit(j, "submit_report", "沿用原结论")
    j.finish("done")
    form.members[1].materials.clear()
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    assert offer(team, rep2["id"], 2)["restriction"]


def test_selected_decisions_are_owner_only_and_read_only(paths, team):
    path, key, _, lead, peer, _ = team
    post(team)
    j = start(paths, lead)
    ask = submit(j, "request_decision")
    j.finish("done")
    decision = post(team, kind="decision", body="采纳 N45", reply_to=ask["id"])
    j = start(paths, lead)
    ref = submit(j, "submit_report", "待验证 903")["id"]
    j.finish("done")
    view = offer(team, ref)
    assert [n["id"] for n in view["notes"]] == [decision.id]
    rooms.send(path, key, continue_form(view, report=True, notes=[decision.id]))
    j = start(paths, lead)
    assert "N45" in prompt(j, [])
    task = submit(j, "assign_task", "独立核算", member_id=peer)
    j.finish("done")
    p = start(paths, peer)
    assert not any(x in prompt(p, []) for x in ("N45", "903", ref, "previous_work", "research_goal"))
    assert "N45" not in str(invoke(p, "list_tasks"))
    submit(p, "submit_result", task_id=task["id"])
    p.finish("done")
    j = start(paths, lead)
    assert "N45" in prompt(j, [])
    j.finish("done")


def test_selected_handoff_read_cannot_be_used_as_a_new_review(paths, lab):
    key, form, lead, writer, reviewer, _ = lab
    path = paths.database
    # A lead with a genuine read grant, separate from the right to arrange reviews.
    from spur.models import EditMember

    m = next(p for p in service.overview(path)["members"] if p["id"] == lead)
    service.save_member(
        path,
        EditMember(
            name=m["name"],
            role=m["role"],
            runtime=m["runtime"],
            model=m["model"],
            disabled=False,
            revision=1,
            tools=["read_artifact", "request_review"],
        ),
        lead,
    )
    form.members[0].revision = 2
    form.members[0].tools.append("read_artifact")
    rooms.save(path, EditRoom(revision=2, **form.model_dump()), key)
    rooms.send(path, key, Post(id=new_id(), revision=3, kind="brief", recipients=[lead], body="test"))
    j = lab_start(paths, lead)
    task = submit(j, "assign_task", member_id=writer)
    j.finish("done")
    j = lab_start(paths, writer)
    invoke(j, "write_output", name="b.csv", text="selected")
    invoke(j, "write_output", name="a.csv", text="unselected")
    result = submit(j, "submit_result", task_id=task["id"], files=["b.csv", "a.csv"])
    j.finish("done")
    j = lab_start(paths, lead)
    ref = submit(j, "submit_report", "OK")["id"]
    j.finish("done")
    view = rooms.preview_continuation(path, key, ref, lead, 3, True)
    assert len(view["files"]) == 2
    keep, omit = [x["id"] for x in result["files"]]
    with pytest.raises(Problem):
        rooms.send(path, key, continue_form(view, files=[new_id()]))
    rooms.send(path, key, continue_form(view, files=[keep]))
    j = lab_start(paths, lead)
    assert "b.csv" in prompt(j, []) and "a.csv" not in prompt(j, [])
    assert invoke(j, "read_artifact", id=keep)["text"] == "selected"
    assert invoke(j, "read_artifact", id=omit).get("error")
    assert submit(j, "request_review", member_id=reviewer, artifact_ids=[keep]).get("error")
    j.finish("done")


def correction(rev=0, **kwargs):
    return ReviseGoal(
        id=new_id(),
        revision=1,
        goal_revision=rev,
        goal=ResearchGoal(
            question="新口径",
            criteria=kwargs.get("criteria", "0.58"),
            scope="48 对",
            stop_when="发现缺件",
        ),
        reason="验证集已变更",
    )


@pytest.mark.parametrize("brief", [True, False])
def test_revise_during_delivery_prevents_stale_result(paths, team, brief):
    path, key, _, lead, peer, _ = team
    root = post(team, kind="brief" if brief else "assign_task", body="门槛 0.41")
    j = start(paths, lead)
    edit = correction()
    result = goals.revise(path, key, root.id, edit)
    assert result == goals.revise(path, key, root.id, edit) and result["goal_revision"] == 2
    with pytest.raises(Problem, match="已有新修订"):
        goals.revise(path, key, root.id, correction())
    with pytest.raises(Problem, match="操作号"):
        goals.revise(path, key, root.id, edit.model_copy(update={"reason": "冲突"}))
    if brief:
        assert "修订" in submit(j, "assign_task", member_id=peer)["error"]

    def submit_final(job):
        if brief:
            return submit(job, "submit_report", "判断")
        return submit(job, "submit_result", "判断", task_id=root.id)

    assert "修订" in submit_final(j)["error"]
    j.finish("done")
    recover(paths)
    current = start(paths, lead)
    assert j.session == current.session and "0.58" in prompt(current, [])
    assert current.team["data"]["research_goal"]["revision"] == 2
    assert submit_final(current)["id"]
    current.finish("done")
    assert not claim(paths)
    with pytest.raises(Problem, match="尚未结束"):
        goals.revise(path, key, root.id, correction(2, criteria="0.62"))
    posts = rooms.detail(path, key)["posts"]
    assert len(posts) == 3 and posts[1]["goal_revision"] == 2
    assert [v["criteria"] for v in posts[0]["research_goal"]["versions"]] == ["", "0.58"]


def test_claim_reassembled_only_before_send_and_no_bypass_on_cancel(paths, team):
    path, key, _, lead, *_ = team
    root = post(team, goal=ResearchGoal(question="原始问题", criteria="最初条件"))
    j = claim(paths)
    assert j.team["data"]["research_goal"]["revision"] == 1
    edit = goals.revise(path, key, root.id, correction(1))
    with pytest.raises(GoalChanged):
        j.sending()

    class Prepared:
        def execute(self, job):
            job.sending()

    deliver(j, Prepared())
    after = rooms.detail(path, key)["posts"]
    assert after[0]["deliveries"][0]["status"] == "queued"
    assert after[0]["deliveries"][0]["attempts"][0]["outcome"] == "queued"
    assert after[1]["id"] == edit["id"]
    current = start(paths, lead)
    assert j.id == current.id and "0.58" in prompt(current, [])
    assert "排队" in submit(current, "submit_report")["error"]
    current.finish("done")
    current = start(paths, lead)
    goals.revise(path, key, root.id, correction(2, criteria="0.62"))
    queued = rooms.detail(path, key)["posts"][-1]["deliveries"][0]
    service.action(path, queued["id"], "stop")
    # A cancelled delivery does not make the previous version authoritative.
    assert "修订" in submit(current, "submit_report")["error"]
    current.finish("done")
    post(team, kind="follow_up", reply_to=root.id, body="确认后提交")
    j = start(paths, lead)
    assert "0.62" in prompt(j, [])
    assert submit(j, "submit_report")["id"]
    j.finish("done")


def test_revision_and_submission_have_one_winner(paths, team):
    path, key, _, lead, *_ = team
    root = post(team)
    j = start(paths, lead)

    def revise():
        try:
            return goals.revise(path, key, root.id, correction())
        except Problem:
            return {}

    with ThreadPoolExecutor(2) as pool:
        left = pool.submit(revise)
        right = pool.submit(submit, j, "submit_report", "旧判断")
        assert bool(left.result().get("id")) != bool(right.result().get("id"))
    j.finish("done")


def test_continuation_after_stop_keeps_the_original_and_uses_new_identity(paths, team):
    path, key, _, lead, *_ = team
    _, ref, _ = report(paths, team)
    new = continue_form(offer(team, ref), report=True)
    rooms.send(path, key, new)
    rooms.stop_commission(path, key, new.id, 1)
    next_offer = offer(team, ref)
    assert (
        next_offer["goal_revision"] == 2
        and next_offer["preview_sha256"] != new.continuation.preview_sha256
    )
    rooms.send(path, key, continue_form(next_offer, report=True))
    j = start(paths, lead)
    assert j.team["data"]["research_goal"]["revision"] == 3
    j.finish("done")


def test_claimed_context_cannot_survive_pause_and_revocation(paths, team):
    path, key, form, lead, *_ = team
    _, ref, _ = report(paths, team)
    rooms.send(path, key, continue_form(offer(team, ref), report=True))
    j = claim(paths)
    rooms.change_stage(path, key, Stage(revision=1, stage="paused"))
    with pytest.raises(Problem):
        j.sending()
    j.finish("cancelled")
    assert not claim(paths)
    with pytest.raises(Problem):
        offer(team, ref, revision=2)
    form.members[0].duty = "另一职责"
    rooms.save(path, EditRoom(**form.model_dump(), revision=2), key)
    rooms.change_stage(path, key, Stage(revision=3, stage="active"))
    assert not claim(paths)
    assert offer(team, ref, revision=4)["restriction"]
    data = rooms.detail(path, key)["posts"]
    assert data[-1]["deliveries"][0]["status"] == "cancelled"


def test_receipts_preserve_retry_unknown_and_runtime_scope(paths, team):
    path, key, _, lead, *_ = team
    post(team)
    j = claim(paths)
    j.finish("blocked", error="自检失败")
    service.action(path, j.id, "retry")
    j = claim(paths)
    j.version = "test-0.1"
    j.connected("test-only", "private", "synthetic", "thread/start", "low")
    j.sending(role="角色", prompt="仅做摘要")
    j.accepted("unconfirmed")
    j.usage = {"totalTokens": 123, "secret": 234, "other": "hidden"}
    j.finish("unknown")
    service.action(path, j.id, "close")
    turns = rooms.detail(path, key)["posts"][0]["deliveries"]
    attempts = turns[0]["attempts"]
    assert turns[0]["status"] == "closed"
    assert [a["outcome"] for a in attempts] == ["blocked", "unknown"]
    assert not attempts[0]["actual_model"] and not attempts[0]["sent_at"]
    last = attempts[-1]
    assert last["runtime_version"] == "test-0.1" and last["effort"] == "low"
    assert last["usage"] == {"totalTokens": 123}
    assert last["prompt_sha256"] == materials.digest("仅做摘要".encode())
    assert last["scope"]["tools"] == j.tools
    assert not any(
        x in json.dumps(last, ensure_ascii=False) for x in ("private", "test-only", "仅做摘要", j.ticket)
    )
    with transaction(path, write=False) as db:
        assert not db.execute("SELECT id FROM context_receipts WHERE ended_at IS NULL").fetchone()


def test_rules_are_specific_to_effective_tools_and_lead_route(paths, team):
    lead = team[3]
    post(team, kind="assign_task")
    j = start(paths, lead)
    role = instructions(j.member, j.team)
    assert "submit_result" in role and not any(
        t in role
        for t in ("assign_task", "send_message", "submit_report", "request_review", "list_members")
    )
    j.finish("done")
    post(team)
    j = start(paths, lead)
    role = instructions(j.member, j.team)
    assert "只反映你个人的授权" in role and "list_members" in role
    assert "send_message" not in role and "submit_result" not in role and "request_review" not in role
    assert len(role) < len(instructions(j.member, j.team, legacy=True))
    j.finish("done")


def test_antigravity_guide_and_unchanged_legacy_role(paths, lab):
    key, _, _, _, reviewer, _ = lab
    rooms.send(
        paths.database,
        key,
        Post(id=new_id(), revision=1, kind="assign_task", body="请直接核对", recipients=[reviewer]),
    )
    j = lab_start(paths, reviewer)
    specs = bridge.handle(j.path, j.ticket, "tools/list", {})["tools"]
    guide = antigravity.tool_guide(j)
    assert "read_material(id, offset?, length?)" in guide and "read_skill(id)" in guide
    assert all(s["name"] + "(" in guide for s in specs)
    assert "read_artifact" not in guide and "assign_task" not in guide
    assert "run_python" not in guide and "request_review" not in guide
    assert j.ticket not in guide and str(paths.root) not in guide
    directory = workspace(paths, j.session)
    new = antigravity.prepare_role(j, directory)
    path = directory / ".agents" / "agents" / (antigravity.AGENT + ".md")
    assert "assign_task" not in new and "submit_result" in new
    previous = new.replace(
        instructions(j.member, j.team), antigravity.previous_instructions(j.member, j.team)
    )
    assert previous != new
    path.write_text(previous, encoding="utf-8")
    assert antigravity.prepare_role(j, directory) == previous
    assert path.read_text("utf-8") == previous
    old = new.replace(instructions(j.member, j.team), instructions(j.member, j.team, legacy=True))
    assert "assign_task" in old
    path.write_text(old, encoding="utf-8")
    assert antigravity.prepare_role(j, directory) == old
    assert path.read_text("utf-8") == old
    path.write_text(old + "变化", encoding="utf-8")
    with pytest.raises(Problem, match="角色文件"):
        antigravity.prepare_role(j, directory)
    j.finish("done")


def test_original_cited_decision_and_material_versions_are_explicit(paths, team):
    path, key, form, lead, peer, _ = team
    first = materials.upload(path, "data.csv", b"v1")
    second = materials.upload(path, "data.csv", b"v2")
    form.members[0].materials = [first["id"]]
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    cite = post(team, kind="decision", body="原定判据 0.762", recipients=[], revision=2)
    other = post(team, kind="decision", body="无关决定 0.129", recipients=[], revision=2)
    post(team, kind="assign_task", body="请按决定核对", quote_post=cite.id, revision=2)
    j = start(paths, lead)
    assert "0.762" in prompt(j, [])
    ref = submit(j, "submit_result", "资料仍待补充", task_id=j.team["data"]["task_id"])["id"]
    j.finish("done")
    form.members[0].materials.append(second["id"])
    rooms.save(path, EditRoom(revision=2, **form.model_dump()), key)
    view = offer(team, ref, 3, brief=False)
    assert [n["id"] for n in view["notes"]] == [cite.id]
    assert [(m["id"], m["added"]) for m in view["material_refs"]] == [
        (second["id"], 1),
        (first["id"], 0),
    ]
    with pytest.raises(Problem):
        rooms.send(path, key, continue_form(view, notes=[other.id]))
    with pytest.raises(Problem):
        rooms.send(path, key, continue_form(view, material_refs=form.members[1].materials))
    with pytest.raises(Problem):
        rooms.send(path, key, continue_form(view, material_refs=[first["id"]] * 2))
    fresh = offer(team, ref, 3, recipient=peer, brief=False)
    assert not fresh["material_refs"] and not fresh["notes"]
    rooms.send(path, key, continue_form(view, material_refs=[second["id"]], notes=[cite.id]))
    j = start(paths, lead)
    previous = j.team["data"]["previous_work"]
    assert "0.762" in str(previous) and "0.129" not in str(previous)
    assert first["sha256"] not in str(previous)
    assert previous["material_refs"][0]["sha256"] == second["sha256"]
    assert len(j.materials) == 2
    assert {r["id"] for r in previous["references"]} == {cite.id, second["id"]}
    j.finish("done")


def test_changing_instructions_alone_blocks_transfer_of_a_direct_result(paths, team):
    from spur.models import EditMember

    path, key, _, lead, *_ = team
    _, ref, _ = report(paths, team, brief=False)
    service.save_member(
        path,
        EditMember(
            name="知远",
            role="负责知远",
            model="synthetic",
            runtime="codex",
            terminal="write",
            instructions="使用新方法",
            revision=1,
            disabled=False,
        ),
        lead,
    )
    after = offer(team, ref, 2, brief=False)
    assert after["restriction"] and not after["report"] and not after["goal"]


def test_isolated_review_never_receives_old_report_or_owner_goal(paths, lab):
    key, _, lead, writer, reviewer, _ = lab
    path = paths.database
    rooms.send(
        path, key, Post(id=new_id(), revision=1, kind="brief", body="判据 G971", recipients=[lead])
    )
    j = lab_start(paths, lead)
    ref = submit(j, "submit_report", "旧判断 Q572")["id"]
    j.finish("done")
    view = rooms.preview_continuation(path, key, ref, lead, 1, True)
    form = continue_form(view, report=True)
    form.require_review = form.isolated_review = True
    rooms.send(path, key, form)
    j = lab_start(paths, lead)
    assert "旧判断 Q572" in prompt(j, [])
    task = submit(j, "assign_task", "计算", member_id=writer)
    j.finish("done")
    j = lab_start(paths, writer)
    invoke(j, "write_output", name="stats.csv", text="v\n15")
    result = submit(j, "submit_result", task_id=task["id"], files=["stats.csv"])
    j.finish("done")
    j = lab_start(paths, lead)
    review = submit(
        j, "request_review", "复核文件", member_id=reviewer, artifact_ids=[result["files"][0]["id"]]
    )
    j.finish("done")
    j = lab_start(paths, reviewer)
    assert j.team["data"]["isolated_review"]
    check = prompt(j, []) + str(invoke(j, "list_tasks"))
    assert all(v not in check for v in ("旧判断", "G971", ref, "research_goal", "previous_work"))
    assert "request_review" not in antigravity.tool_guide(j)
    assert "read_artifact(id, offset?, task_id?)" in antigravity.tool_guide(j)
    assert invoke(j, "read_artifact", id=result["files"][0]["id"])["text"] == "v\n15"
    assert submit(j, "submit_result", task_id=review["id"], verdict="verified")["id"]
    j.finish("done")
    j = lab_start(paths, lead)
    assert "旧判断 Q572" in prompt(j, [])
    j.finish("done")


def test_v5_upgrade_keeps_unknown_and_queued_in_place(paths, team):
    from spur.db import init

    path, key, _, lead, *_ = team
    root = post(team)
    sent = start(paths, lead)
    sent.finish("unknown")
    post(team, kind="follow_up", reply_to=root.id, body="补充材料")
    with transaction(path) as db:
        # Reproduce v5 with a live queue and an already sent but unconfirmed
        # turn. No backfilled receipt may masquerade as actual confirmation.
        for table in ("context_receipts", "goal_commissions", "goal_revisions", "goals"):
            db.execute("DROP TABLE " + table)
        db.execute("PRAGMA user_version=5")
        before = [tuple(r) for r in db.execute("SELECT * FROM turns ORDER BY seq")]
    init(path)
    init(path)
    assert claim(paths) is None
    with transaction(path, write=False) as db:
        from spur.db import SCHEMA_VERSION

        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert [tuple(r) for r in db.execute("SELECT * FROM turns ORDER BY seq")] == before
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    t = [t for p in rooms.detail(path, key)["posts"] for t in p["deliveries"]]
    assert [x["status"] for x in t] == ["unknown", "queued"]
    assert not any(x["attempts"] for x in t)
    assert t[0]["session_id"] == t[1]["session_id"] == sent.session


def test_stale_owner_cannot_write_draft_or_start_new_calculation(paths, lab):
    key, _, _, writer, *_ = lab
    path = paths.database
    job_id = new_id()
    rooms.send(
        path, key, Post(id=job_id, revision=1, kind="assign_task", recipients=[writer], body="旧口径")
    )
    j = lab_start(paths, writer)
    goals.revise(path, key, job_id, correction())
    assert "修订" in invoke(j, "write_output", name="old.py", text="print('old')")["error"]
    assert "修订" in invoke(j, "run_python", name="old.py", request_id=new_id())["error"]
    j.finish("done")
    j = lab_start(paths, writer)
    assert invoke(j, "write_output", name="new.py", text="print(42)")["size"] == 9
    assert submit(j, "submit_result", "按新判据交回", task_id=job_id)["id"]
    j.finish("done")
