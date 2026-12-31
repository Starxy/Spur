"""One long-lived project, researcher-defined tasks and separate discussions."""

import pytest

from spur import agenda, inbox, native, rooms, service
from spur.db import Problem, init, new_id, transaction
from spur.jobs import claim
from spur.models import EditRoom, Post

from .test_agenda import add, request
from .test_teams import post, start, submit
from .test_teams import team as team


@pytest.mark.parametrize("native_tools", [True, False])
@pytest.mark.parametrize("kind", ["message", "assign_task", "brief"])
def test_task_prompts_ask_for_the_answer_first(paths, team, native_tools, kind):
    _, _, _, lead, *_ = team
    task = add(team, title="能否合并两批结果？", prompt="私下的委托草稿")
    link = (
        {"topic_id": task["id"]}
        if kind == "message"
        else {"project_question": {"id": task["id"], "version": task["version"]}}
    )
    post(team, kind, body="目前能确定哪些差异？", native_tools=native_tools, **link)
    job = claim(paths)
    assert job and job.member["id"] == lead
    text = native.prompt(job, [])
    assert task["title"] in text and task["prompt"] not in text
    assert "目前能确定哪些差异？" in text and "首段用一两句话直接回答" in text
    assert ("body 首段" in text) == (kind != "message")


def test_routine_task_can_be_assigned_without_creating_a_research_goal(paths, team):
    path, key, form, lead, *_ = team
    task = add(team, title="核对图注与文件名", prompt="仅供本人查看的草稿")
    other = add(team, title="整理复核记录")
    direct = Post.model_validate(
        {**request(task, lead).model_dump(), "goal": None, "body": "检查两张图"}
    )
    sent = rooms.send(path, key, direct)
    assert rooms.send(path, key, direct) == sent
    for reference in [None, request(other, lead).project_question]:
        with pytest.raises(Problem, match="操作编号"):
            rooms.send(path, key, direct.model_copy(update={"project_question": reference}))
    job = start(paths, lead)
    assert job.team["data"]["project_task"] == task["title"]
    assert "research_goal" not in job.team["data"] and "草稿" not in str(job.team["data"])
    submit(job, "submit_result", "已提交结果", task_id=direct.id)
    job.finish("done")
    assert rooms.detail(path, key)["posts"][0]["project_question"]["id"] == task["id"]
    form.members[1].materials.clear()
    rooms.save(path, EditRoom(**form.model_dump(), revision=1), key)
    view = inbox.snapshot(path)
    item = next(i for i in view["questions"] if i["id"] == task["id"])
    assert item["has_work"] and not item["report_id"]
    assert not view["reports"] and "已提交结果" not in str(view)


def test_queued_discussion_keeps_the_task_title_at_send_time(paths, team):
    path, key, _, lead, *_ = team
    task = add(team, title="核对原始记录")
    post(team, "message", topic_id=task["id"])
    changed = add(team, id=task["id"], version=1, title="整理图表")
    post(team, "message", topic_id=task["id"])
    for saved in [task, changed]:
        job = start(paths, lead)
        assert job.team["data"]["project_task"] == saved["title"]
        job.finish("done")
    assert inbox.snapshot(path, key)["questions"][0]["discussed"]


def test_project_description_does_not_replace_the_context_of_work_already_sent(paths, team):
    path, key, room, lead, *_ = team
    original = post(team, "message", body="对齐队列")
    new = EditRoom(**{**room.model_dump(), "goal": "修订后的长期目标"}, revision=1)
    assert rooms.save(path, new, key)["epoch"] == 1
    first = start(paths, lead)
    assert first.team["data"]["goal"] == room.goal
    first.finish("done", answer="已对齐")
    post(team, "message", revision=2, body="补实验")
    next_job = start(paths, lead)
    assert next_job.team["data"]["goal"] == new.goal
    next_job.finish("done")
    a, b = rooms.detail(path, key)["posts"]
    assert a["id"] == original.id and a["revision"] == 1 and b["revision"] == 2
    assert a["deliveries"][0]["session_id"] == b["deliveries"][0]["session_id"]


def test_task_topics_are_quiet_until_sent_and_have_separate_histories(paths, team):
    path, key, room, lead, peer, *_ = team
    task = add(team, title="复核导出范围", prompt="仅供研究者编辑的委托草稿")
    second = add(team, title="更新图注", blocker="等新图")
    form = agenda.Topic(revision=1, id=new_id(), title="复查时间戳")
    extra = agenda.add_topic(path, key, task["id"], form)
    assert extra == agenda.add_topic(path, key, task["id"], form)
    assert claim(paths) is None
    before = rooms.detail(path, key)
    assert len(before["topics"]) == 3 and not before["posts"]
    assert before["questions"][1]["blocker"] == "等新图"

    post(team, "note", [], topic_id=task["id"], body="仅此讨论可接续")
    first = post(team, "message", body="核对原件", topic_id=task["id"])
    job = start(paths, lead)
    data = job.team["data"]
    assert data["title"] == room.title and data["project_task"] == task["title"]
    assert data["topic"] == "任务讨论" and "委托草稿" not in str(data)
    assert "仅此讨论可接续" in str(data["recent_group_excerpts"])
    job.finish("done", answer="第一个答复")
    init(path)
    for topic in (extra["id"], second["id"], None):
        post(team, "message", topic_id=topic, body="另一条消息")
        job = start(paths, lead)
        assert not job.team["data"]["recent_group_excerpts"]
        job.finish("done", answer="其他答复")
    post(team, "message", [lead, peer], topic_id=task["id"], body="回到第一项", quote_post=first.id)
    for person in [lead, peer]:
        job = start(paths, person)
        excerpts = str(job.team["data"]["recent_group_excerpts"])
        assert "第一个答复" in excerpts and "其他答复" not in excerpts
        job.finish("done")
    posts = rooms.detail(path, key)["posts"]
    sessions = [p["deliveries"][0]["session_id"] for p in posts if p["deliveries"]]
    assert len(set(sessions)) == 4 and sessions[0] == sessions[-1]
    assert posts[-1]["topic_id"] == task["id"]
    assert not service.overview(path)["chats"]


def test_task_and_topic_guards_apply_to_quotes_retries_and_completion(team):
    path, key, room, lead, *_ = team
    task = add(team)
    other = add(team, title="另一项工作")
    msg = post(team, "message", topic_id=task["id"])
    assert rooms.send(path, key, msg)["id"] == msg.id
    with pytest.raises(Problem):
        rooms.send(path, key, msg.model_copy(update={"topic_id": other["id"]}))
    with pytest.raises(Problem):
        post(team, "message", quote_post=msg.id, topic_id=other["id"])
    with pytest.raises(Problem):
        rooms.send(path, key, request(other, lead).model_copy(update={"quote_post": msg.id}))
    elsewhere = rooms.save(path, room.model_copy(update={"title": "第二个课题"}))["id"]
    with pytest.raises(Problem):
        rooms.send(path, elsewhere, msg.model_copy(update={"id": new_id()}))
    with pytest.raises(Problem):
        agenda.add_topic(
            path, elsewhere, task["id"], agenda.Topic(revision=1, id=new_id(), title="跨课题")
        )
    closed = add(team, id=other["id"], version=1, title=other["title"], resolution="已核实提交的文件")
    with pytest.raises(Problem):
        post(team, "message", topic_id=closed["id"])
    with pytest.raises(Problem):
        agenda.add_topic(path, key, closed["id"], agenda.Topic(revision=1, id=new_id(), title="已完成"))
    assert rooms.detail(path, key)["stage"] == "active"
    add(team, id=closed["id"], version=2, title=closed["title"])
    post(team, "message", topic_id=closed["id"])
    assert len(rooms.detail(path, key)["posts"]) == 2


def test_task_can_reuse_only_the_selected_public_return_in_a_discussion(paths, team):
    path, key, _, lead, peer, *_ = team
    experiment = add(team, title="核对数据")
    later = add(team, title="补充说明")
    work = request(experiment, lead).model_copy(update={"kind": "brief"})
    rooms.send(path, key, work)
    job = start(paths, lead)
    private_task = submit(job, "assign_task", "组内分工", member_id=peer)["id"]
    job.finish("done")
    peer_job = start(paths, peer)
    private = submit(peer_job, "submit_result", "私有回复", task_id=private_task)["id"]
    peer_job.finish("done")
    job = start(paths, lead)
    report = submit(job, "submit_report", "可引用的正式报告")["id"]
    job.finish("done")
    with pytest.raises(Problem):
        post(team, "message", topic_id=later["id"], quote_post=private)
    post(team, "message", topic_id=later["id"], quote_post=report, body="按这个版本补充说明")
    follow = start(paths, lead)
    data = follow.team["data"]
    assert data["quote"] == "可引用的正式报告" and data["quote_author"] == "知远"
    assert "私有回复" not in str(data) and "组内分工" not in str(data)
    follow.finish("done")
    assert not rooms.detail(path, key)["questions"][0]["resolution"]
    with transaction(path, write=False) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_topic_preserves_model_but_not_retired_mode_across_messages(paths, team):
    path, key, original, lead, *_ = team
    first = add(team)
    other = add(team, title="下一项")
    choice = {"runtime": "agy", "model": "topic-model"}
    post(team, "message", topic_id=first["id"], engines={lead: choice})
    with transaction(path) as db:
        db.execute("UPDATE task_topics SET native_tools=0 WHERE id=?", (first["id"],))
    post(team, "message", topic_id=first["id"], native_tools=None)
    post(team, "message", topic_id=other["id"], native_tools=None)
    post(team, "message", native_tools=None)
    rooms.send(path, key, request(first, lead))
    info = rooms.detail(path, key)
    assert info["engines"] == {}
    a, b = info["topics"]
    assert all("native_tools" not in topic for topic in (a, b))
    assert a["engines"] == {lead: choice}
    assert not b["engines"]
    turns = [p["deliveries"][0] for p in info["posts"]]
    assert [t["native_tools"] for t in turns] == [False, True, True, True, True]
    assert [t["engine"]["runtime"] for t in turns] == ["agy", "agy", "codex", "codex", "codex"]
    assert len({t["session_id"] for t in turns}) == 4
    original.members[1].materials.clear()
    changed = rooms.save(path, EditRoom(**original.model_dump(), revision=1), key)
    assert changed["epoch"] == 2
    # Public context is isolated, but this private assignment never received the peer's file.
    preserved = start(paths, lead)
    assert preserved.id == turns[-1]["id"]
    preserved.finish("done")
    assert claim(paths) is None
    assert all(
        t["deliveries"][0]["status"] == "cancelled" for t in rooms.detail(path, key)["posts"][:-1]
    )
    with pytest.raises(Problem):
        post(team, "message", topic_id=first["id"], revision=2, quote_post=info["posts"][0]["id"])
    post(team, "message", topic_id=first["id"], revision=2)
    job = start(paths, lead)
    assert not job.team["data"]["recent_group_excerpts"]
    job.finish("done")
