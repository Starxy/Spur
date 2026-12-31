"""Cross-task delivery, actionable reports and isolated reviews."""

import pytest

from spur import rooms, service
from spur.db import Problem, init, new_id
from spur.jobs import claim
from spur.models import Member, Participant, Post, Room, Stage

from .test_work import invoke, start, submit
from .test_work import lab as lab


def brief(paths, lab, **kwargs):
    key, _, lead, *_ = lab
    post = Post(
        native_tools=False,
        id=new_id(),
        revision=1,
        kind="brief",
        recipients=[lead],
        body="独立实验",
        **kwargs,
    )
    rooms.send(paths.database, key, post)
    return post, start(paths, lead)


@pytest.mark.parametrize("missing", [0, 1, None])
def test_same_filename_in_two_assignments(paths, lab, missing):
    key, _, lead, writer, *_ = lab
    _, job = brief(paths, lab, expected_files=["summary.csv"])
    tasks = [
        submit(job, "assign_task", batch, member_id=writer, expected_files=["summary.csv"])["id"]
        for batch in ("A", "B")
    ]
    job.finish("done")
    for i, task in enumerate(tasks):
        j = start(paths, writer)
        if i != missing:
            invoke(j, "write_output", name="summary.csv", text=f"group,mean\n{i},15")
        submit(j, "submit_result", task_id=task, files=[] if i == missing else ["summary.csv"])
        j.finish("done")
    start(paths, lead).finish("done")
    j = start(paths, lead)
    check = invoke(j, "list_tasks")["delivery_check"]
    assert check["incomplete"] == (missing is not None)
    assert check["missing_files"] == ([] if missing is None else ["summary.csv"])
    assert check["missing_requirements"] == (
        [] if missing is None else [{"task_id": tasks[missing], "name": "summary.csv"}]
    )
    assert submit(j, "submit_report", "按批次列出交付情况")["delivery_check"] == check
    j.finish("done")
    assert rooms.detail(paths.database, key)["posts"][-1]["delivery_check"] == check
    row = service.overview(paths.database)["rooms"][0]
    assert row["issues"] == row["review_needed"] == int(missing is not None) and row["pending"] == 0


def test_delivery_outstanding_is_not_unfinished_work(paths, lab):
    _, j = brief(paths, lab, expected_files=["run.py"], require_review=True)
    submit(j, "submit_report", "材料不足")
    # The model sent its formal report before the connection was lost.
    j.finish("unknown")
    _, j = brief(paths, lab)
    submit(j, "submit_report", "普通文字")
    j.finish("done")
    row = service.overview(paths.database)["rooms"][0]
    assert row["issues"] == row["review_needed"] == 1 and row["reports"] == 2 and row["pending"] == 0


@pytest.mark.parametrize(
    "output,code,expected",
    [
        (b"31", 0, "different"),
        (None, 0, "missing"),
        (b"30", 1, "failed"),
        (None, None, "unknown"),
        (b"30", 0, None),
    ],
)
@pytest.mark.parametrize("lab", [True], indirect=True)
def test_objective_replay_is_visible_even_when_reviewer_passes(
    paths, lab, monkeypatch, output, code, expected
):
    key, _, lead, writer, peer, _ = lab
    root, j = brief(paths, lab, require_review=True, isolated_review=True)
    earlier = submit(j, "assign_task", "先前咨询", member_id=peer)["id"]
    task = submit(j, "assign_task", "计算", member_id=writer)["id"]
    j.finish("done")
    old = start(paths, peer)
    submit(old, "submit_result", "先前结论", task_id=earlier, request_id="return")
    old.finish("done")
    w = start(paths, writer)
    for name, text in [("run.py", "print(30)"), ("sum.csv", "30")]:
        invoke(w, "write_output", name=name, text=text)
    files = submit(w, "submit_result", task_id=task, files=["run.py", "sum.csv"])["files"]
    ids = [f["id"] for f in files]
    w.finish("done")
    start(paths, lead).finish("done")
    j = start(paths, lead)
    review = submit(j, "request_review", member_id=peer, artifact_ids=ids)["id"]
    j.finish("done")
    p = start(paths, peer)
    assert p.session != old.session and p.native != old.native and p.team["data"]["isolated_review"]
    assert "先前" not in str(p.team) and "send_message" not in p.tools
    assert submit(p, "submit_result", task_id=earlier).get("error")
    ask = submit(p, "request_decision", "确认范围")["id"]
    p.finish("done")
    rooms.send(
        paths.database,
        key,
        Post(id=new_id(), kind="decision", body="确认", recipients=[peer], revision=1, reply_to=ask),
    )
    again = start(paths, peer)
    assert again.session == p.session and again.native == p.native
    for i in ids:
        invoke(again, "read_artifact", id=i, task_id=review)

    def run(paths, folder, script, tick):
        if code is None:
            raise TimeoutError()
        if output:
            (folder / "outputs" / "sum.csv").write_bytes(output)
        return {"exit_code": code, "stdout": "复核人私有输出", "stderr": ""}

    monkeypatch.setenv("SPUR_EXEC_HOME", str(paths.codex))
    monkeypatch.setattr("spur.experiments.execute", run)
    receipt = invoke(again, "replay_python", task_id=review, artifact_id=ids[0], request_id="run")
    if expected == "different":
        # A later successful rerun cannot erase an earlier discrepancy.
        output = b"30"
        invoke(again, "replay_python", task_id=review, artifact_id=ids[0], request_id="retry")
    assert submit(
        again, "submit_result", "复核通过", verdict="verified", task_id=review, request_id="return"
    )["id"]
    again.finish("done")
    last = start(paths, lead)
    check = invoke(last, "list_tasks")["delivery_check"]
    assert "复核人私有输出" not in str(last.team)
    assert check["incomplete"] == bool(expected)
    assert [x["reason"] for x in check["replay_issues"]] == ([expected] if expected else [])
    if expected:
        assert check["replay_issues"][0]["task_id"] == review
        assert check["replay_issues"][0]["run_id"] == receipt["id"]
    assert submit(last, "submit_report")["delivery_check"] == check
    last.finish("done")
    assert rooms.detail(paths.database, key)["posts"][-1]["delivery_check"] == check
    assert service.overview(paths.database)["rooms"][0]["review_needed"] == int(bool(expected))
    assert rooms.send(paths.database, key, root)["id"] == root.id
    with pytest.raises(Problem):
        rooms.send(paths.database, key, root.model_copy(update={"isolated_review": False}))


def test_review_needs_distinct_writer_and_reviewer(paths, lab):
    _, form, lead, *_ = lab
    db = paths.database
    peer = service.save_member(
        db,
        Member(
            name="兼任",
            role="复核",
            runtime="agy",
            model="model",
            tools=["write_output", "read_artifact"],
        ),
    )
    key = rooms.save(
        db,
        Room(
            title="仅两人",
            goal="计算",
            kind="project",
            lead_id=lead,
            members=[
                form.members[0],
                Participant(member_id=peer["id"], revision=1, tools=peer["tools"]),
            ],
        ),
    )["id"]
    post = Post(
        native_tools=False,
        id=new_id(),
        kind="brief",
        revision=1,
        body="比较",
        recipients=[lead],
        require_review=True,
    )
    with pytest.raises(Problem, match="作者不能复核自己的文件"):
        rooms.send(db, key, post)
    with pytest.raises(Problem, match="复核"):
        brief(paths, lab, require_review=True, expected_files=["figure.png"])
    assert claim(paths) is None
    assert rooms.detail(db, key)["review_issue"]


@pytest.mark.parametrize("manual", [True, False])
def test_close_only_stalled_child(paths, lab, manual):
    key, _, lead, writer, *_ = lab
    db = paths.database
    root, j = brief(paths, lab)
    task = submit(j, "assign_task", "算均值", member_id=writer)["id"]
    j.finish("done")
    with pytest.raises(Problem):
        rooms.stop_commission(db, key, task, 1)
    w = start(paths, writer)
    w.finish("done", answer="口头完成")
    assert rooms.detail(db, key)["posts"][1]["can_close"]
    if manual:
        rooms.stop_commission(db, key, task, 1)
        with pytest.raises(Problem):
            rooms.stop_commission(db, key, task, 1)
        back = start(paths, lead)
        assert back.team["data"]["kind"] == "delivery_failure"
    else:
        rooms.send(
            db,
            key,
            Post(
                id=new_id(),
                kind="follow_up",
                revision=1,
                body="未收到结果时可先结束等待",
                recipients=[lead],
                reply_to=root.id,
            ),
        )
        back = start(paths, lead)
        assert invoke(back, "list_tasks")["pending"][0]["can_close"]
        args = dict(task_id=task, request_id="finish")
        assert submit(back, "close_task", "不再等待", **args)["id"]
        assert submit(back, "close_task", "不再等待", **args)["duplicate"]
    assert not invoke(back, "list_tasks")["pending"]
    if manual:
        replacement = submit(back, "assign_task", "改派给另一位同伴", member_id=lab[-1])["id"]
        assert submit(back, "submit_report").get("error")
        back.finish("done")
        other = start(paths, lab[-1])
        assert submit(other, "submit_result", "补交", task_id=replacement)["id"]
        other.finish("done")
        back = start(paths, lead)
    assert submit(back, "submit_report", "说明限制")["state"] == "submitted"
    back.finish("done")
    assert not claim(paths)
    posts = rooms.detail(db, key)["posts"]
    assert posts[2 if manual else 3]["kind"] == ("delivery_failure" if manual else "task_closed")
    assert not any(p["reply_to"] == task and p["kind"] == "submit_result" for p in posts)


def test_restart_preserves_commission_policy_and_rechecks_reports(paths, lab):
    key, _, lead, writer, *_ = lab
    db = paths.database
    _, job = brief(paths, lab, require_review=True, expected_files=["result.csv"])
    submit(job, "submit_report", "未提交文件")
    job.finish("done")
    root, job = brief(paths, lab, require_review=True)
    submit(job, "assign_task", "等待结果", member_id=writer)
    job.finish("done")
    start(paths, writer).finish("done")
    init(db)
    init(db)
    assert claim(paths) is None
    assert rooms.send(db, key, root)["id"] == root.id
    posts = rooms.detail(db, key)["posts"]
    assert len(posts) == 4 and posts[-1]["can_close"]
    assert not posts[2].get("isolated_review")
    row = service.overview(db)["rooms"][0]
    assert (row["review_needed"], row["issues"], row["pending"]) == (1, 2, 1)
    rooms.change_stage(db, key, Stage(stage="archived", revision=1))
    assert service.overview(db)["rooms"][0]["review_needed"] == 0
    rooms.change_stage(db, key, Stage(stage="active", revision=2))
    row = service.overview(db)["rooms"][0]
    assert (row["review_needed"], row["issues"], row["pending"]) == (1, 1, 0)
    assert not claim(paths)


def test_direct_incomplete_return_does_not_count_unsubmitted_drafts(paths, lab):
    key, _, _, writer, *_ = lab
    db = paths.database
    root = Post(
        native_tools=False,
        id=new_id(),
        kind="assign_task",
        revision=1,
        recipients=[writer],
        body="写程序",
        expected_files=["run.py"],
    )
    rooms.send(db, key, root)
    j = start(paths, writer)
    assert invoke(j, "write_output", name="run.py", text="print(1)")["size"]
    assert submit(j, "submit_result", task_id=root.id)["delivery_check"]["incomplete"]
    j.finish("done")
    row = service.overview(db)["rooms"][0]
    assert row["issues"] == row["results"] == row["review_needed"] == 1
    assert row["reports"] == row["pending"] == 0


def test_awaiting_decision_cannot_be_closed_but_unreturned_continuation_can(paths, lab):
    db = paths.database
    key, _, lead, writer, *_ = lab
    _, j = brief(paths, lab)
    task = submit(j, "assign_task", member_id=writer)["id"]
    j.finish("done")
    w = start(paths, writer)
    ask = submit(w, "request_decision", "如何处理缺样？")["id"]
    w.finish("failed")
    with pytest.raises(Problem):
        rooms.stop_commission(db, key, task, 1)
    rooms.send(
        db,
        key,
        Post(
            id=new_id(), revision=1, body="说明缺口", kind="decision", recipients=[writer], reply_to=ask
        ),
    )
    w = start(paths, writer)
    with pytest.raises(Problem):
        rooms.stop_commission(db, key, task, 1)
    w.finish("done", answer="只提供口头说明")
    assert rooms.detail(db, key)["posts"][1]["can_close"]
    rooms.stop_commission(db, key, task, 1)
    back = start(paths, lead)
    assert submit(back, "submit_report", "材料不足")["state"] == "submitted"
    back.finish("done")
    assert claim(paths) is None


def test_isolated_reviews_do_not_block_or_cancel_sibling_tasks(paths, lab):
    db = paths.database
    key, _, lead, writer, reviewer, _ = lab
    _, j = brief(paths, lab, require_review=True, isolated_review=True)
    assert submit(j, "assign_task", member_id=reviewer, expected_files=["result.csv"]).get("error")
    task = submit(j, "assign_task", member_id=writer, expected_files=["result.csv"])["id"]
    j.finish("done")
    j = start(paths, writer)
    invoke(j, "write_output", name="result.csv", text="total\n30")
    ids = [x["id"] for x in submit(j, "submit_result", task_id=task, files=["result.csv"])["files"]]
    j.finish("done")
    j = start(paths, lead)
    other = submit(j, "assign_task", "此前结论", member_id=reviewer)["id"]
    first, second = [
        submit(j, "request_review", body, member_id=reviewer, artifact_ids=ids)["id"]
        for body in ["复核一", "复核二"]
    ]
    j.finish("done")
    prior = start(paths, reviewer)
    ask = submit(prior, "request_decision", "旧任务的结论")["id"]
    prior.finish("done")
    a = start(paths, reviewer)
    assert [p["id"] for p in a.team["data"]["pending"]] == [first]
    assert "结论" not in str(a.team["data"])
    assert submit(a, "submit_result", task_id=other).get("error")
    rooms.send(
        db,
        key,
        Post(
            id=new_id(),
            kind="follow_up",
            revision=1,
            body="复核一补充",
            recipients=[reviewer],
            reply_to=first,
        ),
    )
    a.finish("done")
    b = start(paths, reviewer)
    assert len({prior.native, a.native, b.native}) == 3
    assert [p["id"] for p in b.team["data"]["pending"]] == [second]
    assert invoke(b, "read_artifact", task_id=first, id=ids[0]).get("error")
    invoke(b, "read_artifact", task_id=second, id=ids[0])
    assert submit(b, "submit_result", verdict="verified", task_id=second)["state"] == "queued"
    b.finish("done")
    again = start(paths, reviewer)
    assert again.native == a.native
    again.finish("failed")
    start(paths, lead).finish("done")
    notice = start(paths, lead)
    assert notice.team["data"]["failure"]["task_id"] == first
    assert [p["id"] for p in notice.team["data"]["pending"]] == [other]
    notice.finish("done")
    rooms.send(
        db,
        key,
        Post(id=new_id(), kind="decision", revision=1, body="确认", recipients=[reviewer], reply_to=ask),
    )
    resumed = start(paths, reviewer)
    assert resumed.native == prior.native
    submit(resumed, "submit_result", task_id=other)
    resumed.finish("done")
    final = start(paths, lead)
    assert submit(final, "submit_report")["state"] == "submitted"
    final.finish("done")
    assert not claim(paths)


def test_reserved_return_closes_a_stalled_task_once(paths, lab, monkeypatch):
    key, _, lead, writer, *_ = lab
    db = paths.database
    monkeypatch.setattr(rooms, "MAX_DELIVERIES", 3)
    _, j = brief(paths, lab)
    task = submit(j, "assign_task", member_id=writer, expected_files=["run.py"])["id"]
    j.finish("done")
    start(paths, writer).finish("done")
    posts = rooms.detail(db, key)["posts"]
    assert posts[1]["can_close"] and not posts[0]["can_follow_up"]
    reminder = Post(
        id=new_id(), revision=1, kind="follow_up", body="补交", recipients=[writer], reply_to=task
    )
    with pytest.raises(Problem, match="保留"):
        rooms.send(db, key, reminder)
    rooms.stop_commission(db, key, task, 1, "按现有证据汇报")
    with pytest.raises(Problem):
        rooms.send(db, key, reminder)
    back = start(paths, lead)
    assert "按现有证据汇报" in back.body
    assert not back.team["data"]["remaining"]
    assert not back.team["data"]["pending"]
    assert submit(back, "submit_report", "仅有口头答复")["delivery_check"]["missing_files"] == ["run.py"]
    back.finish("done")
    assert not claim(paths)


@pytest.mark.parametrize("lab", [True], indirect=True)
def test_interrupted_review_retains_replay_evidence_without_a_verdict(paths, lab, monkeypatch):
    from .test_work import handoff

    key, _, lead, _, peer, _ = lab
    j, ids, _ = handoff(paths, lab)
    task = submit(j, "request_review", member_id=peer, artifact_ids=ids)["id"]
    j.finish("done")
    p = start(paths, peer)
    for file in ids:
        invoke(p, "read_artifact", id=file, task_id=task)

    def run(paths, folder, script, tick):
        return {"exit_code": 0, "stdout": "不转发", "stderr": ""}

    monkeypatch.setenv("SPUR_EXEC_HOME", str(paths.codex))
    monkeypatch.setattr("spur.experiments.execute", run)
    invoke(p, "replay_python", task_id=task, artifact_id=ids[0], request_id="replay")
    p.finish("failed")
    back = start(paths, lead)
    check = back.team["data"]["delivery_check"]
    assert check["incomplete"] and check["review_count"] == 0
    assert check["replay_issues"][0]["reason"] == "missing"
    assert "不转发" not in str(back.team)
    assert submit(back, "submit_report")["delivery_check"] == check
    back.finish("done")
    assert rooms.detail(paths.database, key)["posts"][-1]["delivery_check"] == check
    assert service.overview(paths.database)["rooms"][0]["review_needed"] == 1
