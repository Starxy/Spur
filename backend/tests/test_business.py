from concurrent.futures import ThreadPoolExecutor

import pytest

from spur.db import Problem, new_id, transaction
from spur.jobs import claim, recover
from spur.materials import read_material, upload
from spur.models import Access, Chat, EditMember, Member, Message
from spur.service import action, conversation, create_chat, overview, save_member, send, set_access


def msg(revision=1):
    return Message(id=new_id(), revision=revision, body="可以并排展示两组结果吗？")


def test_concurrent_delivery(paths, chat_id, person):
    path, first = paths.database, msg()
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert {r["id"] for r in pool.map(lambda _: send(path, chat_id, first), range(15))} == {first.id}
    with pytest.raises(Problem):
        send(path, chat_id, first.model_copy(update={"body": "不同的内容"}))
    second = msg()
    send(path, chat_id, second)
    other = create_chat(path, Chat(member_id=person["id"]))
    third = msg()
    send(path, other["id"], third)
    with ThreadPoolExecutor(max_workers=4) as pool:
        active = [job for job in pool.map(lambda _: claim(paths), range(5)) if job]
    assert {job.id for job in active} == {first.id, third.id}
    for job in active:
        job.finish("done", answer="已核实。")
    assert claim(paths).id == second.id


def test_revision_and_revocation(paths, chat_id):
    path = paths.database
    a = upload(path, "组会.txt", b"record A")["id"]
    b = upload(path, "组会.txt", b"record B")["id"]
    assert a != b and a == upload(path, "组会.txt", b"record A")["id"]
    original = set_access(path, chat_id, Access(revision=1, materials=[a]))
    with pytest.raises(Problem):
        send(path, chat_id, msg(1))
    send(path, chat_id, msg(2))
    job = claim(paths)
    job.connected("cid", "login", "synthetic", "start")
    job.sending()
    job.accepted("turn-1")
    assert read_material(path, job.ticket, {"id": a})["text"] == "record A"
    assert "error" in read_material(path, job.ticket, {"id": b})
    enlarged = set_access(path, chat_id, Access(revision=2, materials=[a, b]))
    assert enlarged["session_id"] == original["session_id"]
    assert "error" in read_material(path, job.ticket, {"id": b})
    send(path, chat_id, msg(3))
    revoked = set_access(path, chat_id, Access(revision=3, materials=[b]))
    assert revoked["session_id"] != original["session_id"]
    assert job.stopping()
    with pytest.raises(Problem):
        read_material(path, job.ticket, {"id": a})
    assert [t["status"] for t in conversation(path, chat_id)["turns"]] == ["stopping", "cancelled"]
    job.finish("cancelled")
    send(path, chat_id, msg(4))
    replacement = claim(paths)
    assert not replacement.native and replacement.materials == [b]
    assert "error" in read_material(path, replacement.ticket, {"id": a})


def test_restart_before_and_after_send(paths, chat_id):
    path = paths.database
    first = msg()
    send(path, chat_id, first)
    send(path, chat_id, msg())
    pending = claim(paths)
    recover(paths)
    job = claim(paths)
    assert job.id == pending.id and job.ticket != pending.ticket
    with pytest.raises(InterruptedError):
        pending.sending()
    job.sending()
    recover(paths)
    assert claim(paths) is None
    assert conversation(path, chat_id)["turns"][0]["status"] == "unknown"
    with pytest.raises(Problem):
        action(path, job.id, "retry")
    action(path, job.id, "close")
    assert claim(paths) is None
    send(path, chat_id, msg(2))
    assert claim(paths).session != job.session


def test_disable_and_history(paths, chat_id, person):
    path = paths.database
    send(path, chat_id, msg())
    job = claim(paths)
    job.finish("done", answer="合成答复")
    values = {k: person[k] for k in Member.model_fields}
    edit = EditMember(**{**values, "name": "小数"}, disabled=True, revision=1)
    save_member(path, edit, person["id"])
    with pytest.raises(Problem):
        send(path, chat_id, msg(2))
    with pytest.raises(Problem):
        save_member(path, edit, person["id"])
    history = conversation(path, chat_id)
    assert history["sessions"][0]["member"]["name"] == "方差"
    assert history["sessions"][1]["member"]["name"] == "小数"
    assert history["turns"][0]["answer"] == "合成答复"
    assert not history["materials"] and overview(path)["members"][0]["disabled"]
    with transaction(path, write=False) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
