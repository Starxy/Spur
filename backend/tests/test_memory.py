import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from spur import memory, rooms
from spur.db import Problem, new_id
from spur.jobs import GoalChanged, claim
from spur.models import EditRoom
from spur.native import prompt

from .test_agenda import add
from .test_goals import continue_form, offer
from .test_teams import post, start, submit
from .test_teams import team as team


def save(team, body, *, room=False, **kw):
    path, key, *_ = team
    form = memory.Note(
        **{
            **dict(
                id=new_id(),
                version=0,
                body=body,
                room_id=key if room else None,
                room_revision=1 if room else None,
            ),
            **kw,
        }
    )
    item = memory.save(path, form)
    assert memory.save(path, form) == item
    return {k: item[k] for k in ("id", "version")}


def find(team, **options):
    return memory.search(team[0], memory.Search(**options))["items"]


def test_chinese_and_short_phrase_search_without_leaking_old_editions(team):
    path, key, form, *_ = team
    note = save(team, "记录复核规则 Beta-1")
    q = add(team)
    specific = save(team, '记录两次试验 "OR" 负结果 σ', room=True, question_id=q["id"])
    save(team, "记录原始资料", room=True)
    other = rooms.save(path, form.model_copy(update={"title": "乙"}))["id"]
    assert len(find(team, query="记录")) == len(find(team, query="beta-1")) == 1
    assert len(find(team, room_id=key, query="记录")) == 3
    assert len(find(team, room_id=key, query="记录", view="available")) == 2
    assert len(find(team, room_id=key, question_id=q["id"], view="available")) == 3
    scoped = find(team, room_id=key, question_id=q["id"], local_only=True)
    assert [m["id"] for m in scoped] == [specific["id"]]
    assert [m["body"] for m in find(team, room_id=key, local_only=True)] == ["记录原始资料"]
    assert len(find(team, room_id=other, query="负结果")) == 0
    assert find(team, room_id=key, query='"OR"')[0]["id"] == specific["id"]
    assert not find(team, room_id=other, query='" OR *')
    next_note = save(team, "另订办法", **note)
    assert not find(team, query="记录复核")
    with pytest.raises(Problem):
        save(team, "冲突", **note)
    with pytest.raises(Problem):
        save(team, "跨范围", room=True, **next_note)
    save(team, "另订办法", retired=True, **next_note)
    assert not find(team)
    assert find(team, view="retired")[0]["retired"]
    assert [m["version"] for m in memory.history(path, note["id"], None)] == [3, 2, 1]
    assert not memory.history(path, specific["id"], other)


def test_selected_notes_reach_only_owner_and_are_in_receipt(paths, team):
    path, key, _, lead, peer, *_ = team
    q = add(team)
    notes = [
        save(team, "团队汇报方法"),
        save(team, "甲课题前提", room=True),
        save(team, "本问题的例外", room=True, question_id=q["id"]),
    ]
    save(team, "未选单独记忆", room=True)
    root = post(
        team, project_question={"id": q["id"], "version": 1}, memories=notes, goal={"question": "比较"}
    )
    first = start(paths, lead)
    body = prompt(first, [])
    assert "未选单独记忆" not in body and all(
        t in body for t in ("团队汇报方法", "甲课题前提", "本问题的例外")
    )
    task = submit(first, "assign_task", "核对", member_id=peer)["id"]
    first.finish("done")
    teammate = start(paths, peer)
    assert "selected_memories" not in teammate.team["data"] and "本问题的例外" not in prompt(
        teammate, []
    )
    assert submit(teammate, "submit_result", task_id=task)["state"] == "queued"
    teammate.finish("done")
    saved = rooms.detail(path, key)["posts"][0]
    assert [m["scope"] for m in saved["memories"]] == ["team", "project", "question"]
    receipt = saved["deliveries"][0]["attempts"][0]["scope"]
    assert [i["id"] for i in receipt["memories"]] == [n["id"] for n in notes]
    assert "本问题的例外" not in json.dumps(receipt, ensure_ascii=False)
    assert rooms.send(path, key, root)["id"] == root.id
    with pytest.raises(Problem):
        rooms.send(path, key, root.model_copy(update={"memories": []}))


def test_claim_rechecks_even_if_memory_changes_while_preparing(paths, team):
    note = save(team, "待修订文字")
    post(team, goal={"question": "查先例"}, memories=[note])
    job = claim(paths)
    assert "待修订文字" in prompt(job, [])
    save(team, "更新但未勾选的文字", **note)
    with pytest.raises(GoalChanged):
        job.sending()
    job.finish("queued")
    refreshed = claim(paths)
    assert "待修订文字" not in prompt(refreshed, []) and "更新但未勾选的文字" not in prompt(
        refreshed, []
    )
    refreshed.sending()
    refreshed.finish("done")
    selected = rooms.detail(team[0], team[1])["posts"][0]
    assert selected["memories"][0]["latest_version"] == 2
    assert not any(
        a["sent_at"] and a["scope"].get("memories") for a in selected["deliveries"][0]["attempts"]
    )


def test_report_keeps_original_note_and_separate_update_marker(paths, team):
    path, key, _, lead, *_ = team
    note = save(team, "定稿前需两个结局", room=True)
    post(team, goal={"question": "设计比较"}, memories=[note])
    job = start(paths, lead)
    submit(job, "submit_report", "按两个结局安排")
    job.finish("done")
    prior = rooms.detail(path, key)["posts"][0]
    assert prior["memories"][0]["latest_version"] == 1
    new = save(team, "只留一个主要终点", room=True, **note)
    posts = rooms.detail(path, key)["posts"]
    selected = posts[0]["memories"][0]
    assert selected["version"] == 1 and selected["body"] == "定稿前需两个结局"
    assert selected["latest_version"] == 2 and not selected["now_retired"]
    assert posts[0]["deliveries"] == prior["deliveries"]
    assert "只留一个主要终点" not in json.dumps(posts, ensure_ascii=False)
    assert posts[-1]["body"] == "按两个结局安排"
    save(team, "只留一个主要终点", room=True, retired=True, **new)
    selected = rooms.detail(path, key)["posts"][0]["memories"][0]
    assert selected["latest_version"] == 3 and selected["now_retired"]


def test_reject_wrong_scope_duplicate_and_stale_links(team):
    path, key, form, lead, *_ = team
    q = add(team)
    other = rooms.save(path, form.model_copy(update={"title": "另一课题"}))["id"]
    note = save(team, "只在此问题可用", room=True, question_id=q["id"])
    with pytest.raises(ValidationError):
        post(team, memories=[note, note], goal={"question": "一"})
    with pytest.raises(Problem, match="范围"):
        post(team, memories=[note], goal={"question": "一"})
    project = save(team, "不跨课题", room=True)
    with pytest.raises(Problem):
        post((path, other, form, lead), memories=[project], goal={"question": "二"})
    with pytest.raises(Problem):
        save(team, "越界", room=True, room_id=other, question_id=q["id"])
    assert not rooms.detail(path, key)["posts"]
    form.members[1].materials.clear()
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    assert not find(team, room_id=key, view="available")
    with pytest.raises(Problem, match="范围"):
        post(team, revision=2, memories=[project], goal={"question": "三"})


def test_task_note_from_report_only_for_matching_continuation(paths, team):
    path, key, _, lead, *_ = team
    root = post(team)
    job = start(paths, lead)
    report = submit(job, "submit_report", "结论")["id"]
    job.finish("done")
    q = add(team)
    with pytest.raises(Problem):
        save(team, "不相干", room=True, source_post=report, question_id=q["id"])
    note = save(team, "旧稿缺对照", room=True, root_id=root.id, source_post=report)
    assert find(team, view="available", room_id=key, root_id=root.id)[0]["source_post"] == report
    with pytest.raises(Problem):
        post(team, memories=[note], goal={"question": "新课题"})
    follow = continue_form(offer(team, report))
    follow = type(follow).model_validate({**follow.model_dump(), "memories": [note]})
    rooms.send(path, key, follow)
    assert "旧稿缺对照" in prompt(start(paths, lead), [])


def test_concurrent_update_one_winner_and_stable_paging(team):
    ref = save(team, "第一版")

    def rewrite(i):
        try:
            return save(team, "改稿" + str(i), **ref)
        except Problem:
            return None

    with ThreadPoolExecutor(2) as workers:
        assert sum(map(bool, workers.map(rewrite, [1, 2]))) == 1
    for i in range(45):
        save(team, "附录编号" + str(i))
    query = memory.Search(query="附录编号")
    first = memory.search(team[0], query)
    second = memory.search(team[0], query.model_copy(update={"offset": first["next"]}))
    assert second["next"] is None and len({m["id"] for m in first["items"] + second["items"]}) == 45
