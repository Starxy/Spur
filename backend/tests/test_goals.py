"""Synthetic runtime configuration and delivery receipts."""

import json

import pytest

from spur import antigravity, bridge, materials, rooms, service
from spur.db import Problem, new_id, transaction
from spur.jobs import claim
from spur.models import Post
from spur.native import instructions
from spur.workspace import workspace

from .test_teams import post, start
from .test_teams import team as team
from .test_work import lab as lab
from .test_work import start as lab_start


def test_receipts_preserve_retry_unknown_and_runtime_scope(paths, team):
    path, key, _, lead, *_ = team
    post(team)
    j = claim(paths)
    j.finish("blocked", error="自检失败")
    service.action(path, j.id, "retry")
    j = claim(paths)
    j.version = "test-0.1"
    j.connected("test-only", "private", "synthetic", "thread/start", "low")
    j.sending(role="角色", prompt="仅做摘要")
    j.accepted("unconfirmed")
    j.usage = {"totalTokens": 123, "secret": 234, "other": "hidden"}
    j.finish("unknown")
    service.action(path, j.id, "close")
    turns = rooms.detail(path, key)["posts"][0]["deliveries"]
    attempts = turns[0]["attempts"]
    assert turns[0]["status"] == "closed"
    assert [a["outcome"] for a in attempts] == ["blocked", "unknown"]
    assert not attempts[0]["actual_model"] and not attempts[0]["sent_at"]
    last = attempts[-1]
    assert last["runtime_version"] == "test-0.1" and last["effort"] == "low"
    assert last["usage"] == {"totalTokens": 123}
    assert last["prompt_sha256"] == materials.digest("仅做摘要".encode())
    assert last["scope"]["tools"] == j.tools
    assert not any(
        x in json.dumps(last, ensure_ascii=False) for x in ("private", "test-only", "仅做摘要", j.ticket)
    )
    with transaction(path, write=False) as db:
        assert not db.execute("SELECT id FROM context_receipts WHERE ended_at IS NULL").fetchone()


def test_rules_are_specific_to_effective_tools_and_lead_route(paths, team):
    lead = team[3]
    post(team, kind="assign_task")
    j = start(paths, lead)
    role = instructions(j.member, j.team)
    assert "submit_result" in role and not any(
        t in role
        for t in ("assign_task", "send_message", "submit_report", "request_review", "list_members")
    )
    j.finish("done")
    post(team)
    j = start(paths, lead)
    role = instructions(j.member, j.team)
    assert "只反映你个人的授权" in role and "list_members" in role
    assert "send_message" not in role and "submit_result" not in role and "request_review" not in role
    assert len(role) < len(instructions(j.member, j.team, legacy=True))
    j.finish("done")


def test_antigravity_guide_and_unchanged_legacy_role(paths, lab):
    key, _, _, _, reviewer, _ = lab
    rooms.send(
        paths.database,
        key,
        Post(id=new_id(), revision=1, kind="assign_task", body="请直接核对", recipients=[reviewer]),
    )
    j = lab_start(paths, reviewer)
    specs = bridge.handle(j.path, j.ticket, "tools/list", {})["tools"]
    guide = antigravity.tool_guide(j)
    assert "read_material(id, offset?)" in guide and "read_skill(id)" in guide
    assert all(s["name"] + "(" in guide for s in specs)
    assert "read_artifact" not in guide and "assign_task" not in guide
    assert "run_python" not in guide and "request_review" not in guide
    assert j.ticket not in guide and str(paths.root) not in guide
    directory = workspace(paths, j.session)
    new = antigravity.prepare_role(j, directory)
    path = directory / ".agents" / "agents" / (antigravity.AGENT + ".md")
    assert "assign_task" not in new and "submit_result" in new
    old = new.replace(instructions(j.member, j.team), instructions(j.member, j.team, legacy=True))
    assert "assign_task" in old
    path.write_text(old, encoding="utf-8")
    assert antigravity.prepare_role(j, directory) == old
    assert path.read_text("utf-8") == old
    path.write_text(old + "变化", encoding="utf-8")
    with pytest.raises(Problem, match="角色文件"):
        antigravity.prepare_role(j, directory)
    j.finish("done")
