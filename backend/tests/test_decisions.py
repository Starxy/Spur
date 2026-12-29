"""Member alternatives are proposals, never a human mandate or an execution grant."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from spur import rooms, service
from spur.db import Problem, init, new_id, transaction
from spur.jobs import claim
from spur.models import Post

from .test_teams import post, start, submit
from .test_teams import team as team

A = {"label": "继续维护三种", "impact": "保留历史可比性，维护成本不变。", "recommended": True}
B = {"label": "只比较共同样本", "impact": "可以先排查缺失对结果的影响，不能外推。", "recommended": False}
OPTIONS = [A, B]


def ask(job, options=OPTIONS):
    return submit(job, "request_decision", "样本缺失，先做哪一步？", "ask1", options=options)


@pytest.mark.parametrize("choice", [B["label"], None])
def test_choice_and_free_text_remain_distinct_even_with_the_same_body(paths, team, choice):
    path, key, _, lead, *_ = team
    post(team)
    before = start(paths, lead)
    question = ask(before)["id"]
    assert ask(before)["duplicate"]
    assert "error" in ask(before, OPTIONS[::-1])
    assert "error" in ask(before, [A, {**B, "impact": "更换依据"}])
    assert "error" in submit(before, "request_decision", "样本缺失，先做哪一步？", "ask1")
    assert "error" in submit(before, "submit_report")
    before.finish("done")
    q = rooms.detail(path, key)["posts"][-1]
    assert q["options"] == OPTIONS and "choice" not in q
    assert service.overview(path)["rooms"][0]["decisions"] == 1
    assert not claim(paths)
    with pytest.raises(Problem, match="原请示"):
        post(team, "decision", reply_to=question, choice="自行决定", body="自行决定")
    assert len(rooms.detail(path, key)["posts"]) == 2
    assert not claim(paths)
    body = B["label"] + "\n只用本地表格。"
    reply = post(team, "decision", reply_to=question, choice=choice, body=body)
    assert rooms.send(path, key, reply)["id"] == reply.id
    with pytest.raises(Problem):
        rooms.send(path, key, reply.model_copy(update={"choice": None if choice else B["label"]}))
    answer = rooms.detail(path, key)["posts"][-1]
    assert answer.get("choice") == choice and answer["body"] == body
    resumed = start(paths, lead)
    assert resumed.native == before.native and resumed.tools == before.tools
    assert resumed.body == body
    assert resumed.team["data"]["in_reply_to"]["options"] == OPTIONS
    assert resumed.team["data"]["researcher_choice"] == choice
    assert submit(resumed, "submit_report")["state"] == "submitted"
    resumed.finish("done")
    assert not claim(paths)


def test_parallel_answers_deliver_only_one_choice_to_the_original_requester(paths, team):
    path, key, _, _, peer, *_ = team
    post(team, "assign_task", [peer])
    first = start(paths, peer)
    ref = ask(first)["id"]
    first.finish("done")

    def answer(option):
        try:
            post(team, "decision", [peer], reply_to=ref, choice=option["label"], body=option["label"])
        except Problem:
            return None
        return option["label"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        winners = list(filter(None, pool.map(answer, OPTIONS)))
    assert len(winners) == 1
    result = rooms.detail(path, key)["posts"][-1]
    assert result["choice"] == winners[0] and result["recipients"] == [peer]
    resumed = start(paths, peer)
    assert resumed.team["data"]["researcher_choice"] == winners[0]
    resumed.finish("done")
    assert not claim(paths)


@pytest.mark.parametrize(
    "invalid",
    [
        [A],
        [A, B, B, B, B],
        "a,b",
        [A, {**B, "recommended": True}],
        [A, {**B, "recommended": 1}],
        [A, {**B, "label": "a\nb"}],
        [A, {**B, "impact": ""}],
        [A, {**B, "grant": True}],
        [{**A, "label": "A"}, {**B, "label": "ａ "}],
    ],
)
def test_malformed_suggestions_do_not_reserve_a_reply_or_consume_the_request_id(paths, team, invalid):
    path, key, _, lead, *_ = team
    post(team)
    job = start(paths, lead)
    assert "error" in ask(job, invalid)
    assert "error" in submit(job, "submit_report", options=OPTIONS)
    assert len(rooms.detail(path, key)["posts"]) == 1
    assert ask(job)["state"] == "submitted"
    job.finish("done")


def test_only_an_explicit_matching_answer_can_select_an_option(paths, team):
    path, key, _, lead, *_ = team
    post(team)
    j = start(paths, lead)
    question = submit(j, "request_decision", "还有补充材料吗？")["id"]
    j.finish("done")
    with transaction(path) as db:
        db.execute("DROP TABLE decision_options")
        db.execute("PRAGMA user_version=10")
    init(path)
    assert "options" not in rooms.detail(path, key)["posts"][-1]
    with pytest.raises(ValidationError):
        Post(id=new_id(), kind="decision", revision=1, body="记下来", choice="记下来")
    with pytest.raises(ValidationError):
        post(team, "decision", reply_to=question, body="其他", choice="记下来")
    with pytest.raises(Problem):
        post(team, "decision", reply_to=question, body="记下来", choice="记下来")
    post(team, "decision", reply_to=question, body="按现有材料汇报")
    reply = start(paths, lead)
    assert "researcher_choice" not in reply.team["data"]
    reply.finish("done")
