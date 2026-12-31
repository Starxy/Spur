"""Shipped examples become real versioned skills only when a researcher saves them."""

from spur import resources, service, starters
from spur.db import new_id, transaction
from spur.models import Chat, Member, Message
from spur.workspace import workspace

from .test_api import make_client
from .test_teams import invoke
from .test_work import start


def test_research_methods_are_opt_in_versioned_and_do_not_grant_tools(paths):
    with make_client(paths) as client:
        examples = client.get("/api/methods").json()
        assert len(examples) == len(starters.STARTERS) == len({m["name"] for m in examples})
        with transaction(paths.database, write=False) as db:
            assert resources.catalog(db)["skills"] == []
        chosen = []
        for example in examples:
            assert set(example["tools"]) <= resources.BUILTINS.keys()
            package = starters.package(example["key"])
            assert package.method.body.startswith(example["body"] + "\n\n## 配套文件")
            assert example["body"] and not example["tools"]
            result = client.post(
                "/api/skills", json={key: example[key] for key in ("name", "body", "description")}
            )
            assert result.is_success
            chosen.append(result.json()["id"])
        assert client.get("/api/methods").json() == examples
    db = paths.database
    person = service.save_member(
        db, Member(name="组员", role="调研", runtime="agy", model="model", skills=chosen)
    )
    chat = service.create_chat(db, Chat(member_id=person["id"]))
    service.send(db, chat["id"], Message(native_tools=False, id=new_id(), revision=1, body="整理方法"))
    job = start(paths, person["id"])
    assert set(job.tools) == {"read_material", "read_skill"}
    files = resources.skill_files(workspace(paths, job.session), job.member)
    for key, example in zip(chosen, examples, strict=True):
        assert invoke(job, "read_skill", id=key)["body"] == example["body"]
        target = next(p for p, k in files.items() if k == key)
        assert target.name == "SKILL.md" and target.read_text("utf-8").endswith(example["body"] + "\n")
    assert "error" in invoke(job, "inspect_tables", ids=[])
    assert "error" in invoke(job, "convene", member_ids=[], request_id="ask", body="讨论")
