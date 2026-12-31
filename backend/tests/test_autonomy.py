"""Exercise a one-question study through the real scheduler and tool boundary."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from spur import goals, materials, native, rooms, service
from spur.db import Problem, init, new_id, transaction
from spur.jobs import claim
from spur.models import Member, Participant, ReviseGoal, Room

from .test_teams import invoke, post, start, submit


def group(paths, *, n=2, ask=True, multi=True):
    path = paths.database
    people = []
    with transaction(path) as db:
        for i in range(n + 1):
            tools = ["convene"] if not i and multi else []
            person = service.save_member(
                db,
                Member(
                    name=["负责人", "甲", "乙", "丙"][i],
                    role="复核" + str(i),
                    model="synthetic",
                    runtime="agy" if i == 1 else "codex",
                    tools=tools,
                ),
            )
            item = materials.upload(db, f"合成{i}.csv", f"n\n{42 if i == 1 else 37}\n81\n".encode())
            people.append(
                Participant(
                    member_id=person["id"],
                    revision=1,
                    materials=[item["id"]],
                    tools=tools,
                    can_ask=not i and ask,
                    duty=f"职责{i}",
                )
            )
        form = Room(
            kind="project",
            title="独立比较",
            goal="对照方案",
            lead_id=people[0].member_id,
            members=people,
        )
        key = rooms.save(db, form)["id"]
    return path, key, form, *(p.member_id for p in people)


def measure(job, tool, *, unit="人", row=1, **kw):
    fact = {"label": "共同样本", "source": job.materials[0], "column": "n", "rows": [row], "unit": unit}
    return submit(job, tool, "共同样本={{共同样本}}" + unit, facts=[fact], **kw)


def challenge(job, members, request_id="plan", reason="检查分母是否一致"):
    return submit(
        job,
        "discuss_plan",
        "建议留出有两次观测者，什么会推翻这个设计？",
        member_ids=members,
        request_id=request_id,
        reason=reason,
    )


def response(reply, action="change"):
    return {"reply_id": reply, "action": action, "reason": "固定同一批样本，另查失访影响。"}


def test_question_is_idempotent_opt_in_only_and_isolated_from_other_commissions(paths):
    team = group(paths)
    db, key, _, lead, *peers = team
    with pytest.raises(ValidationError):
        post(team, kind="assign_task", autonomous=True)
    with pytest.raises(ValidationError):
        post(team, autonomous=True, goal={"question": "另一目标"})
    ordinary = post(team, supervise=True, goal={"question": "核对"})
    old = start(paths, lead)
    assert "study" not in old.team["data"] and "discuss_plan" not in old.tools
    assert challenge(old, peers).get("error")
    assert submit(old, "submit_report", "此前的报告", review_actions=[response(new_id())]).get("error")
    assert submit(old, "submit_report", "此前的报告")["id"]
    old.finish("done")
    assert rooms.send(db, key, ordinary)["id"] == ordinary.id
    root = post(team, body="两次测量怎样比较？", autonomous=True)
    assert rooms.send(db, key, root)["id"] == root.id
    with pytest.raises(Problem):
        rooms.send(db, key, root.model_copy(update={"autonomous": False}))
    owner = start(paths, lead)
    assert owner.session != old.session and "此前的报告" not in native.prompt(owner, [])
    data = owner.team["data"]
    assert data["study"]["step"] == "choose" and data["research_goal"]["question"] == root.body
    assert "discuss_plan" in owner.tools and "discuss_plan" in native.prompt(owner, [])
    assert "分配任务" in challenge(owner, peers)["error"]
    detail = rooms.detail(db, key)["posts"][-1]
    assert detail["autonomous"] and detail["supervision"]["enabled"]
    assert detail["deliveries"][0]["attempts"][0]["scope"]["study"]["step"] == "choose"


def test_two_results_require_plan_review_and_all_real_opinions_before_report(paths):
    team = group(paths)
    db, key, _, lead, a, b = team
    root = post(team, body="提出比较方案", autonomous=True)
    lead_job = start(paths, lead)
    contacts = invoke(lead_job, "list_members")["members"]
    tasks = [
        submit(lead_job, "assign_task", f"调查 {i}", member_id=p["address"])["id"]
        for i, p in enumerate(contacts)
    ]
    assert invoke(lead_job, "list_tasks")["study"]["step"] == "waiting"
    assert "error" in challenge(lead_job, [a, b])
    lead_job.finish("done")
    first = start(paths, a)
    assert first.team["data"]["study"] == {"role": "investigator"}
    assert "discuss_plan" not in first.tools
    r1 = measure(
        first, "submit_result", task_id=tasks[0], takeaway="私有摘记", limitations="未排除失访"
    )["id"]
    first.finish("done")
    second = start(paths, b)
    assert r1 not in native.prompt(second, [])
    partial = start(paths, lead)
    assert partial.team["data"]["study"]["step"] == "waiting"
    r2 = measure(second, "submit_result", task_id=tasks[1])["id"]
    second.finish("done")
    pending = invoke(partial, "list_tasks")
    assert r2 not in str(pending) and pending["study"]["step"] == "waiting"
    assert "error" in challenge(partial, [a, b])
    partial.finish("done")
    ready = start(paths, lead)
    state = ready.team["data"]["study"]
    assert state["step"] == "discuss" and state["basis"] == [r1, r2]
    assert {s["kind"] for s in state["signals"]} == {"conflict", "limit", "combine"}
    assert "私有摘记" not in native.prompt(ready, [])
    assert "discuss_plan" in submit(ready, "submit_report")["error"]
    assert "error" in challenge(ready, [a, a])
    plan = challenge(ready, [a, b])
    assert challenge(ready, [a, b])["duplicate"]
    assert "error" in challenge(ready, [a, b], reason="换一个理由")
    assert "error" in submit(
        ready,
        "convene",
        "建议留出有两次观测者，什么会推翻这个设计？",
        member_ids=[a, b],
        request_id="plan",
    )
    ready.finish("done")
    replies = []
    for i, (member, stance) in enumerate([(a, "revise"), (b, "uncertain")]):
        peer = start(paths, member)
        question = plan["questions"][i]["message_id"]
        assert peer.team["data"]["study"] == {"role": "reviewer", "message_id": question}
        assert "检查分母是否一致" not in native.prompt(peer, [])
        assert r1 not in native.prompt(peer, []) and r2 not in native.prompt(peer, [])
        assert "stance" in submit(peer, "reply_message", "缺少立场", message_id=question)["error"]
        args = dict(message_id=question, stance=stance, request_id="reply")
        reply = submit(peer, "reply_message", "需考虑选择偏倚", **args)
        assert submit(peer, "reply_message", "需考虑选择偏倚", **args)["duplicate"]
        assert "error" in submit(
            peer, "reply_message", "需考虑选择偏倚", **{**args, "stance": "support"}
        )
        replies.append(reply["id"])
        peer.finish("done")
    final = start(paths, lead)
    state = final.team["data"]["study"]
    assert state["step"] == "report" and [r["reply_id"] for r in state["opinions"]] == replies
    assert "review_actions" in submit(final, "submit_report")["error"]
    for bad in ([response(new_id()), response(replies[0])], [response(replies[0])] * 2, [{}]):
        assert "error" in submit(final, "submit_report", review_actions=bad)
    actions = [response(replies[0]), response(replies[1], "open")]
    assert "limitations" in submit(final, "submit_report", review_actions=actions)["error"]
    args = dict(review_actions=actions, limitations="仍需核对分母", request_id="answer")
    assert submit(final, "submit_report", "按两次记录做敏感性分析。", **args)["state"] == "submitted"
    assert submit(final, "submit_report", "按两次记录做敏感性分析。", **args)["duplicate"]
    final.finish("done")
    assert claim(paths) is None
    init(db)
    history = rooms.detail(db, key)["posts"]
    assert len(history) == 10 and all(p["root_id"] == root.id for p in history)
    assert [p["seq"] for p in history if not p["sender_id"]] == [history[0]["seq"]]
    assert history[5]["plan_review"]["basis"] == [r1, r2]
    assert history[8]["delivered_with"] == history[7]["id"]
    assert history[-1]["plan_report"]["actions"] == actions
    assert history[-1]["plan_report"]["limits"] == ["open", "conflict"]
    assert history[7]["deliveries"][0]["attempts"][0]["scope"]["study"]["opinions"] == replies
    assert history[-1]["draft"]["state"] == "pending"
    assert len([p for p in history if p.get("draft")]) == 5
    assert not any(p.get("review") for p in history)


def delegate(paths, team, verified=False):
    lead, other = team[3:5]
    root = post(team, autonomous=True)
    owner = start(paths, lead)
    task = submit(owner, "assign_task", member_id=other)["id"]
    owner.finish("done")
    j = start(paths, other)
    if verified:
        result = measure(j, "submit_result", task_id=task)
    else:
        result = submit(j, "submit_result", "初步建议", task_id=task)
    j.finish("done")
    return root, result["id"], start(paths, lead)


def test_single_supported_answer_does_not_force_a_meeting_or_additional_cost(paths):
    team = group(paths, n=1)
    _, _, owner = delegate(paths, team, True)
    assert owner.team["data"]["study"]["step"] == "report"
    assert not owner.team["data"]["study"]["signals"]
    assert submit(owner, "submit_report", "共同样本={{共同样本}}")["id"]
    owner.finish("done")
    assert claim(paths) is None


@pytest.mark.parametrize("peers", [0, 1, 2])
def test_autonomous_lead_can_answer_directly_without_creating_unneeded_work(paths, peers):
    team = group(paths, n=peers)
    db, key, _, lead, *_ = team
    post(team, body="把这个标题改成问句。", autonomous=True)
    owner = start(paths, lead)
    state = owner.team["data"]["study"]
    assert state["step"] == ("choose" if peers else "report")
    assert not state["limits"] and not state["opinions"]
    assert "不要求先分配任务" in native.prompt(owner, [])
    answer = "两次测量的差异来自哪里？"
    assert submit(owner, "submit_report", answer)["state"] == "submitted"
    owner.finish("done")
    assert claim(paths) is None
    posts = rooms.detail(db, key)["posts"]
    assert [p["kind"] for p in posts] == ["brief", "submit_report"]
    assert posts[1]["body"] == answer and not posts[1]["plan_report"]["limits"]


def test_permissions_are_not_expanded_and_missing_review_is_explicit(paths):
    team = group(paths, n=1, ask=False, multi=False)
    _, _, owner = delegate(paths, team)
    state = owner.team["data"]["study"]
    assert state["step"] == "limited" and state["limits"] == ["no_permission"]
    assert "discuss_plan" not in owner.tools and "error" in challenge(owner, [new_id()])
    assert "limitations" in submit(owner, "submit_report")["error"]
    assert submit(owner, "submit_report", "缺依据", limitations="缺少同伴复核")["id"]
    owner.finish("done")
    assert claim(paths) is None


def test_no_convene_allows_one_reviewer_and_concurrent_retries_share_one_delivery(paths):
    team = group(paths, multi=False)
    _, _, owner = delegate(paths, team)
    assert owner.team["data"]["study"]["max_reviewers"] == 1
    assert "error" in challenge(owner, team[4:6])
    with ThreadPoolExecutor(max_workers=3) as pool:
        attempts = list(pool.map(lambda _: challenge(owner, [team[4]]), range(3)))
    assert len({a["id"] for a in attempts}) == 1 and sum("duplicate" in a for a in attempts) == 2
    owner.finish("done")
    peer = start(paths, team[4])
    q = attempts[0]["id"]
    assert submit(peer, "reply_message", stance="support", message_id=q)["id"]
    peer.finish("done")
    final = start(paths, team[3])
    assert final.team["data"]["study"]["step"] == "report"
    assert final.team["data"]["study"]["rounds"] == 1


def test_new_conflict_requires_second_check_and_does_not_restart_forever(paths):
    team = group(paths, n=1)
    root, _, lead = delegate(paths, team, True)
    actions = []
    for round in range(2):
        challenge_id = challenge(lead, [team[4]], "r" + str(round))["id"]
        lead.finish("done")
        peer = start(paths, team[4])
        reply = measure(
            peer,
            "reply_message",
            message_id=challenge_id,
            row=2,
            unit="人" if not round else "样本",
            stance="revise",
        )
        actions.append(response(reply["id"]))
        peer.finish("done")
        lead = start(paths, team[3])
        state = lead.team["data"]["study"]
        assert state["step"] == ("discuss" if not round else "limited")
        assert "error" in submit(lead, "submit_report", review_actions=actions)
    assert "error" in challenge(lead, [team[4]], "third")
    assert submit(lead, "submit_report", limitations="不同单位不能直接比较", review_actions=actions)[
        "id"
    ]
    lead.finish("done")
    assert rooms.detail(team[0], team[1])["posts"][-1]["plan_report"]["limits"] == [
        "round_limit",
        "conflict",
    ]
    assert claim(paths) is None


def test_review_cannot_cover_revised_research_goal(paths):
    team = group(paths, n=1)
    root, _, job = delegate(paths, team)
    q = challenge(job, [team[4]])["id"]
    job.finish("done")
    peer = start(paths, team[4])
    result = submit(peer, "reply_message", message_id=q, stance="support")["id"]
    peer.finish("done")
    goals.revise(
        team[0],
        team[1],
        root.id,
        ReviseGoal(
            id=new_id(),
            revision=1,
            goal_revision=1,
            goal={"question": "改为检查另外的条件"},
            reason="更改目标",
        ),
    )
    delivery = claim(paths)
    assert delivery and delivery.member["id"] == team[3]
    assert delivery.team["data"]["study"]["step"] == "discuss"
    assert "updated" in {s["kind"] for s in delivery.team["data"]["study"]["signals"]}
    assert result == delivery.team["data"]["study"]["opinions"][0]["reply_id"]
    assert delivery.team["data"]["study"]["revision"] == 2


def test_repeated_values_do_not_manufacture_another_conflict_or_silently_choose(paths):
    team = group(paths, n=1)
    _, _, lead = delegate(paths, team, True)
    q = challenge(lead, [team[4]])["id"]
    lead.finish("done")
    peer = start(paths, team[4])
    first = measure(peer, "reply_message", message_id=q, row=2, stance="revise")["id"]
    peer.finish("done")
    lead = start(paths, team[3])
    assert lead.team["data"]["study"]["step"] == "discuss"
    another = challenge(lead, [team[4]], "clarify")["id"]
    lead.finish("done")
    peer = start(paths, team[4])
    second = measure(peer, "reply_message", message_id=another, row=2, stance="support")["id"]
    peer.finish("done")
    lead = start(paths, team[3])
    state = lead.team["data"]["study"]
    assert state["step"] == "report" and len(state["signals"][0]["via"]) == 2
    actions = [response(first), response(second)]
    assert "limitations" in submit(lead, "submit_report", "不提数字", review_actions=actions)["error"]
    chosen = {"label": "共同样本", "via": second, "reason": "复核后采用第二行对应的目标人群"}
    assert (
        submit(
            lead,
            "submit_report",
            "按复核口径共同样本={{共同样本}}人。",
            review_actions=actions,
            citations=[chosen],
        )["state"]
        == "submitted"
    )
    lead.finish("done")
    report = rooms.detail(team[0], team[1])["posts"][-1]
    assert report["body"] == "按复核口径共同样本=81人。"
    assert report["evidence"]["facts"][0]["choice"] == chosen["reason"]
    assert not report["plan_report"]["limits"]


def test_ordinary_consultation_cannot_masquerade_as_a_plan_review(paths):
    team = group(paths)
    _, _, lead = delegate(paths, team)
    saved = submit(lead, "send_message", "请补充", member_id=team[5])
    lead.finish("done")
    peer = start(paths, team[5])
    assert "error" in submit(peer, "reply_message", message_id=saved["id"], stance="support")
    assert submit(peer, "reply_message", message_id=saved["id"])["id"]
    peer.finish("done")
    lead = start(paths, team[3])
    assert lead.team["data"]["study"]["rounds"] == 0
    assert "discuss_plan" in submit(lead, "submit_report")["error"]


def test_budget_preserves_the_result_and_never_charges_a_forbidden_review(paths, monkeypatch):
    monkeypatch.setattr(rooms, "MAX_DELIVERIES", 3)
    team = group(paths, n=1)
    _, _, lead = delegate(paths, team)
    state = lead.team["data"]["study"]
    assert state["limits"] == ["budget"] and state["max_reviewers"] == 0
    assert challenge(lead, [team[4]]).get("error")
    assert "error" in submit(lead, "submit_report")
    assert submit(lead, "submit_report", "供讨论", limitations="额度不足，未复核。")["id"]
    lead.finish("done")
    assert claim(paths) is None
    history = rooms.detail(team[0], team[1])["posts"]
    assert not any(p.get("plan_review") for p in history)
    assert sum(len(p["deliveries"]) for p in history) == 3


def test_current_review_does_not_cover_undelivered_peer(paths):
    team = group(paths)
    root, _, lead = delegate(paths, team)
    pending = challenge(lead, [team[4], team[5]])
    lead.finish("done")
    first = start(paths, team[4])
    one = submit(first, "reply_message", "确认证据", message_id=pending["id"], stance="support")["id"]
    first.finish("done")
    second = start(paths, team[5])
    earlier = start(paths, team[3])
    assert earlier.team["data"]["study"]["opinions"] == [{"reply_id": one, "stance": "support"}]
    two = submit(
        second,
        "reply_message",
        "反例仍在",
        message_id=pending["questions"][1]["message_id"],
        stance="revise",
    )["id"]
    second.finish("done")
    visible = invoke(earlier, "list_tasks")
    assert two not in str(visible) and "反例仍在" not in str(visible)
    assert visible["study"]["step"] == "waiting"
    assert "error" in submit(earlier, "submit_report", review_actions=[response(one)])
    earlier.finish("done")
    lead = start(paths, team[3])
    assert [r["reply_id"] for r in lead.team["data"]["study"]["opinions"]] == [one, two]
    assert submit(lead, "submit_report", review_actions=[response(one), response(two)])["id"]
    lead.finish("done")
    assert claim(paths) is None


def test_follow_up_preserves_the_proposal_and_does_not_count_a_private_answer(paths):
    team = group(paths, n=1)
    _, _, lead = delegate(paths, team)
    q = challenge(lead, [team[4]])["id"]
    lead.finish("done")
    peer = start(paths, team[4])
    peer.finish("done", answer="只写了草稿，还未提交")
    follow = start(paths, team[3])
    data = follow.team["data"]
    assert data["study"]["step"] == "waiting" and not data["study"]["opinions"]
    assert data["reason"] == "missing_return" and "只写了草稿，还未提交" not in str(data)
    assert submit(follow, "remind_task", "请正式答复", task_id=q)["id"]
    follow.finish("done")
    again = start(paths, team[4])
    assert again.session == peer.session and again.team["data"]["study"] == {
        "role": "reviewer",
        "message_id": q,
    }
    r = submit(again, "reply_message", "建议修改", message_id=q, stance="revise")["id"]
    again.finish("done")
    last = start(paths, team[3])
    assert submit(last, "submit_report", review_actions=[response(r)])["id"]
    last.finish("done")
    assert claim(paths) is None


def test_failed_investigation_never_becomes_a_review_or_synthetic_result(paths):
    team = group(paths, n=1)
    post(team, autonomous=True)
    lead = start(paths, team[3])
    submit(lead, "assign_task", member_id=team[4])
    lead.finish("done")
    peer = start(paths, team[4])
    peer.finish("failed", error="不可转发的诊断")
    final = start(paths, team[3])
    assert "不可转发的诊断" not in str(final.team)
    state = final.team["data"]["study"]
    assert state["step"] == "limited" and state["limits"] == ["no_results", "missing_return"]
    assert "error" in challenge(final, [team[4]])
    assert "error" in submit(final, "submit_report")
    assert submit(final, "submit_report", "无结论", limitations="未取得调查结果")["id"]
    final.finish("done")
    assert claim(paths) is None
    history = rooms.detail(team[0], team[1])["posts"]
    assert not any(p.get("stance") or p["kind"] == "submit_result" for p in history)
    assert history[-1]["plan_report"]["limits"] == ["no_results", "missing_return"]
