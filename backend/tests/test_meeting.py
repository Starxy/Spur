"""Verify the test harness itself before allowing a scripted response in a trial."""

import json
import sys

import pytest

from benchmark import meeting
from spur import example, rooms
from spur.db import Problem, new_id

from .test_teams import invoke, submit


class ScriptedTeam:
    def execute(self, job):
        job.connected(
            job.native or new_id(), job.member["runtime"], job.member["model"], "start", "high"
        )
        job.sending()
        job.accepted(new_id())
        data = job.team["data"]
        kind = data["kind"]
        result = {}
        if kind == "brief":
            assert job.body == example.BRIEF and not job.materials
            peers = invoke(job, "list_members")["members"]
            result = submit(job, "convene", "核对授权材料", member_ids=[p["address"] for p in peers])
        if kind == "send_message":
            assert len(job.materials) in {2, 4}
            result = submit(job, "reply_message", "我核对了材料", message_id=data["message_id"])
        if kind == "reply_message" and all(
            r["status"] == "delivered" for r in data["discussions"][0]["responses"]
        ):
            result = submit(
                job,
                "request_decision",
                "何时汇报？",
                options=[
                    {"label": "先汇报", "impact": "保留限制"},
                    {"label": "补充后再汇报", "impact": "需要等待"},
                ],
            )
        if kind == "decision":
            assert job.body == meeting.DECISION
            result = submit(job, "submit_report", "建议补证")
        assert "error" not in result
        return {"status": "done", "answer": "完成"}


def test_opt_in_meeting_runs_the_same_example_and_waits_for_both(paths):
    room = meeting.exercise(paths, ScriptedTeam(), "agy")
    posts = room["posts"]
    assert [p["kind"] for p in posts[-3:]] == ["request_decision", "decision", "submit_report"]
    before = {**room, "posts": posts[:-2]}
    assert meeting.question(before)["id"] == posts[-3]["id"]
    with pytest.raises(Problem):
        meeting.question(room)
    with pytest.raises(Problem):
        meeting.question({**room, "posts": [p for p in posts[:-2] if p != posts[4]]})
    last = before["posts"][-1]
    last["source_turn"] = posts[0]["deliveries"][0]["id"]
    with pytest.raises(Problem, match="请示前"):
        meeting.question(before)


def test_no_native_connection_or_database_without_live(monkeypatch, capsys):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr(sys, "argv", ["meeting"])
    meeting.main()
    plan = json.loads(capsys.readouterr().out)
    assert plan["max_model_turns"] == rooms.MAX_DELIVERIES
    assert plan["scripted_decision"] == meeting.DECISION and plan["brief"] == example.BRIEF
