"""Stalls are reconciled from completed deliveries. No message text is a receipt."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from spur import rooms, supervision
from spur.db import Problem
from spur.jobs import claim, recover
from spur.models import Stage

from .test_goals import continue_form, offer
from .test_teams import invoke, post, start, submit
from .test_teams import team as team
from .test_work import lab as lab


def test_only_once_and_no_private_draft_or_progress_from_a_reminder(paths, team):
    db, key, _, lead, analyst, _ = team
    root = post(team, supervise=True)
    owner = start(paths, lead)
    task = submit(owner, "assign_task", "检查单位", member_id=analyst)["id"]
    owner.finish("done")
    work = start(paths, analyst)
    work.finish("done", answer="未经授权的私有草稿")
    # Neither reaping this same job nor restarting the owner can requeue it.
    work.finish("done")
    recover(paths)
    reminder = start(paths, lead)
    assert reminder.session == owner.session
    data = reminder.team["data"]
    assert data["kind"] == "supervision" and data["from"] == "Spur"
    assert "私有草稿" not in str(data)
    assert data["pending"][0]["id"] == task and data["pending"][0]["can_close"]
    reminder.finish("done", answer="会继续的")
    recover(paths)
    assert claim(paths) is None
    view = rooms.detail(db, key)["posts"]
    assert view[-1]["kind"] == "supervision" and view[-1]["reply_to"] == task
    assert view[0]["id"] == root.id
    assert view[0]["supervision"]["status"] == "no_progress"
    assert view[0]["supervision"]["used"] == 1


def test_earlier_assignment_still_running_is_not_resent_after_another_peer_returns(paths, team):
    db, key, _, lead, left, right = team
    post(team, supervise=True)
    owner = start(paths, lead)
    first = submit(owner, "assign_task", "核对 L", member_id=left)["id"]
    second = submit(owner, "assign_task", "给出 R 的 24 个预测", "r1", member_id=right)["id"]
    owner.finish("done")
    a, b = start(paths, left), start(paths, right)
    submit(a, "submit_result", "L 已核对", task_id=first)
    a.finish("done")
    follow = start(paths, lead)
    before = invoke(follow, "list_tasks")
    denied = submit(follow, "assign_task", "按编号列出 R 侧全部预测值", member_id=right)
    assert "additional_to" in denied["error"] and second in denied["error"]
    assert invoke(follow, "list_tasks") == before
    assert len(rooms.detail(db, key)["posts"]) == 4
    assert submit(follow, "assign_task", "给出 R 的 24 个预测", "r1", member_id=right)["duplicate"]
    assert not claim(paths)
    assert submit(b, "submit_result", "R 已核对", task_id=second)["id"]
    b.finish("done")
    follow.finish("done")
    final = start(paths, lead)
    assert submit(final, "submit_report", "两侧均已核对")["id"]
    final.finish("done")
    assert not claim(paths)


def test_distinct_work_can_acknowledge_only_the_active_assignment_to_that_peer(paths, team):
    _, _, _, lead, left, right = team
    post(team, supervise=True)
    owner = start(paths, lead)
    one = submit(owner, "assign_task", "查询 L", member_id=left)["id"]
    two = submit(owner, "assign_task", "查询 R", member_id=right)["id"]
    owner.finish("done")
    a, b = start(paths, left), start(paths, right)
    submit(a, "submit_result", task_id=one)
    a.finish("done")
    follow = start(paths, lead)
    extra = {"member_id": right, "additional_to": two}
    queued = submit(follow, "assign_task", "另查风速外推", "extra", **extra)
    assert queued["state"] == "queued"
    assert follow.team["data"]["pending"][0]["active_assignee"] == "小数"
    assert "additional_to" not in str(b.team["data"])
    for wrong in ({"member_id": left, "additional_to": two}, {"member_id": right, "additional_to": one}):
        assert "error" in submit(follow, "assign_task", "再查日期", **wrong)
    assert "error" in submit(follow, "assign_task", "查询 R", **extra)
    submit(b, "submit_result", task_id=two)
    b.finish("done")
    assert "error" in submit(follow, "assign_task", "过期确认", **extra)
    assert submit(follow, "assign_task", "另查风速外推", "extra", **extra)["duplicate"]
    follow.finish("done")
    more = start(paths, right)
    assert more.team["data"]["task_id"] == queued["id"]
    assert submit(more, "submit_result", task_id=queued["id"])["id"]
    more.finish("done")
    start(paths, lead).finish("done")
    last = start(paths, lead)
    assert submit(last, "submit_report", "已收到三项结果")["id"]
    last.finish("done")
    assert not claim(paths)


@pytest.mark.parametrize("policy", ["off", "paused"])
def test_optional_supervision_does_not_change_manual_parallel_work(paths, team, policy):
    from spur.models import FollowUpPolicy

    path, key, _, lead, left, right = team
    root = post(team, supervise=policy == "paused")
    owner = start(paths, lead)
    first = submit(owner, "assign_task", "分析 L", member_id=left)["id"]
    submit(owner, "assign_task", "分析 R", member_id=right)
    owner.finish("done")
    if policy == "paused":
        supervision.configure(path, key, root.id, FollowUpPolicy(revision=1, version=1, enabled=False))
    a, b = start(paths, left), start(paths, right)
    submit(a, "submit_result", task_id=first)
    a.finish("done")
    follow = start(paths, lead)
    assert "active_assignee" not in follow.team["data"]["pending"][0]
    assert submit(follow, "assign_task", "问另一项", member_id=right, additional_to="")["id"]
    follow.finish("done")
    b.finish("done")


def test_requester_can_remind_once_without_closing_the_original(paths, team):
    db, key, _, lead, analyst, _ = team
    post(team, supervise=True)
    owner = start(paths, lead)
    task = submit(owner, "assign_task", "核对列名", member_id=analyst)["id"]
    owner.finish("done")
    work = start(paths, analyst)
    work.finish("done")
    follow = start(paths, lead)
    assert follow.team["data"]["pending"][0]["can_remind"]
    assert "remind_task" in follow.tools
    notice = submit(follow, "remind_task", "请提交已核实的列", "n1", task_id=task)
    assert notice["state"] == "queued"
    assert submit(follow, "remind_task", "请提交已核实的列", "n1", task_id=task)["duplicate"]
    assert submit(follow, "remind_task", "不要重复", task_id=task).get("error")
    assert submit(follow, "close_task", task_id=task).get("error")
    follow.finish("done")
    again = start(paths, analyst)
    assert again.session == work.session and again.team["data"]["in_reply_to"]["id"] == task
    assert again.team["data"]["from"] == "知远"
    assert submit(again, "submit_result", "列名已核实", task_id=task)["id"]
    again.finish("done")
    last = start(paths, lead)
    assert submit(last, "submit_report", "已核实")["id"]
    last.finish("done")
    assert claim(paths) is None
    posts = rooms.detail(db, key)["posts"]
    assert [p["kind"] for p in posts] == [
        "brief",
        "assign_task",
        "supervision",
        "reminder",
        "submit_result",
        "submit_report",
    ]
    assert posts[0]["supervision"]["status"] == "ended"
    assert posts[0]["supervision"]["used"] == 2


def test_pause_and_read_only_assessment_do_not_wake_or_modify_authority(paths, team):
    from spur.models import FollowUpPolicy

    db, key, _, lead, *_ = team
    root = post(team, supervise=True)
    off = FollowUpPolicy(revision=1, version=1, enabled=False)
    supervision.configure(db, key, root.id, off)
    start(paths, lead).finish("done")
    for _ in range(2):
        state = rooms.detail(db, key)["posts"][0]["supervision"]
        assert not state["enabled"] and state["status"] == "manual" and state["reason"] == "no_report"
        assert claim(paths) is None
    with pytest.raises(Problem):
        supervision.configure(db, key, root.id, off)
    supervision.configure(db, key, root.id, FollowUpPolicy(revision=1, version=2, enabled=True))
    rooms.change_stage(db, key, Stage(revision=1, stage="paused"))
    recover(paths)
    assert claim(paths) is None
    rooms.change_stage(db, key, Stage(revision=2, stage="active"))
    resumed = start(paths, lead)
    assert resumed.team["data"]["kind"] == "supervision"
    submit(resumed, "submit_report", "受限")
    resumed.finish("done")
    assert not claim(paths)
    assert rooms.send(db, key, root)["id"] == root.id
    with pytest.raises(Problem):
        rooms.send(db, key, root.model_copy(update={"supervise": False}))
    preview = offer(team, rooms.detail(db, key)["posts"][-1]["id"], revision=3)
    assert not preview["notes"]


@pytest.mark.parametrize(
    "state", ["unknown", "blocked", "failed", "decision", "stop", "revoke", "direct"]
)
def test_no_followup_for_unconfirmed_or_ineligible_work(paths, team, state):
    from spur.models import EditRoom

    db, key, form, lead, analyst, _ = team
    if state == "direct":
        post(team, kind="assign_task")
        start(paths, lead).finish("done")
    else:
        root = post(team, supervise=True)
        j = start(paths, lead)
        submit(j, "assign_task", member_id=analyst)
        j.finish("done")
        if state == "blocked":
            claim(paths).finish("blocked")
        else:
            w = start(paths, analyst)
            if state == "decision":
                submit(w, "request_decision", "请明确假设")
            if state == "stop":
                rooms.stop_commission(db, key, root.id, 1)
            if state == "revoke":
                form.members[1].materials.clear()
                rooms.save(db, EditRoom(**form.model_dump(), revision=1), key)
            w.finish(state if state in ("unknown", "failed") else "done")
            if state == "failed":
                fail = start(paths, lead)
                assert fail.team["data"]["kind"] == "delivery_failure"
                fail.finish("done")
    recover(paths)
    assert claim(paths) is None
    assert not any(p["kind"] == "supervision" for p in rooms.detail(db, key)["posts"])


def test_out_of_order_workers_receive_one_notice_for_a_stalled_inbox(paths, team):
    db, key, _, lead, analyst, keeper = team
    post(team, supervise=True)
    j = start(paths, lead)
    for member in (analyst, keeper):
        submit(j, "assign_task", member_id=member)
    a, b = start(paths, analyst), start(paths, keeper)
    b.finish("done")
    assert claim(paths) is None
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda job: job.finish("done"), [j, a]))
    reminder = start(paths, lead)
    assert len(reminder.team["data"]["pending"]) == 2
    reminder.finish("done")
    assert claim(paths) is None
    assert rooms.detail(db, key)["posts"][0]["supervision"]["status"] == "no_progress"


def test_cross_commission_budget_and_new_decision(paths, team):
    db, key, _, lead, *_ = team
    post(team, supervise=True)
    for i in range(supervision.PER_GOAL):
        assert rooms.detail(db, key)["supervision_limits"] == {
            "commission": supervision.PER_COMMISSION,
            "goal": supervision.PER_GOAL,
        }
        initial = start(paths, lead)
        initial.finish("done")
        j = start(paths, lead)
        assert j.team["data"]["follow_up_budget"]["goal_used"] == i + 1
        report = submit(j, "submit_report", "材料不足")["id"]
        j.finish("done")
        view = offer(team, report)
        assert view["goal_follow_ups_used"] == i + 1
        new = continue_form(view, report=True).model_copy(update={"supervise": True})
        rooms.send(db, key, new)
    last = start(paths, lead)
    last.finish("done")
    assert not claim(paths)
    assert rooms.detail(db, key)["posts"][-1]["supervision"]["status"] == "budget"


def test_a_new_decision_can_wake_the_lead_but_a_repeated_text_cannot(paths, team):
    _, _, _, lead, *_ = team
    post(team, supervise=True)
    start(paths, lead).finish("done")
    j = start(paths, lead)
    request = submit(j, "request_decision", "可否放宽?")["id"]
    j.finish("done")
    assert not claim(paths)
    post(team, kind="decision", reply_to=request, body="不得放宽")
    start(paths, lead).finish("done")
    j = start(paths, lead)
    assert j.team["data"]["reason"] == "no_report"
    j.finish("done", answer="请稍等")
    assert not claim(paths)


def test_no_wake_at_expense_of_a_reserved_return(paths, team):
    db, key, _, lead, analyst, _ = team
    root = post(team, supervise=True)
    owner = start(paths, lead)
    submit(owner, "assign_task", member_id=analyst)
    owner.finish("done")
    for i in range(rooms.MAX_DELIVERIES - 3):
        post(team, "follow_up", reply_to=root.id, body=f"第{i}项核对")
    start(paths, analyst).finish("done")
    for _ in range(rooms.MAX_DELIVERIES - 3):
        j = start(paths, lead)
        assert j.team["data"]["available_for_new_work"] == 0
        assert not j.team["data"]["pending"][0].get("can_remind")
        j.finish("done")
    assert claim(paths) is None
    assert rooms.detail(db, key)["posts"][0]["supervision"]["status"] == "budget"


def test_a_nested_question_is_only_returned_to_its_requester(paths, team):
    _, _, _, lead, analyst, keeper = team
    post(team, body="负责人私密预算", supervise=True)
    j = start(paths, lead)
    task = submit(j, "assign_task", "复核温度", member_id=analyst)["id"]
    j.finish("done")
    worker = start(paths, analyst)
    q = submit(worker, "send_message", "私下询问仪器", member_id=keeper)["id"]
    worker.finish("done")
    start(paths, keeper).finish("done")
    next_job = start(paths, analyst)
    assert next_job.session == worker.session and "负责人私密预算" not in str(next_job.team)
    assert submit(next_job, "close_task", task_id=q)["id"]
    assert submit(next_job, "submit_result", "仅核对温度", task_id=task)["id"]
    next_job.finish("done")
    last = start(paths, lead)
    assert "私下询问仪器" not in str(last.team)
    assert submit(last, "submit_report", "已说明限制")["id"]
    last.finish("done")
    assert not claim(paths)


def test_delivered_result_in_queue_is_visible_without_its_body_or_files(paths, team):
    _, _, _, lead, analyst, keeper = team
    post(team, supervise=True)
    j = start(paths, lead)
    a = submit(j, "assign_task", "先复查", member_id=analyst)["id"]
    b = submit(j, "assign_task", "再复查", member_id=keeper)["id"]
    j.finish("done")
    p = start(paths, analyst)
    w = start(paths, keeper)
    submit(p, "submit_result", "第一次", task_id=a)
    p.finish("done")
    first = start(paths, lead)
    submit(w, "submit_result", "尚未送达的特殊正文", task_id=b)
    w.finish("done")
    view = invoke(first, "list_tasks")
    assert "尚未送达的特殊正文" not in str(view)
    assert view["handoffs"] == [
        {"task_id": a, "recipient": analyst, "status": "delivered"},
        {"task_id": b, "recipient": keeper, "status": "returning"},
    ]
    assert submit(first, "assign_task", "再复查", member_id=keeper).get("error")
    first.finish("done")
    second = start(paths, lead)
    assert all(x["status"] == "delivered" for x in second.team["data"]["handoffs"])
    assert submit(second, "assign_task", "复查新版本", member_id=keeper)["id"]


def test_reminder_for_isolated_review_keeps_its_files_and_separate_session(paths, lab):
    from .test_followthrough import brief
    from .test_work import invoke
    from .test_work import start as begin

    _, _, lead, author, reviewer, _ = lab
    _, job = brief(paths, lab, supervise=True, require_review=True, isolated_review=True)
    task = submit(job, "assign_task", "制作数据表", member_id=author)["id"]
    job.finish("done")
    worker = begin(paths, author)
    invoke(worker, "write_output", name="counts.csv", text="n\n28")
    file = submit(worker, "submit_result", "作者私有说明", task_id=task, files=["counts.csv"])["files"][
        0
    ]
    worker.finish("done")
    owner = begin(paths, lead)
    ref = submit(owner, "request_review", "复核这一版", member_id=reviewer, artifact_ids=[file["id"]])[
        "id"
    ]
    owner.finish("done")
    initial = begin(paths, reviewer)
    initial.finish("done", answer="复核人草稿")
    follow = begin(paths, lead)
    assert "复核人草稿" not in str(follow.team)
    assert submit(follow, "remind_task", "请按原要求提交结果", task_id=ref)["id"]
    follow.finish("done")
    again = begin(paths, reviewer)
    assert initial.session == again.session and "作者私有说明" not in str(again.team)
    info = again.team["data"]
    assert info["isolated_review"] and info["review_required"]
    assert info["files"] == [file]
    assert submit(again, "submit_result", "已核实", task_id=ref, verdict="verified").get("error")
    assert invoke(again, "read_artifact", id=file["id"])["text"] == "n\n28"
    assert submit(again, "submit_result", "已核实", task_id=ref, verdict="verified")["id"]
    again.finish("done")
    final = begin(paths, lead)
    assert not submit(final, "submit_report", "已复核")["delivery_check"]["incomplete"]
