"""The web gallery saves verified folders with prerequisites, never a partial text copy."""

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
        chosen = {}
        for example in examples:
            key = example["key"]
            package = starters.package(key)
            assert package.method.body == example["body"] and not example["tools"]
            result = client.post(f"/api/methods/{key}")
            assert result.is_success, result.text
            item = result.json()
            assert item["sha256"] == package.checksum
            assert item["file_count"] == len(package.files)
            chosen[key] = item["id"]
            with transaction(paths.database, write=False) as db:
                assert resources.skill_snapshot(db, item["id"])[1] == package.files
                if key == "frame":
                    assert {s["starter"] for s in resources.catalog(db)["skills"]} == {
                        "frame",
                        "humanization",
                        "common",
                    }
        assert client.post("/api/methods/frame").json()["id"] == chosen["frame"]
        assert client.post("/api/methods/unknown").status_code == 409
        assert client.get("/api/methods").json() == examples
    person = service.save_member(
        paths.database,
        Member(name="组员", role="调研", runtime="agy", model="model", skills=list(chosen.values())),
    )
    chat = service.create_chat(paths.database, Chat(member_id=person["id"]))
    service.send(
        paths.database, chat["id"], Message(native_tools=False, id=new_id(), revision=1, body="整理方法")
    )
    job = start(paths, person["id"])
    assert set(job.tools) == {"read_material", "read_skill"}
    folder = workspace(paths, job.session)
    for example in examples:
        if example["key"] == "shared":
            continue
        key = chosen[example["key"]]
        assert invoke(job, "read_skill", id=key)["body"] == example["body"]
        package = starters.package(example["key"])
        root = resources.skill_path(folder, package.slug).parent
        assert all((root / name).read_bytes() == value for name, value in package.files.items())
    assert "error" in invoke(job, "inspect_tables", ids=[])
    assert "error" in invoke(job, "convene", member_ids=[], request_id="ask", body="讨论")
