"""The private research board, versioned edits and real, bounded role exchanges."""

import json
import time
from contextlib import contextmanager
from uuid import uuid4

import httpx
import pytest

from spur.acceptance.service import accept_next
from spur.tasks.queue import CoverageQueue
from spur.worker import run_once

from .service import workbench
from .support import BASE, submit, upload_inputs
from .test_delivery import clean_task
from .test_executor import receiver

ROOT = "/_local/projects/R17/research"


@contextmanager
def open_desk(db, dist):
    with workbench(db, dist) as origin, httpx.Client(base_url=origin, trust_env=False) as browser:
        auth = browser.post("/_local/session", headers={
            "Origin": origin, "Sec-Fetch-Site": "same-origin", "X-Spur-Workbench": "R17",
        }).json()
        browser.headers["Authorization"] = "Bearer " + auth["bearer"]
        yield browser


@pytest.fixture
def desk(db, monkeypatch, tmp_path):
    monkeypatch.setenv("SPUR_ENV", "development")
    with open_desk(db, tmp_path) as client:
        yield client


def snapshot(client, study="R17"):
    response = client.get(ROOT + "/" + study)
    assert response.status_code == 200, response.text
    return response.json()


def edit(client, action, study="R17", status=200):
    response = client.post(ROOT + "/" + study, json=action)
    assert response.status_code == status, response.text
    return response.json()


def send(client, **overrides):
    body = {"id": uuid4().hex, "text": "这一步需要什么证据？", "agents": ["data"], "revision": 1}
    body.update(overrides)
    return client.post(ROOT + "/R17/messages", json=body)


def wait_for_answers(client, count=1):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        items = snapshot(client)["messages"]
        if len(items) >= count and all(
            a["status"] not in {"queued", "running"} for m in items for a in m["answers"]
        ):
            return items
        time.sleep(0.05)
    pytest.fail("Answers did not reach a terminal state")


def test_board_persists_reassignment_and_separates_studies(db, tmp_path, monkeypatch):
    monkeypatch.setenv("SPUR_ENV", "development")
    with open_desk(db, tmp_path) as client:
        board = snapshot(client)
        assert board["revision"] == 1 and board["cards"] and board["agents"]
        study = uuid4().hex
        edit(client, {"type": "create", "title": "论文返修", "goal": "核查评审意见"}, study)
        assert snapshot(client, study)["cards"] == []
        agent = dict(id=uuid4().hex, name="绘图", role="图表核查", instructions="检查图例", avatar="rose")
        edit(client, {"type": "agent", "revision": 1, "agent": agent}, study)
        card = dict(id=uuid4().hex, title="查图例", detail="查看第 4 图", owner=agent["id"],
                    stage="todo", kind="复核")
        edit(client, {"type": "card", "revision": 2, "card": card}, study)
        move = {"type": "move", "id": card["id"], "stage": "review", "revision": 3}
        edit(client, move, study)
        edit(client, move | {"stage": "done"}, study, status=409)
        assert snapshot(client)["cards"] == board["cards"]
    with open_desk(db, tmp_path) as client:
        loaded = snapshot(client, study)
        assert loaded["cards"][0]["stage"] == "review"
        assert loaded["agents"][-1]["instructions"] == "检查图例"
        assert loaded["revision"] == 4
        assert [s["id"] for s in loaded["studies"]] == ["scikg", "vessel", "R17", study]


def test_scikg_starts_from_the_pilot_and_keeps_the_earlier_boards_separate(desk):
    board = snapshot(desk, "scikg")
    cards = {c["id"]: c for c in board["cards"]}
    assert len(cards) == len(board["cards"]) == 12
    assert [c["id"] for c in board["cards"] if c["stage"] == "done"] == ["pilot"]
    assert cards["decision"]["stage"] == "review" and cards["decision"]["owner"] == "human"
    assert "44 道" in cards["decision"]["detail"] and "反例" in cards["decision"]["detail"]
    assert "表达" in cards["networks"]["detail"] and "活性" in cards["networks"]["detail"]
    assert "OSM" in cards["osm"]["detail"] and "STAT1" in cards["ranking"]["detail"]
    assert {c["owner"] for c in cards.values()} == {"human", *(a["id"] for a in board["agents"])}
    vessel = snapshot(desk, "vessel")
    edit(desk, {"type": "move", "id": "grading", "stage": "review", "revision": 1}, "scikg")
    assert snapshot(desk, "scikg")["starters"] == board["starters"]
    assert snapshot(desk, "vessel")["cards"] == vessel["cards"]
    assert snapshot(desk)["revision"] == 1


@pytest.mark.parametrize(("study", "question", "count"), [
    ("scikg", "谁调控谁", 12),
    ("vessel", "只能再观察一次", 6),
])
def test_example_keeps_legacy_edits_and_can_start_with_a_check(desk, db, study, question, count):
    board = snapshot(desk, study)
    assert question in board["goal"] and len(board["cards"]) == count
    assert board["starters"] and not board["reports"] and not board["messages"]
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM research_space").scalar() == 0
    edit(desk, {"type": "goal", "title": "原课题", "goal": "保留原问题", "revision": 1})
    edit(desk, {"type": "create", "title": "覆盖", "goal": "占用示例"}, study, status=409)
    inputs = upload_inputs(desk)
    old = submit(desk, inputs).json()
    desk.headers["X-Spur-Study"] = study
    assert desk.get(old["statusUrl"]).status_code == 404
    new = submit(desk, inputs, key="first-check", question="核对清单").json()
    assert [item["taskId"] for item in desk.get(BASE + "/tasks").json()["tasks"]] == [new["taskId"]]
    assert snapshot(desk, study)["cards"] == board["cards"]
    edit(desk, {"type": "goal", "title": "新问题", "goal": "研究其他现象", "revision": 1}, study)
    assert "starters" not in snapshot(desk, study)
    del desk.headers["X-Spur-Study"]
    assert snapshot(desk)["goal"] == "保留原问题"
    assert desk.get(new["statusUrl"]).status_code == 404


def test_multi_role_exchange_is_idempotent_and_keeps_private_context_separate(desk, receiver):
    receiver.body["message"]["content"] = "先核对范围和原件。"
    key = uuid4().hex
    for _ in range(2):
        assert send(desk, id=key, agents=["data", "stats"]).status_code == 202
    assert send(desk, id=key, text="覆盖旧请求").status_code == 409
    (turn,) = wait_for_answers(desk)
    assert {a["agentId"] for a in turn["answers"]} == {"data", "stats"}
    assert all(a["status"] == "done" and a["text"] == "先核对范围和原件。" for a in turn["answers"])
    assert len(receiver.attempts) == 2
    assert send(desk, channel="data", text="private-marker").status_code == 202
    wait_for_answers(desk, 2)
    assert send(desk, channel="data", agents=["stats"]).status_code == 422
    assert send(desk, agents=["stats"]).status_code == 202
    wait_for_answers(desk, 3)
    assert len(receiver.attempts) == 4
    assert "private-marker" not in json.dumps(receiver.attempts[-1])
    assert all("tools" not in body and url == "/api/chat" for url, body in receiver.attempts)


def test_followup_quotes_only_the_selected_replies_in_the_same_conversation(desk, receiver):
    envelope = receiver.body

    def respond(body):
        who = json.loads(body["messages"][1]["content"])["角色"]["name"]
        return envelope | {"message": {"role": "assistant", "content": who + "的判断"}}

    receiver.body = respond
    assert send(desk, channel="data", text="private-marker").status_code == 202
    private, = wait_for_answers(desk)
    assert send(desk, agents=["data", "stats"], cardId="design").status_code == 202
    original = wait_for_answers(desk, 2)[-1]
    assert send(desk, agents=["lead"], replyTo=private["id"]).status_code == 409
    assert send(desk, agents=["lead"], replyTo=original["id"]).status_code == 409
    assert send(desk, cardId="design", replyTo=original["id"], replyAgent="papers").status_code == 409
    assert send(desk, cardId="design", replyAgent="data").status_code == 422
    assert send(desk, cardId="design", agents=["lead"], replyTo=original["id"]).status_code == 202
    summary = wait_for_answers(desk, 3)[-1]
    assert summary["replyTo"] == original["id"]
    context = json.loads(receiver.attempts[-1][1]["messages"][1]["content"])
    assert {a["text"] for a in context["引用的答复"]} == {"小数的判断", "方差的判断"}
    assert "private-marker" not in json.dumps(context)
    assert send(desk, cardId="design", agents=["review"], replyTo=original["id"],
                replyAgent="stats").status_code == 202
    wait_for_answers(desk, 4)
    context = json.loads(receiver.attempts[-1][1]["messages"][1]["content"])
    assert [a["text"] for a in context["引用的答复"]] == ["方差的判断"]
    assert len(receiver.attempts) == 5


def test_planning_does_not_change_the_board_until_a_decision(desk, receiver):
    original = snapshot(desk)
    receiver.body["message"]["content"] = json.dumps({
        "answer": "先核对范围。", "tasks": [
            {"owner": "data", "title": "核查样本", "detail": "逐项核对"},
            {"owner": "stats", "title": "确定口径", "detail": "列出纳入条件"},
        ],
    })
    assert send(desk, agents=["lead"], mode="plan").status_code == 202
    (turn,) = wait_for_answers(desk)
    assert len(turn["answers"][0]["tasks"]) == 2
    assert snapshot(desk)["cards"] == original["cards"]
    decision = {"type": "adopt", "revision": 1, "message": turn["id"], "indices": [1]}
    edit(desk, decision)
    edit(desk, decision, status=409)
    edit(desk, decision | {"revision": 2}, status=409)
    updated = snapshot(desk)
    assert len(updated["cards"]) == len(original["cards"]) + 1
    assert updated["cards"][0]["title"] == "确定口径" and updated["cards"][0]["owner"] == "stats"
    assert updated["messages"][0]["adopted"] == [1]
    assert len(receiver.attempts) == 1


def test_notes_and_denials_do_not_dispatch_and_lost_replies_never_repeat(desk, db, receiver):
    assert send(desk, agents=[], mode="note", text="等待复核").status_code == 202
    assert send(desk, agents=["missing"]).status_code == 422
    assert send(desk, revision=42).status_code == 409
    assert not receiver.attempts
    receiver.status = None
    key = uuid4().hex
    assert send(desk, id=key).status_code == 202
    last = wait_for_answers(desk, 2)[-1]
    assert last["answers"][0]["status"] == "unknown"
    assert send(desk, id=key).status_code == 202
    assert snapshot(desk)["messages"][-1] == last and len(receiver.attempts) == 1
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE project_member SET can_analyze=false")
    assert send(desk).status_code == 403
    assert len(receiver.attempts) == 1
    assert desk.get(ROOT.replace("R17", "R18") + "/R17").status_code == 404
    desk.headers.pop("Authorization")
    assert desk.get(ROOT + "/R17").status_code == 401


def test_report_links_remain_in_the_study_that_requested_them(desk, db, receiver):
    previous = clean_task(desk, db)
    assert accept_next(db)
    inputs = desk.get(previous["statusUrl"]).json()["inputs"]
    study = uuid4().hex
    edit(desk, {"type": "create", "title": "独立课题", "goal": "单独记录这次复核"}, study)
    assert len(snapshot(desk)["reports"]) == 1
    assert snapshot(desk, study)["reports"] == []
    desk.headers["X-Spur-Study"] = study
    assert desk.get(previous["statusUrl"]).status_code == 404
    assert not desk.get(BASE + "/tasks").json()["tasks"]
    assert submit(desk, inputs).status_code == 409
    current = submit(desk, inputs, key="other", question="第二课题").json()
    assert submit(desk, inputs, key="other", question="第二课题").json() == current
    assert run_once(CoverageQueue(db)) and accept_next(db)
    assert desk.get(current["statusUrl"]).json()["report"]
    assert [t["taskId"] for t in desk.get(BASE + "/tasks").json()["tasks"]] == [current["taskId"]]
    del desk.headers["X-Spur-Study"]
    assert [r["taskId"] for r in snapshot(desk, study)["reports"]] == [current["taskId"]]
    assert [r["taskId"] for r in snapshot(desk)["reports"]] == [previous["taskId"]]
    assert desk.get(current["statusUrl"]).status_code == 404
    assert send(desk, taskId=current["taskId"]).status_code == 404
    assert not receiver.attempts
    desk.headers["X-Spur-Study"] = "missing"
    assert submit(desk, inputs, key="missing").status_code == 404
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM task").scalar() == 2


def test_report_thread_shares_only_summary_and_hides_answers_and_cards_after_revocation(desk, db, receiver):
    receipt = clean_task(desk, db)
    assert accept_next(db)
    task = desk.get(receipt["statusUrl"]).json()
    receiver.body["message"]["content"] = "已覆盖四项，仍须确认配对规则。"
    assert send(desk, agents=[], mode="note", text="note-marker", taskId=task["taskId"]).status_code == 202
    assert send(desk, agents=["stats"], taskId=task["taskId"]).status_code == 202
    message = wait_for_answers(desk, 2)[1]
    assert len(receiver.attempts) == 1
    context = json.loads(receiver.attempts[0][1]["messages"][1]["content"])
    assert context["关联报告"]["报告号"] == task["report"]["reportId"]
    assert context["关联报告"]["已覆盖"] == 4
    assert "note-marker" not in json.dumps(context)
    assert "D04 written" not in json.dumps(context)
    assert all(rev not in json.dumps(context) for rev in task["inputs"].values())
    card = dict(id="derived", title="确认配对规则", owner="stats", stage="todo", kind="复核",
                source=message["id"], sourceAgent="stats", taskId=task["taskId"])
    edit(desk, {"type": "card", "revision": 1, "card": card | {"sourceAgent": "data"}}, status=409)
    edit(desk, {"type": "card", "revision": 1, "card": card | {"taskId": None}}, status=403)
    edit(desk, {"type": "card", "revision": 1, "card": card})
    assert snapshot(desk)["cards"][0]["id"] == card["id"]
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE artifact_grant SET can_read=false WHERE rev=%s", (task["inputs"]["log"],))
    after = snapshot(desk)
    assert not after["messages"] and not after["reports"]
    assert card["id"] not in [c["id"] for c in after["cards"]]
    assert send(desk, agents=["stats"], taskId=task["taskId"], revision=2).status_code in (403, 404)
    assert len(receiver.attempts) == 1
