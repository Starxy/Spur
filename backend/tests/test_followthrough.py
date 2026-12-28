"""Cross-task delivery, actionable reports and isolated reviews."""

import pytest

from spur import rooms, service
from spur.db import Problem, new_id
from spur.jobs import claim
from spur.models import Member, Participant, Post, Room

from .test_work import invoke, start, submit
from .test_work import lab as lab


def brief(paths, lab, **kwargs):
    key, _, lead, *_ = lab
    post = Post(id=new_id(), revision=1, kind="brief", recipients=[lead], body="独立实验", **kwargs)
    rooms.send(paths.database, key, post)
    return post, start(paths, lead)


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
        id=new_id(), kind="brief", revision=1, body="比较", recipients=[lead], require_review=True
    )
    with pytest.raises(Problem, match="不同"):
        rooms.send(db, key, post)
    with pytest.raises(Problem, match="复核"):
        brief(paths, lab, require_review=True, expected_files=["figure.png"])
    assert claim(paths) is None
    assert rooms.detail(db, key)["review_issue"]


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
