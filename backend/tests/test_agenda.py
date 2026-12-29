from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from spur import agenda, rooms
from spur.db import Problem, new_id, transaction
from spur.models import Post, Stage

from .test_goals import continue_form, offer
from .test_teams import start, submit
from .test_teams import team as team


def add(team, **values):
    path, key, _, lead, *_ = team
    fields = dict(id=new_id(), revision=1, version=0, title="两类材料能否一起用？", owner_id=lead)
    form = agenda.Question(**{**fields, **values})
    row = agenda.save(path, key, form)
    assert agenda.save(path, key, form) == row
    return row


def request(q, owner):
    return Post(
        id=new_id(),
        kind="assign_task",
        body=q["title"],
        revision=1,
        recipients=[owner],
        project_question={"id": q["id"], "version": q["version"]},
        goal={"question": q["title"]},
    )


def test_reopen_keeps_decision_and_summary_without_publishing_private_text(team):
    path, key, _, _, *_ = team
    q = add(team)

    def update(n, text):
        return agenda.save(
            path,
            key,
            agenda.Question(id=q["id"], revision=1, version=n, title=q["title"], resolution=text),
        )

    closed = update(1, "尚未获准")
    with transaction(path, write=False) as db:
        row = next(r for r in rooms.summaries(db) if r["id"] == key)
        assert row["question_count"] == row["resolved_count"] == 1 and not row["preview"]
    reopened = update(2, "")
    assert reopened == update(2, "")
    with transaction(path, write=False) as db:
        assert agenda.history(db, key, q["id"]) == [reopened, closed, q]
        with pytest.raises(Problem):
            agenda.history(db, new_id(), q["id"])
        assert not next(r for r in rooms.summaries(db) if r["id"] == key)["resolved_count"]


def test_plan_does_not_send_then_link_to_root_and_followup(paths, team):
    path, key, _, lead, *_ = team
    q = add(team, phase="资源调查", prompt="对齐版本")
    before = rooms.detail(path, key)
    assert before["questions"] == [q] and not before["posts"]
    form = request(q, lead)
    assert rooms.send(path, key, form) == rooms.send(path, key, form)
    with pytest.raises(Problem, match="已有委托"):
        add(team, id=q["id"], version=1, resolution="采纳")
    job = start(paths, lead)
    ref = submit(job, "submit_result", "待补材料", task_id=form.id)["id"]
    job.finish("done")
    after = rooms.detail(path, key)
    assert after["posts"][0]["project_question"] == form.project_question.model_dump()
    assert after["questions"][0]["resolution"] == ""
    follow = continue_form(offer(team, ref, brief=False))
    rooms.send(path, key, follow)
    assert rooms.detail(path, key)["posts"][-1]["project_question"]["id"] == q["id"]


def test_edit_reassign_and_resolve_conflicts(team):
    path, key, team_form, lead, peer, *_ = team
    q = add(team)
    newer = add(team, id=q["id"], version=1, owner_id=peer)
    other = rooms.save(path, team_form.model_copy(update={"title": "另一个课题"}))["id"]
    with pytest.raises(Problem, match="找不到"):
        rooms.send(path, other, request(newer, peer))
    with pytest.raises(Problem, match="已更新"):
        rooms.send(path, key, request(q, lead))
    with pytest.raises(Problem, match="不符"):
        rooms.send(path, key, request(newer, lead))
    with pytest.raises(Problem, match="变化"):
        add(team, id=q["id"], version=1, prompt="不同内容")
    resolved = add(team, id=q["id"], version=2, resolution="先补资料")
    with pytest.raises(Problem, match="已有结论"):
        rooms.send(path, key, request(resolved, lead))
    assert not rooms.detail(path, key)["posts"]
    assert not rooms.detail(path, other)["questions"]
    assert not rooms.detail(path, other)["posts"]


def test_simultaneous_dispatch_has_one_owner(team):
    path, key, _, lead, *_ = team
    q = add(team)

    def issue(_):
        try:
            return rooms.send(path, key, request(q, lead))
        except Problem:
            return None

    with ThreadPoolExecutor(2) as pool:
        assert sum(map(bool, pool.map(issue, range(4)))) == 1
    assert len(rooms.detail(path, key)["posts"]) == 1


def test_only_project_members_and_controlled_assignment(team):
    path, key, _, lead, *_ = team
    with pytest.raises(Problem, match="接手人"):
        add(team, owner_id=new_id())
    with pytest.raises(ValidationError):
        Post(
            kind="note",
            body="说明",
            revision=1,
            id=new_id(),
            project_question={"id": new_id(), "version": 1},
        )
    rooms.change_stage(path, key, Stage(stage="archived", revision=1))
    with pytest.raises(Problem, match="归档"):
        add(team, revision=2)
