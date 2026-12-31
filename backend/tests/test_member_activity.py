"""Member pages join existing work without publishing anything to a conversation."""

import pytest

from spur import member_activity, rooms, service
from spur.db import Problem, new_id, transaction
from spur.jobs import claim
from spur.member_activity import snapshot
from spur.models import Chat, Message

from .test_agenda import add, request
from .test_member_profiles import change
from .test_memory import save
from .test_teams import post, start, submit
from .test_teams import team as team


def test_plan_running_decision_report_and_historical_signature(paths, team):
    path, key, _, lead, peer, _ = team
    plan = add(team, title="核对分组标准")
    add(team, title="补齐附件", blocker="缺少表二")
    assert snapshot(path, lead)["current"][0]["status"] == "planned"
    assert snapshot(path, lead)["help"][0]["blocker"] == "缺少表二"
    root = request(plan, lead)
    rooms.send(path, key, root)
    assert [w["status"] for w in snapshot(path, lead)["current"]] == ["queued"]
    first = start(paths, lead)
    assert snapshot(path, lead)["current"][0]["status"] == "running"
    ask = submit(first, "request_decision", "哪一组？")["id"]
    first.finish("done", answer="私下准备中的文字")
    waiting = snapshot(path, lead)
    assert not waiting["current"] and {w["status"] for w in waiting["help"]} == {"obstacle", "decision"}
    assert "哪一组" in str(waiting) and "私下准备" not in str(waiting)
    assert not snapshot(path, peer)["help"]
    post(team, "decision", [lead], reply_to=ask)
    back = start(paths, lead)
    report = submit(back, "submit_result", "一致性核查", task_id=root.id)["id"]
    back.finish("done")
    change(path, lead, name="新称呼")
    after = snapshot(path, lead)
    assert [w["status"] for w in after["current"]] == ["review"]
    assert [w["status"] for w in after["help"]] == ["obstacle"]
    assert [(r["id"], r["author"], r["title"]) for r in after["items"]] == [
        (report, "知远", "一致性核查")
    ]
    assert not snapshot(path, peer, "results")["items"]
    change(path, lead, disabled=True)
    disabled = snapshot(path, lead)
    assert disabled["items"][0]["previous"] and not disabled["current"] and not disabled["help"]
    assert all(t["author"] == "知远" for t in snapshot(path, lead, "history")["items"])


def test_memory_is_only_the_recipient_sent_edition_and_teammate_result(paths, team):
    path, _, _, lead, peer, _ = team
    note = save(team, "已发送的原句", room=True)
    save(team, "从未选中", room=True)
    post(team, memories=[note], goal={"question": "核对版本"})
    assert not snapshot(path, lead, "memory")["items"]
    first = start(paths, lead)
    job = submit(first, "assign_task", member_id=peer)["id"]
    first.finish("done", answer="未定稿")
    assert snapshot(path, lead)["current"][0]["status"] == "waiting"
    assert snapshot(path, peer)["current"][0]["status"] == "queued"
    other = start(paths, peer)
    delivered = submit(other, "submit_result", "分工结果", task_id=job)["id"]
    other.finish("done")
    assert not snapshot(path, peer)["current"]
    assert snapshot(path, peer)["items"][0]["id"] == delivered
    assert not snapshot(path, peer, "memory")["items"]
    save(team, "未发出的修订版", room=True, **note)
    notes = snapshot(path, lead, "memory")["items"]
    assert len(notes) == 1 and notes[0]["version"] == 1 and notes[0]["changed"]
    assert notes[0]["title"] == "已发送的原句" and notes[0]["scope"] == "project"
    assert not any(text in str(notes) for text in ("未发出", "从未选中", first.ticket))
    assert "未定稿" not in str(snapshot(path, lead, "history"))


def test_missing_deliverable_is_not_a_result_and_stopped_work_is_history(paths, team):
    path, key, _, _, peer, _ = team
    root = post(team, "assign_task", [peer])
    start(paths, peer).finish("done", answer="未通过工具提交")
    assert snapshot(path, peer)["help"][0]["status"] == "missing"
    assert not snapshot(path, peer, "results")["items"]
    rooms.stop_commission(path, key, root.id, 1)
    assert not snapshot(path, peer)["help"]
    assert snapshot(path, peer, "history")["items"][0]["root_id"] == root.id


def test_unsent_notes_do_not_appear_in_memory(paths, team):
    path, _, _, lead, *_ = team
    post(team, memories=[save(team, "不发送")], goal={"question": "核对版本"})
    job = claim(paths)
    job.finish("blocked", error="环境未就绪")
    assert snapshot(path, lead)["help"][0]["status"] == "blocked"
    assert not snapshot(path, lead, "memory")["items"]


def test_private_work_files_and_pagination_use_the_right_chat(paths, team, monkeypatch):
    path, _, _, lead, peer, _ = team
    chat = service.create_chat(path, Chat(member_id=lead))["id"]
    for i in range(4):
        service.send(path, chat, Message(id=new_id(), revision=1, body=f"工作 {i}"))
    assert len(snapshot(path, lead)["current"]) == 4
    first = claim(paths)
    first.sending()
    with transaction(path) as db:
        db.execute(
            "INSERT INTO artifacts VALUES(?,?,?,?,?,?)",
            (new_id(), first.id, "摘要.csv", "0" * 64, 1, b"x"),
        )
    assert not snapshot(path, lead)["items"]
    first.finish("done", answer="文件已保存")
    items = snapshot(path, lead, "results")["items"]
    assert len(items) == 1 and items[0]["files"] == ["摘要.csv"] and items[0]["chat_id"] == chat
    assert not snapshot(path, peer, "history")["items"]
    monkeypatch.setattr(member_activity, "PAGE_SIZE", 2)
    latest = snapshot(path, lead, "history")
    older = snapshot(path, lead, "history", 2)
    assert latest["more"] and not older["more"]
    assert [r["title"] for r in latest["items"] + older["items"]] == [
        f"工作 {i}" for i in reversed(range(4))
    ]
    assert "ticket" not in str(latest) and "member_json" not in str(older)
    with pytest.raises(Problem):
        snapshot(path, new_id())
