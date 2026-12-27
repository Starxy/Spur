"""A question, several exports, one decision, through the local workbench."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from .service import command
from .test_executor import receiver
from .test_research import ROOT, desk, snapshot

RUNS = ROOT + "/scikg/runs"
FILES = Path(__file__).resolve().parents[2] / "docs/examples/scikg/inputs"


def contents(name):
    return (FILES / name).read_bytes().decode()


def export(name):
    return {"predictions": contents(name + ".csv"), "log": contents(name + ".txt")}


def trial():
    return {
        "action": "start", "id": uuid4().hex, "protocol": "short_answers/v1",
        "question": "这批短答能用来批量建网吗？", "minimum": 44,
        "expected": contents("questions.csv"),
        "groups": [
            {"name": "直接组", **export("direct")}, {"name": "示例组", **export("examples")},
            {"name": "分步组", **export("partial")},
        ],
    }


def act(client, body, *, status=200, url=RUNS):
    response = client.post(url, json=body)
    assert response.status_code == status, response.text
    return response.json()


def current(client, run=None):
    response = client.get(RUNS, params={"run": run} if run else {})
    assert response.status_code == 200, response.text
    return response.json()["current"]


def work(db, steps=1):
    for _ in range(steps):
        process = command(db, "spur.worker", "--once", "--accept-reports")
        assert process.returncode == 0, process.stderr


def test_one_order_creates_real_tasks_with_one_shared_manifest(desk):
    assert current(desk) is None
    request = trial()
    assert act(desk, request) == act(desk, request) == {"id": request["id"]}
    run = current(desk, request["id"])
    assert run["state"] == "checking" and run["version"] == 1
    assert run["minimum"] == 44 and run["question"] == request["question"]
    assert [c["name"] for c in run["checks"]] == ["直接组", "示例组", "分步组"]
    assert len({c["inputs"]["expected"] for c in run["checks"]}) == 1
    assert len({c["taskId"] for c in run["checks"]}) == 3
    assert all(c["state"] == "Ready" and c["result"] is None for c in run["checks"])
    assert not snapshot(desk, "scikg")["reports"]
    assert act(desk, request | {"minimum": 43}, status=409)
    assert act(desk, trial(), status=409)
    assert desk.get(ROOT + "/vessel/runs", params={"run": run["id"]}).status_code == 404


def test_check_survives_worker_exit_and_distinguishes_missing_from_unreadable(desk, db):
    act(desk, trial())
    work(db, 3)
    run = current(desk)
    assert run["state"] == "needs_input"
    assert [c["result"]["parsed"] for c in run["checks"]] == [45, 44, 42]
    direct, examples, steps = run["checks"]
    assert direct["reportId"] and examples["reportId"] and not steps["reportId"]
    assert steps["result"]["missing"] == ["Q48"]
    assert steps["result"]["covered"] == 47
    assert steps["result"]["failed"] == [
        {"id": "Q06", "line": 7}, {"id": "Q17", "line": 18}, {"id": "Q29", "line": 30},
        {"id": "Q35", "line": 36}, {"id": "Q45", "line": 46},
    ]
    assert run["summary"] is None
    work(db)
    assert current(desk) == run


def replacement(run, **data):
    return {"action": "preview", "id": run["id"], "version": run["version"],
            "taskId": run["checks"][-1]["taskId"], **export("complete"), **data}


def test_preview_is_read_only_and_two_windows_confirm_one_local_recheck(db, desk):
    request = trial()
    act(desk, request)
    work(db, 3)
    before = current(desk)
    preview = replacement(before)
    change = act(desk, preview)
    assert change["added"] == ["Q48"] and change["changed"] == []
    assert change["fromParsed"] == 42 and change["toParsed"] == 43
    assert current(desk) == before
    confirm = preview | {"action": "confirm", "digest": change["digest"]}
    act(desk, confirm | {"log": "something else"}, status=409)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: act(desk, confirm), range(2)))
    assert results == [{"id": request["id"]}] * 2
    pending = current(desk)
    assert pending["version"] == 2 and pending["state"] == "checking"
    assert pending["checks"][:3] == before["checks"] and pending["summary"] is None
    work(db)
    after = current(desk)
    assert after["state"] == "ready" and len(after["checks"]) == 4
    old, new = after["checks"][-2:]
    assert old["inputs"]["expected"] == new["inputs"]["expected"]
    assert new["change"] == change and new["reportId"] and new["result"]["covered"] == 48
    assert after["summary"] == {"parsed": 132, "below": [2], "conflicts": [], "meetsMinimum": False}
    assert len(snapshot(desk, "scikg")["reports"]) == 3
    act(desk, preview, status=409)


def run_complete(client, db, **inputs):
    request = trial()
    request["groups"][-1].update(export("complete") | inputs)
    act(client, request)
    work(db, 3)
    return current(client)


def test_decision_is_a_separate_human_action_and_can_leave_one_sourced_follow_up(db, desk):
    run = run_complete(desk, db)
    assert run["decision"] is None and len(snapshot(desk, "scikg")["cards"]) == 12
    choice = {"action": "decide", "choice": "follow_up", "version": 1, "id": run["id"]}
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: act(desk, choice), range(2)))
    assert results[0] == results[1]
    saved = current(desk)
    assert saved["state"] == "closed" and saved["decision"]["choice"] == "follow_up"
    board = snapshot(desk, "scikg")
    assert len(board["cards"]) == 13
    card = next(c for c in board["cards"] if c["id"] == saved["decision"]["cardId"])
    assert card["owner"] == "data" and card["stage"] == "todo"
    assert saved["decision"]["assignment"] == {"owner": "data", "name": "小数", "title": "回查分步组的 5 道原答"}
    assert card["taskId"] == run["checks"][-1]["taskId"]
    assert all(q in card["detail"] for q in ("Q06", "Q17", "Q29", "Q35", "Q45"))
    change = {"type": "card", "revision": board["revision"], "card": card | {"taskId": None}}
    act(desk, change, status=409, url=ROOT + "/scikg")
    assert card["runId"] == run["id"]
    act(desk, choice | {"choice": "save"}, status=409)
    act(desk, trial())
    assert current(desk, run["id"]) == saved


def review(run):
    return {"action": "review", "id": run["id"], "version": run["version"],
            "question": "平均每组有 44 道能读出主答案，为什么还要等？先回查哪一道？", "consent": "local_team_5"}


def scripted(receiver, answers):
    envelope = receiver.body

    def respond(body):
        action, evidence, note, *focus = next(answers)
        payload = {"action": action, "evidence": evidence}
        if note is not None:
            payload["text"] = note
        if focus:
            payload["focusId"] = focus[0]
        return envelope | {"message": {"role": "assistant", "content": json.dumps(payload)}}

    receiver.body = respond


def test_a_request_for_one_example_needs_a_real_failure_in_the_group_to_recheck(desk, db, receiver):
    from spur.research.runs.review import run_review_once

    run = run_complete(desk, db)
    question = review(run) | {"purpose": "prioritize", "question": "先回查分步组的哪一道？"}
    act(desk, question)
    act(desk, question | {"purpose": "explain"}, status=409)
    scripted(receiver, iter([
        ("threshold", "counts", None),
        ("report", "threshold", "分步组差一道。"),
        ("rows", "threshold", None),
        ("report", "rows", "两组原答用了相同的格式吗？", "Q17"),
        ("finish", "rows", "原答里有明确选项，还是只有解释？", "Q17"),
    ]))
    for _ in range(5):
        assert run_review_once(db)
    result = current(desk)
    assert result["state"] == "ready"
    assert result["turns"][-1]["answer"]["focusId"] == "Q17"
    assert result["turns"][-2]["answer"]["focusId"] == "Q17"
    requests = [body for _, body in receiver.attempts]
    assert json.loads(requests[2]["messages"][1]["content"])["allowed"] == ["rows", "overlap"]
    choices = requests[4]["format"]["properties"]["focusId"]["enum"]
    assert sorted(choices) == ["Q06", "Q17", "Q29", "Q35", "Q45"]
    assert result["decision"] is None and not run_review_once(db)


def test_lead_requests_evidence_and_can_change_focus_after_a_specialist_reply(desk, db, receiver):
    run = run_complete(desk, db, log="DO-NOT-SHARE")
    request = review(run)
    act(desk, request)
    assert current(desk)["state"] == "reviewing"
    from spur.research.runs.review import run_review_once

    scripted(receiver, iter([
        ("threshold", "counts", "先逐组核对。"),
        ("report", "threshold", "分步组还差一道。"),
        ("overlap", "threshold", "有几道题在不同组都读不出来？"),
        ("report", "overlap", "示例组和分步组都在 Q17 失败。"),
        ("finish", "overlap", "先回查 Q17 的两组原答。"),
    ]))
    for _ in range(5):
        assert run_review_once(db)
    assert not run_review_once(db)
    act(desk, request)
    assert not run_review_once(db)
    after = current(desk)
    assert after["state"] == "ready" and after["summary"] == run["summary"]
    assert after["decision"] is None
    turns = after["turns"]
    assert [t["actor"] for t in turns] == ["lead", "stats", "lead", "review", "lead"]
    assert len({t["operationId"] for t in turns}) == len(receiver.attempts) == 5
    assert all(t["status"] == "done" and t["requests"] == 1 for t in turns)
    assert turns[1]["observation"]["shortfall"] == [0, 0, 1]
    assert turns[3]["observation"]["items"] == [{"id": "Q17", "groups": [1, 2]}]
    assert "DO-NOT-SHARE" not in json.dumps(receiver.attempts)
    packets = [json.loads(body["messages"][1]["content"]) for _, body in receiver.attempts]
    assert "分步组还差一道" in json.dumps(packets[2], ensure_ascii=False)
    assert "Q17" in json.dumps(packets[4]) and "threshold" not in packets[2]["allowed"]
    assert packets[4]["allowed"] == ["finish"]


def test_team_must_cite_a_question_returned_by_the_chosen_tool(desk, db, receiver):
    from spur.research.runs.review import run_review_once

    run = run_complete(desk, db)
    scripted(receiver, iter([
        ("overlap", "counts", "查两组共同失败的题。"),
        ("report", "overlap", "两组都在 Q99 失败。"),
    ]))
    act(desk, review(run))
    for _ in range(2):
        assert run_review_once(db)
    result = current(desk)
    assert result["state"] == "ready" and result["summary"] == run["summary"]
    last = result["turns"][-1]
    assert last["status"] == "invalid" and last["answer"] is None
    assert not run_review_once(db) and len(receiver.attempts) == 2


def test_a_count_is_not_a_question_number(desk, db, receiver):
    from spur.research.runs.review import run_review_once

    run = run_complete(desk, db)
    scripted(receiver, iter([
        ("threshold", "counts", None),
        ("report", "threshold", "需优先回查该组第 44 题。"),
    ]))
    act(desk, review(run) | {"purpose": "prioritize"})
    assert run_review_once(db) and run_review_once(db)
    last = current(desk)["turns"][-1]
    assert last["status"] == "invalid" and last["answer"] is None
    assert not run_review_once(db)


def test_bad_count_cannot_reach_a_decision_even_with_no_model(desk, db):
    run = run_complete(desk, db)
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE run_check SET result=jsonb_set(result,'{parsed}','48') WHERE position=2")
    assert desk.get(RUNS).status_code == 503
    act(desk, {"action": "decide", "choice": "save", "id": run["id"], "version": 1}, status=503)


def test_owner_can_end_a_blocked_run_without_reading_or_releasing_its_evidence(desk, db):
    run = run_complete(desk, db)
    act(desk, review(run))
    rev = run["checks"][-1]["inputs"]["predictions"]
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE artifact_grant SET can_read=false,can_analyze=false WHERE rev=%s", (rev,))
    assert desk.get(RUNS).status_code == 403
    open_run = snapshot(desk, "scikg")["openRun"]
    assert open_run == {"id": run["id"], "version": 1}
    act(desk, {"action": "end", **open_run})
    from spur.research.runs.review import run_review_once
    assert not run_review_once(db)
    assert desk.get(RUNS, params={"run": run["id"]}).status_code == 403
    assert not snapshot(desk, "scikg")["openRun"]
    assert len(snapshot(desk, "scikg")["cards"]) == 12
    act(desk, trial())


def test_wrong_log_does_not_override_or_silently_agree_with_the_export(desk, db):
    run = run_complete(desk, db, log=contents("partial.txt"))
    assert run["checks"][2]["result"]["logMismatch"] == {"line": 4, "covered": 47, "parsed": None}
    act(desk, review(run), status=409)
    preview = replacement(run, predictions=contents("complete.csv").replace("Q06,0", "Q06,1"))
    change = act(desk, preview)
    assert change["changed"] == ["Q06"] and change["toParsed"] == 44
    act(desk, preview | {"action": "confirm", "digest": change["digest"]})
    work(db)
    revised = current(desk)
    assert revised["checks"][-1]["result"]["logMismatch"] == {"line": 4, "covered": 48, "parsed": 43}
    assert revised["summary"] == {"parsed": 133, "below": [], "conflicts": [2], "meetsMinimum": True}
    assert not revised["followUp"]
    act(desk, review(revised), status=409)


def test_only_a_verified_zero_call_preflight_can_be_resumed(desk, db, receiver):
    from spur.research.runs.review import run_review_once

    run = run_complete(desk, db)
    act(desk, review(run))
    models, receiver.models = receiver.models, []
    assert run_review_once(db) and not receiver.attempts
    first, = current(desk)["turns"]
    assert first["status"] == "unavailable" and first["requests"] == 0
    retry = {"action": "resume", "version": 1, "id": run["id"], "operationId": first["operationId"]}
    receiver.models, receiver.body = models, None
    act(desk, retry)
    assert run_review_once(db)
    uncertain, = current(desk)["turns"]
    assert uncertain["status"] == "unknown" and uncertain["operationId"] == first["operationId"]
    act(desk, review(run))
    act(desk, retry, status=409)
    assert not run_review_once(db) and len(receiver.attempts) == 1


def test_stop_during_inference_keeps_the_receipt_but_never_queues_the_following_action(desk, db, receiver):
    from spur.research.runs.review import run_review_once

    run = run_complete(desk, db)
    started, released = threading.Event(), threading.Event()
    envelope = receiver.body

    def late(body):
        started.set()
        released.wait(10)
        answer = {"action": "rows", "evidence": "counts", "text": "现在才回来的建议"}
        return envelope | {"message": {"role": "assistant", "content": json.dumps(answer)}}

    receiver.body = late
    act(desk, review(run))
    with ThreadPoolExecutor() as pool:
        job = pool.submit(run_review_once, db)
        assert started.wait(5)
        try:
            act(desk, {"action": "stop", "id": run["id"], "version": 1})
            assert current(desk)["state"] == "ready"
        finally:
            released.set()
        assert job.result()
    turn, = current(desk)["turns"]
    assert turn["status"] == "stopped" and turn["requests"] == 1 and not turn["answer"]
    assert not run_review_once(db)


def test_a_role_cannot_invent_a_tool_or_use_the_same_observation_twice(desk, db, receiver):
    from spur.research.runs.review import run_review_once

    run = run_complete(desk, db)
    scripted(receiver, iter([
        ("rows", "counts", "查行号。"), ("report", "rows", "先回查 Q17。"), ("rows", "rows", "再查一次。"),
    ]))
    act(desk, review(run))
    for _ in range(3):
        assert run_review_once(db)
    assert not run_review_once(db)
    assert current(desk)["turns"][-1]["status"] == "invalid"
    assert current(desk)["summary"] == run["summary"]


def test_log_cannot_claim_a_missing_answer_was_written_or_an_exported_one_was_skipped(desk, db):
    request = trial()
    request["groups"][-1]["log"] = contents("partial.txt").replace("Q48 skipped: 未找到原答文件", "Q48 written")
    act(desk, request)
    work(db, 3)
    run = current(desk)
    result = run["checks"][-1]["result"]
    assert result["missing"] == ["Q48"]
    assert result["logMismatch"] == {"line": 3, "id": "Q48", "kind": "written"}

    preview = replacement(run, log=contents("complete.txt").replace("Q48 written", "Q48 skipped: 未找到原答文件"))
    change = act(desk, preview)
    assert change["logMismatch"] == {"line": 3, "id": "Q48", "kind": "skipped"}
    act(desk, preview | {"action": "confirm", "digest": change["digest"]})
    work(db)
    revised = current(desk)
    assert revised["checks"][-1]["result"]["logMismatch"] == change["logMismatch"]
    assert revised["summary"]["conflicts"] == [2]
    assert revised["followUp"] is None
    act(desk, review(revised), status=409)


def test_log_failure_ids_must_match_even_when_the_counts_agree(desk, db):
    swapped = contents("complete.csv").replace("Q06,0", "Q06,1").replace("Q07,1", "Q07,0")
    run = run_complete(desk, db, predictions=swapped)
    result = run["checks"][-1]["result"]
    assert result["parsed"] == 43 and result["failed"][0]["id"] == "Q07"
    assert result["logMismatch"] == {"line": 5, "id": "Q06", "kind": "flag"}
    assert run["summary"]["conflicts"] == [2]
    act(desk, review(run), status=409)

    # Examples in notes are not log events. The list of failures can be in any order.
    log = "示例：Q48 skipped: 未找到原答文件\r\n如 Q48 的主答案未能解析，请记录行号。\r\n"
    log += contents("complete.txt").replace("Q06、Q17", "Q17、Q07")
    change = act(desk, replacement(run, predictions=swapped, log=log))
    assert change["logMismatch"] is None
