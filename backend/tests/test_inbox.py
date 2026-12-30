"""Only actionable work and submissions addressed to the researcher belong on Home."""

from spur import inbox, rooms, service
from spur.db import new_id
from spur.jobs import claim
from spur.models import EditRoom, Stage

from .test_agenda import add, request
from .test_api import client as client
from .test_teams import post, start, submit
from .test_teams import team as team


def test_empty_inbox_is_read_only_and_validates_filters(client):
    before = client.get("/api/state").json()
    url = "/api/inbox"
    assert client.get(url).json() == {
        "questions": [],
        "reports": [],
        "review": [],
        "issues": [],
        "decisions": [],
        "more": False,
    }
    assert client.get(url + "?limit=0").status_code == 422
    assert client.get(url + "?room=bad").status_code == 422
    assert client.get(url, headers={"X-Spur-Client": ""}).status_code == 403
    assert client.get("/api/state").json()["rooms"] == before["rooms"] == []


def test_planned_question_tracks_its_lifecycle_without_exposing_drafts(paths, team):
    path, key, _, lead, *_ = team
    q = add(team, phase="调研", prompt="私有委托草稿")
    before = inbox.snapshot(path)
    assert before["questions"][0]["owner"] == "知远" and "私有" not in str(before)
    assert not inbox.snapshot(path, new_id())["questions"]
    root = request(q, lead)
    rooms.send(path, key, root)
    assert not inbox.snapshot(path)["questions"]
    job = start(paths, lead)
    decision = submit(job, "request_decision", "要补样本吗？")["id"]
    job.finish("done", answer="私有推演")
    waiting = inbox.snapshot(path)
    assert waiting["decisions"][0]["id"] == decision and waiting["decisions"][0]["author"] == "知远"
    assert not waiting["issues"] and not waiting["questions"] and "私有" not in str(waiting)
    assert not claim(paths)
    post(team, "decision", [lead], reply_to=decision, body="先补样本")
    assert not inbox.snapshot(path)["decisions"]
    job = start(paths, lead)
    result = submit(job, "submit_result", "建议增加一批", task_id=root.id)["id"]
    job.finish("done")
    returned = inbox.snapshot(path)
    assert returned["questions"][0]["report_id"] == returned["reports"][0]["id"] == result
    assert returned["reports"][0]["kind"] == "submit_result"
    add(team, id=q["id"], version=1, resolution="下轮扩大范围")
    assert not inbox.snapshot(path)["questions"]
    assert not service.overview(path)["rooms"][0]["preview"]


def test_peer_return_stays_private_and_report_is_scoped_to_current_team(paths, team):
    path, key, form, lead, peer, _ = team
    post(team, body="私有委托")
    job = start(paths, lead)
    task = submit(job, "assign_task", "私有派工", member_id=peer)["id"]
    job.finish("done")
    job = start(paths, peer)
    submit(job, "submit_result", "私有证据", task_id=task)
    job.finish("done")
    assert not inbox.snapshot(path)["reports"]
    lead_job = start(paths, lead)
    report = submit(lead_job, "submit_report", "仅对照相同样本。" * 30)["id"]
    lead_job.finish("done", answer="私有备注")
    view = inbox.snapshot(path)
    assert "私有" not in str(view)
    assert len(view["reports"][0]["text"]) == 180 and view["reports"][0]["id"] == report
    assert not service.overview(path)["rooms"][0]["preview"]
    changed = form.model_copy(deep=True)
    changed.members[1].materials.clear()
    rooms.save(path, EditRoom(**changed.model_dump(), revision=1), key)
    assert not inbox.snapshot(path)["reports"]
    assert rooms.detail(path, key)["posts"][-1]["id"] == report


def test_failed_and_incomplete_commissions_are_deduplicated_and_archives_excluded(paths, team):
    path, key, _, lead, peer, _ = team
    direct = post(team, "assign_task", [peer], body="私有委托")
    start(paths, peer).finish("failed")
    assert inbox.snapshot(path)["issues"][0]["id"] == direct.id
    assert "私有" not in str(inbox.snapshot(path))
    rooms.stop_commission(path, key, direct.id, 1)
    assert not inbox.snapshot(path)["issues"]
    for n in range(2):
        post(team, expected_files=["result.csv"])
        job = start(paths, lead)
        submit(job, "submit_report", f"第 {n} 次，没有文件。")
        job.finish("done")
    first = inbox.snapshot(path, room=key, limit=1)
    assert len(first["review"]) == 2 and first["more"] and not first["issues"]
    assert len(first["reports"]) == 1 and first["reports"][0]["incomplete"]
    assert first["reports"][0]["text"].startswith("第 1 次")
    assert not inbox.snapshot(path, limit=2)["more"]
    rooms.change_stage(path, key, Stage(stage="paused", revision=1))
    paused = inbox.snapshot(path)
    assert not paused["review"] and len(paused["reports"]) == 2
    rooms.change_stage(path, key, Stage(stage="archived", revision=2))
    assert not inbox.snapshot(path)["reports"]


def test_multiple_group_delivery_issues_open_one_record_only_in_its_project(paths, team):
    path, key, form, lead, peer, _ = team
    other = rooms.save(path, form.model_copy(update={"title": "另一个课题"}))["id"]
    message = post(team, "message", [lead, peer], body="两人各自核对")
    claim(paths).finish("blocked", error="等待连接")
    assert inbox.snapshot(path, key)["issues"][0]["reason"] == "blocked"
    job = claim(paths)
    job.connected(new_id(), "isolated", "synthetic", "start")
    job.sending()
    job.accepted(new_id())
    job.finish("unknown")
    issues = inbox.snapshot(path)["issues"]
    assert [(p["id"], p["kind"], p["reason"]) for p in issues] == [(message.id, "message", "unknown")]
    assert inbox.snapshot(path, key)["issues"] == issues
    assert not inbox.snapshot(path, other)["issues"]
    counters = {r["id"]: r["issues"] for r in service.overview(path)["rooms"]}
    assert counters == {key: 1, other: 0}
