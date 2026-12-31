"""Public room discussions use the regular delivery and receipt path."""

import pytest

from spur import inbox, native, rooms, service, worker
from spur.db import Problem, init, new_id, transaction
from spur.jobs import claim, recover
from spur.models import DiscussionMode, EditRoom, Participant, Room, Stage, TurnEngine

from .test_agenda import add
from .test_teams import member, post
from .test_teams import team as team


def switch(team, mode, topic_id=None, revision=1):
    path, key = team[:2]
    rooms.set_discussion_mode(path, key, DiscussionMode(revision=revision, mode=mode, topic_id=topic_id))
    return rooms.detail(path, key)


def test_switching_modes_is_quiet_and_named_replies_stay_named(paths, team):
    path, key, _, lead, *_ = team
    assert rooms.detail(path, key)["discussion_mode"] == "named"
    assert switch(team, "auto")["discussion_mode"] == "auto"
    assert switch(team, "named")["discussion_mode"] == "named"
    assert claim(paths) is None
    post(team, "message", [lead])
    first = claim(paths)
    first.sending()
    first.finish("done", answer="@方差 请核对。")
    assert claim(paths) is None


def speak(paths, expected):
    job = claim(paths)
    assert job and job.member["id"] == expected
    assert not job.team["tools"]
    assert claim(paths) is None
    job.sending()
    job.accepted(job.id)
    return job


def test_peers_take_turns_with_latest_public_reply_and_can_call_back(paths, team):
    path, key, _, lead, peer, keeper = team
    switch(team, "auto")
    post(team, "message", [lead, peer, keeper], discussion_mode="auto", body="讨论记录")
    first = speak(paths, lead)
    assert "@小数" in native.prompt(first, [])
    assert "同时收到问题的人" not in native.prompt(first, [])
    first.finish("done", answer="发现缺失值，请@小数 核对编号。")
    second = speak(paths, keeper)
    assert "发现缺失值" in native.prompt(second, [])
    assert "知远" in native.prompt(second, [])
    second.finish("done", answer="缺少编号 17。@知远 是否剔除？")
    third = speak(paths, lead)
    assert third.session == first.session and "缺少编号 17" in native.prompt(third, [])
    third.finish("done", answer="先保留。")
    last = speak(paths, peer)
    assert "先保留" in native.prompt(last, [])
    last.finish("done", answer="建议做敏感性分析。")
    assert claim(paths) is None
    (record,) = rooms.detail(path, key)["posts"]
    assert record["discussion_mode"] == "auto"
    assert [t["member_id"] for t in record["deliveries"]] == [lead, keeper, lead, peer]


def test_stopped_round_keeps_completed_quotes_and_suppresses_a_late_pass(paths, team):
    path, key, _, lead, peer, keeper = team
    switch(team, "auto")
    msg = post(team, "message", [lead, peer, keeper], discussion_mode="auto")
    first = speak(paths, lead)
    first.finish("done", answer="已经核实了第 3 条。")
    second = speak(paths, peer)
    rooms.stop_commission(path, key, msg.id, 1)
    second.finish("done", answer="[[PASS]]")
    assert claim(paths) is None
    finished, skipped = rooms.detail(path, key)["posts"][0]["deliveries"]
    assert finished["current"] and not skipped["answer"]
    assert any(e["kind"] == "pass" for e in skipped["events"])
    switch(team, "named")
    post(team, "message", [keeper], quote_turn=first.id)
    following = speak(paths, keeper)
    assert following.team["data"]["quote"] == finished["answer"]
    assert "[[PASS]]" not in native.prompt(following, [])


def test_stopped_unknown_receipt_can_be_checked_without_waking_anyone(paths, team, monkeypatch):
    path, key, _, lead, peer, keeper = team
    switch(team, "auto")
    msg = post(team, "message", [peer, lead, keeper], discussion_mode="auto")
    speak(paths, peer).finish("done", answer="第一条已核实。")
    pending = claim(paths)
    pending.connected(new_id(), "isolated", "synthetic", "start")
    pending.sending()
    pending.accepted(new_id())
    switch(team, "named")
    recover(paths)
    uncertain = rooms.detail(path, key)["posts"][0]["deliveries"][-1]
    assert uncertain["current"] and uncertain["status"] == "unknown"
    assert inbox.snapshot(path, key)["issues"][0]["id"] == msg.id
    switch(team, "auto")
    monkeypatch.setattr(worker.codex, "receipt", lambda *_: {"status": "done", "answer": "[[PASS]]"})
    worker.reconcile(paths, pending.id)
    checked = rooms.detail(path, key)["posts"][0]["deliveries"][-1]
    assert not checked["answer"] and checked["status"] == "done"
    assert not inbox.snapshot(path, key)["issues"]
    assert claim(paths) is None


def test_full_roster_reserves_every_seat_and_never_exceeds_the_limit(paths):
    path = paths.database
    people = [member(path, f"校对{i:02}") for i in range(16)]
    group = Room(
        title="轮流校对",
        kind="group",
        members=[Participant(member_id=mid, revision=1) for mid in people],
    )
    key = rooms.save(path, group)["id"]
    team = (path, key, group, *people)
    switch(team, "auto")
    post(team, "message", people, discussion_mode="auto")
    for index, mid in enumerate(people):
        job = speak(paths, mid)
        assert len(job.team["data"]["group_discussion"]["replies"]) == min(index, 7)
        job.finish("done", answer=f"第 {index} 项请 @校对00 确认。")
    assert claim(paths) is None
    turns = rooms.detail(path, key)["posts"][0]["deliveries"]
    assert len(turns) == rooms.MAX_DELIVERIES
    assert any("本轮上限" in e["title"] for e in turns[-1]["events"])


@pytest.mark.parametrize("phase", ["queued", "running", "blocked"])
def test_switch_back_stops_only_live_discussion_and_late_results_cannot_restart_it(paths, team, phase):
    path, key, _, lead, peer, *_ = team
    switch(team, "auto")
    first = post(team, "message", [lead, peer], discussion_mode="auto")
    speak(paths, lead).finish("done", answer="请核对。")
    if phase == "running":
        running = speak(paths, peer)
    if phase == "blocked":
        claim(paths).finish("blocked", error="未连接")
    post(team, "assign_task", [lead])
    switched = switch(team, "named")
    original = switched["posts"][0]
    assert original["stopped_at"] and original["discussion_mode"] == "auto"
    assert original["deliveries"][0]["answer"] == "请核对。"
    assert (
        original["deliveries"][-1]["status"]
        == {"running": "stopping", "queued": "cancelled", "blocked": "closed"}[phase]
    )
    switch(team, "auto")
    if phase == "running":
        running.finish("done", answer="@知远 晚到的答复。")
    assert claim(paths).team["data"]["kind"] == "assign_task"
    assert claim(paths) is None
    assert rooms.send(path, key, first)["id"] == first.id
    assert claim(paths) is None
    with pytest.raises(Problem, match="模式"):
        post(team, "message", [peer])


def test_upgrade_preserves_v25_room_history_and_unsent_work(paths, team):
    path, key, _, lead, peer, *_ = team
    post(team, "message", [lead])
    speak(paths, lead).finish("done", answer="已保存")
    post(team, "message", [peer])
    with transaction(path) as db:
        # Recreate v25's original delivery table, including its unique constraint.
        db.executescript("""
            DROP TABLE group_discussions;
            DROP TABLE auto_group_chats;
            ALTER TABLE room_deliveries RENAME TO newer;
            CREATE TABLE room_deliveries (
                turn_id TEXT PRIMARY KEY REFERENCES turns(id),
                post_id TEXT NOT NULL REFERENCES room_posts(id),
                member_id TEXT NOT NULL REFERENCES members,
                UNIQUE (post_id,member_id)
            ) STRICT;
            INSERT INTO room_deliveries SELECT turn_id,post_id,member_id FROM newer;
            DROP TABLE newer;
            PRAGMA user_version = 25;
        """)
    init(path)
    init(path)
    group = rooms.detail(path, key)
    assert group["discussion_mode"] == "named"
    assert group["posts"][0]["deliveries"][0]["answer"] == "已保存"
    speak(paths, peer).finish("done", answer="已读")
    with transaction(path, write=False) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_duplicate_checks_include_mode_and_all_future_speakers(paths, team):
    path, key, _, lead, peer, keeper = team
    switch(team, "auto")
    engine = TurnEngine(runtime="codex", model="speaker-model", effort="high")
    msg = post(
        team,
        "message",
        [lead, peer, keeper],
        discussion_mode="auto",
        native_tools=True,
        engines={peer: engine, keeper: None},
    )
    for changes in (
        {"discussion_mode": "named"},
        {"engines": {keeper: None}},
        {"engines": {peer: engine}},
        {"native_tools": False},
    ):
        with pytest.raises(Problem, match="操作编号"):
            rooms.send(path, key, msg.model_copy(update=changes))
    assert rooms.send(path, key, msg)["id"] == msg.id
    first = speak(paths, lead)
    first.finish("done", answer="原件共有 30 行。")
    next_job = speak(paths, peer)
    assert next_job.native_tools and next_job.requested_effort == "high"
    assert next_job.member["model"] == "speaker-model"
    assert next_job.member["runtime"] == "codex"
    assert "原件共有 30 行" in native.prompt(next_job, [])
    assert not next_job.member["skills"] and "assign_task" not in next_job.tools
    assert rooms.send(path, key, msg)["id"] == msg.id
    assert claim(paths) is None


def test_silent_or_duplicate_turns_keep_receipts_but_never_become_public_text(paths, team):
    path, key, _, lead, peer, keeper = team
    switch(team, "auto")
    post(team, "message", [lead, peer, keeper], discussion_mode="auto")
    speak(paths, lead).finish("done", answer="样本数为 52。")
    second = speak(paths, peer)
    assert "[[PASS]]" in native.prompt(second, [])
    second.finish("done", answer="  [[PASS]]\n")
    third = speak(paths, keeper)
    assert "样本数为 52。" in native.prompt(third, [])
    assert "PASS" not in str(third.team["data"]["group_discussion"]["replies"])
    third.finish("done", answer="样本数为 52。")
    assert claim(paths) is None
    replies = rooms.detail(path, key)["posts"][0]["deliveries"]
    assert [t["answer"] for t in replies] == ["样本数为 52。", "", ""]
    for skipped in replies[1:]:
        assert skipped["attempts"][0]["outcome"] == "done"
        assert any(event["kind"] == "pass" for event in skipped["events"])
    switch(team, "named")
    post(team, "message", [lead])
    named = speak(paths, lead)
    assert "PASS" not in native.prompt(named, [])
    named.finish("done", answer="[[PASS]]")
    assert rooms.detail(path, key)["posts"][-1]["deliveries"][0]["answer"] == "[[PASS]]"


def test_only_real_mentions_take_priority_and_no_loop_can_exhaust_the_roster(paths, team):
    path, key, _, lead, peer, keeper = team
    switch(team, "auto")
    post(team, "message", [lead, peer, keeper], discussion_mode="auto")
    speak(paths, lead).finish(
        "done",
        answer=(
            "本人 @知远，联系人 a@小数。\n> @小数 引文\n代码 `@小数`。\n```\n@小数\n```\n@小数点 不在场。"
        ),
    )
    speak(paths, peer).finish("done", answer="核对哪一版？ @知远 请确认。")
    speak(paths, lead).finish("done", answer="@方差 核对第二版。")
    speak(paths, peer).finish("done", answer="@知远 还有问题吗？")
    speak(paths, keeper).finish("done", answer="@方差 是否复核？")
    assert claim(paths) is None
    assert len(rooms.detail(path, key)["posts"][0]["deliveries"]) == 5


def test_topic_mode_and_stop_are_local_to_one_discussion(paths, team):
    _, _, _, lead, peer, *_ = team
    task = add(team)
    other = add(team, title="另一个任务")
    group = switch(team, "auto", task["id"])
    assert group["discussion_mode"] == "named"
    assert [t["discussion_mode"] for t in group["topics"]] == ["auto", "named"]
    post(team, "message", [lead, peer], discussion_mode="auto", topic_id=task["id"])
    speak(paths, lead).finish("done", answer="不要混入另一个讨论")
    post(team, "message", [lead], topic_id=other["id"])
    add(team, id=task["id"], version=1, resolution="已经解决")
    other_job = speak(paths, lead)
    assert "不要混入" not in native.prompt(other_job, [])
    assert "group_discussion" not in other_job.team["data"]
    other_job.finish("done", answer="@方差 还要再查吗？")
    assert claim(paths) is None


def test_new_question_supersedes_old_but_not_notes_or_a_retry(paths, team):
    path, key, _, lead, peer, *_ = team
    switch(team, "auto")
    first = post(team, "message", [lead, peer], body="原问题", discussion_mode="auto")
    speak(paths, lead).finish("done", answer="研究方案一")
    post(team, "note", [], body="仅供记录")
    post(team, "decision", [], body="决定")
    current = speak(paths, peer)
    assert current.body == "原问题"
    assert rooms.send(path, key, first)["id"] == first.id
    assert not current.stopping()
    next_post = post(team, "message", [lead, peer], body="换个问题", discussion_mode="auto")
    assert current.stopping()
    current.finish("done", answer="@知远 迟到的答复")
    speak(paths, lead).finish("done", answer="新方向")
    assert rooms.send(path, key, first)["id"] == first.id
    next_job = speak(paths, peer)
    assert next_job.team["data"]["id"] == next_post.id
    assert "迟到" not in native.prompt(next_job, [])
    assert "新方向" in native.prompt(next_job, [])
    next_job.finish("done", answer="确认")
    assert claim(paths) is None


def test_recovery_pause_and_revocation_never_replay_a_completed_reply(paths, team):
    path, key, form, lead, peer, *_ = team
    switch(team, "auto")
    post(team, "message", [lead, peer], discussion_mode="auto")
    speak(paths, lead).finish("done", answer="@方差 请核对。")
    rooms.change_stage(path, key, Stage(revision=1, stage="paused"))
    assert not claim(paths)
    rooms.change_stage(path, key, Stage(revision=2, stage="active"))
    blocked = claim(paths)
    blocked.finish("blocked", error="未连接")
    service.action(path, blocked.id, "retry")
    assert claim(paths).id == blocked.id
    recover(paths)
    second = speak(paths, peer)
    assert second.id == blocked.id
    updated = form.model_dump()
    updated["members"][1]["materials"] = []
    rooms.save(path, EditRoom(**updated, revision=3), key)
    second.finish("done", answer="@知远 仅旧名册能看。")
    assert not claim(paths)
    group = rooms.detail(path, key)
    assert group["discussion_mode"] == "named"
    post(team, "message", [lead], revision=4)
    after = speak(paths, lead)
    assert "仅旧名册" not in native.prompt(after, [])
    assert not after.team["data"]["recent_group_excerpts"]
