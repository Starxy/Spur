"""M1-05 · Authenticated HTTP operations used by the workbench."""

import json
import time

import httpx
import pytest

from spur.acceptance.service import accept_next

from .support import BASE, assert_failure, submit, upload, upload_inputs
from .service import workbench
from .test_access import act_as, grant_others
from .test_diagnosis import report
from .test_dispatch import checked
from .test_executor import receiver


def test_recent_tasks_only_list_the_callers_own_readable_requests(client, db, tokens):
    refs = upload_inputs(client)
    old = submit(client, refs, question="older").json()
    log = upload(client, "other", data=b"other log", kind="log").json()["rev"]
    recent = submit(client, refs | {"log": log}, key="other", question="newer").json()
    response = client.get(BASE + "/tasks")
    assert response.headers["cache-control"] == "no-store"
    tasks = response.json()["tasks"]
    assert [item["taskId"] for item in tasks] == [recent["taskId"], old["taskId"]]
    assert tasks[0]["question"] == "newer" and tasks[0]["state"] == "Ready"
    assert tasks[0]["createdAt"] and "inputs" not in tasks[0]
    assert client.get(old["statusUrl"]).headers["cache-control"] == "no-store"
    grant_others(db)
    act_as(client, tokens, "reader")
    assert client.get(BASE + "/tasks").json() == {"tasks": []}
    act_as(client, tokens, "student")
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE artifact_grant SET can_read=false WHERE rev=%s", (log,))
    assert client.get(BASE + "/tasks").json()["tasks"] == tasks[1:]
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE task SET question='changed' WHERE id=%s", (old["taskId"],))
    assert client.get(BASE + "/tasks").json() == {"tasks": []}
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM attempt").scalar() == 0


def approval(task):
    return {
        "revision": task["revision"], "generation": task["generation"],
        "logRev": task["inputs"]["log"], "first": 3, "last": 3,
        "consent": "one_local_request",
    }


@pytest.mark.parametrize("lost", [False, True])
def test_explicit_browser_grant_allows_one_scoped_request_with_no_replay(client, db, receiver, lost):
    receipt, task = checked(client, db)
    url = receipt["statusUrl"]
    reply = report("diagnosis")
    reply["findings"][0]["citation"]["rev"] = task["inputs"]["log"]
    receiver.body["message"]["content"] = json.dumps(reply)
    if lost:
        receiver.status = None
    response = client.post(url + "/diagnosis", json=approval(task))
    assert response.status_code == 202 and response.json() == receipt
    for _ in range(100):
        after = client.get(url).json()
        if after["state"] == "Review" or after.get("diagnosisTrace", {}).get("status") == "unknown":
            break
        time.sleep(0.03)
    assert after["diagnosisTrace"]["scope"]["lines"] == [3]
    assert after["state"] == ("Reconcile" if lost else "Review")
    assert_failure(client.post(url + "/diagnosis", json=approval(task)), 409, "task_conflict")
    assert accept_next(db) is not lost
    final = client.get(url).json()
    assert final["state"] == ("Reconcile" if lost else "Delivered")
    assert client.get(url).json() == final
    assert [path for path, _ in receiver.attempts] == ["/api/chat"]


def test_no_grant_from_stale_broad_unauthorized_or_invalid_browser_input(client, db, receiver, tokens):
    receipt, task = checked(client, db)
    url = receipt["statusUrl"] + "/diagnosis"
    body = approval(task)
    for change in ({"first": True}, {"last": 1}, {"last": 35}, {"consent": ""}, {"agent": "other"}):
        assert_failure(client.post(url, json=body | change), 422, "invalid_request")
    for change in ({"logRev": "L1"}, {"generation": 2}, {"revision": 2}):
        assert_failure(client.post(url, json=body | change), 409, "task_conflict")
    act_as(client, tokens, "peer")
    assert_failure(client.post(url, json=body), 404, "not_found")
    act_as(client, tokens, "student")
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE artifact_grant SET can_analyze=false")
    assert_failure(client.post(url, json=body), 403, "forbidden")
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM diagnosis_grant").scalar() == 0
    assert not receiver.attempts


def test_demo_session_requires_the_local_origin_and_never_uses_an_existing_dev_token(
    db, monkeypatch, tmp_path,
):
    monkeypatch.setenv("SPUR_ENV", "development")
    monkeypatch.setenv("SPUR_DEV_TOKEN", "not-the-demo-token")
    (tmp_path / "index.html").write_text("Spur", encoding="utf-8")
    with workbench(db, tmp_path) as origin, httpx.Client(base_url=origin, trust_env=False) as browser:
        url = "/_local/session"
        headers = {"Origin": origin, "Sec-Fetch-Site": "same-origin", "X-Spur-Workbench": "R17"}
        assert browser.get("/").text == "Spur"
        assert browser.get(BASE + "/tasks").status_code == 401
        assert browser.post(url).status_code == 403
        for change in ({"Host": "other.test"}, {"Origin": "https://other.test"},
                       {"Sec-Fetch-Site": "cross-site"}, {"X-Spur-Workbench": ""}):
            assert browser.post(url, headers=headers | change).status_code in (400, 403)
        session = browser.post(url, headers=headers)
        assert session.headers["cache-control"] == "no-store"
        assert "not-the-demo-token" not in session.text
        auth = {"Authorization": "Bearer " + session.json()["bearer"]}
        assert browser.get(BASE + "/tasks", headers=auth).status_code == 200
        assert browser.get("/api/v1/projects/R18/tasks", headers=auth).status_code == 404
