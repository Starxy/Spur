from spur import materials, service
from spur.db import new_id
from spur.models import Access, Chat, Member, Message

from .test_teams import invoke
from .test_work import start


def test_search_more_than_ten_matches_and_read_exact_context(paths):
    body = "导读\n" + "".join(f"第 {n} 段。  Phase[{n}]。\r\n" for n in range(1, 14))
    db = paths.database
    paper = materials.upload(db, "文章.md", body.encode())
    other = materials.upload(db, "未授权.md", b"Phase")
    reader = service.save_member(
        db, Member(name="读者", role="核查", runtime="agy", model="model", tools=["search_material"])
    )
    chat = service.create_chat(db, Chat(member_id=reader["id"]))
    service.set_access(db, chat["id"], Access(revision=1, materials=[paper["id"]]))
    service.send(db, chat["id"], Message(native_tools=False, id=new_id(), revision=2, body="请查原文。"))
    job = start(paths, reader["id"])
    args = {"id": paper["id"], "query": "phase["}
    assert not invoke(job, "search_material", **args)["matches"]
    args.update(ignore_case=True, context=20)
    page = invoke(job, "search_material", **args)
    assert len(page["matches"]) == 10
    second = invoke(job, "search_material", **args, offset=page["nextOffset"])
    assert second["nextOffset"] is None and len(second["matches"]) == 3
    assert page["sha256"] == paper["sha256"] == second["sha256"]
    for i, m in enumerate(page["matches"] + second["matches"], 1):
        assert m["line"] == i + 1
        assert m["matchOffset"] == body.index(f"Phase[{i}]")
        source = invoke(job, "read_material", id=paper["id"], offset=m["offset"], length=len(m["text"]))
        assert m["text"] == source["text"]
    for change in (
        {"id": other["id"]},
        {"ignore_case": 1},
        {"context": True},
        {"context": -1},
        {"context": 701},
        {"offset": 1.5},
        {"offset": len(body) + 1},
    ):
        assert "error" in invoke(job, "search_material", **{**args, **change})
