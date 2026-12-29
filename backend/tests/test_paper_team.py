import pytest

from benchmark import paper_team as team
from benchmark.run import write
from spur.config import EFFORT, Paths
from spur.db import new_id, transaction
from spur.jobs import claim
from spur.materials import digest

from .test_teams import invoke, submit


def next_member(paths):
    job = claim(paths)
    resumed = bool(job.native)
    if job.member["name"] != "Miles":
        assert not resumed
    job.connected(job.native or new_id(), "test", job.member["model"], "test", EFFORT)
    job.sending()
    job.accepted(new_id())
    job.usage = {"totalTokens": 100 if resumed else 50}
    return job


@pytest.mark.parametrize("read_both", [True, False])
def test_only_after_both_read_and_reply_and_formal_report(tmp_path, read_both, monkeypatch):
    qid = "qasper-test"
    paths = Paths(tmp_path / qid, tmp_path / "account")
    paths.root.mkdir()
    paper = "[1] Sample.\n[2] This is a synthetic test."
    question = "Is this synthetic?"
    key = {"answer": True, "count": 2, "references": [[2]]}
    meta = {qid: {"sha256": digest(question.encode()), "files": {"paper.md": digest(paper.encode())}}}
    protocol = team.plan(meta, [qid], "reserve")
    assert protocol["max_model_turns"] == 5 and "references" not in str(protocol)
    team.prepare(paths, question, {"paper.md": paper})
    with pytest.raises(FileExistsError):
        team.prepare(paths, question, {"paper.md": paper})
    leader = next_member(paths)
    people = invoke(leader, "list_members")["members"]
    assert len(people) == 2 and leader.member["name"] == "Miles"
    send = submit(leader, "convene", question, member_ids=[p["address"] for p in people])
    leader.finish("done", answer="ignore this")
    for i, row in enumerate(send["questions"]):
        peer = next_member(paths)
        assert peer.session != leader.session
        if i == 0 or read_both:
            assert "synthetic" in invoke(peer, "read_material", id=peer.materials[0])["text"]
        submit(peer, "reply_message", "True, paragraph 2", message_id=row["message_id"])
        peer.finish("done", answer="ordinary message")
    owner = next_member(paths)
    assert owner.member["name"] == "Miles"
    submit(owner, "submit_report", '{"answer":true,"evidence":[2]}')
    owner.finish("done", answer="not the formal report")
    result = team.check(paths.root, protocol, qid, question, key)
    assert result["turns"] == 4 and result["reported"]
    assert result["tokens"] == 200
    assert result["pass"] is read_both and result["consulted"] is read_both
    write(tmp_path / "plan.json", protocol)
    write(tmp_path / qid / "score.json", {"grade": result, "seconds": 7.5})
    monkeypatch.setattr(team.qasper, "tasks", lambda *_: ({qid: (question, {})}, {qid: key}, meta))
    (row,) = team.verify(tmp_path)
    assert row == {**result, "seconds": 7.5, "question_sha256": meta[qid]["sha256"]}
    write(tmp_path / qid / "score.json", {"grade": result, "seconds": -1})
    with pytest.raises(ValueError, match="耗时"):
        team.verify(tmp_path)
    with transaction(paths.database) as db:
        db.execute("UPDATE room_posts SET body='different question' WHERE kind='send_message'")
    assert not team.check(paths.root, protocol, qid, question, key)["consulted"]
    with transaction(paths.database) as db:
        db.execute("UPDATE context_receipts SET scope_json=json_insert(scope_json,'$.tools[#]','extra')")
    with pytest.raises(ValueError, match="授权"):
        team.check(paths.root, protocol, qid, question, key)
    with transaction(paths.database) as db:
        db.execute("UPDATE materials SET data=x'0001'")
    with pytest.raises(ValueError, match="原件"):
        team.check(paths.root, protocol, qid, question, key)


def test_invalid_schedule_rejected():
    for ids in ([], ["a", "a"], ["b"]):
        with pytest.raises(ValueError, match="题号"):
            team.plan({"a": {}}, ids, "reserve")
