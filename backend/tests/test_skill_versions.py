"""A member receives the approved snapshot, never a live view of the author's home."""

import json

import pytest

from spur import resources, service, skill_packages
from spur.db import Problem, init, new_id, rows, transaction
from spur.materials import CHUNK
from spur.models import Chat, Member, Message, Skill
from spur.native import prompt
from spur.workspace import workspace
from tests.test_skill_packages import ENTRY, FILES
from tests.test_teams import invoke
from tests.test_work import start


def install(paths, files=FILES, slug="sample-review", previous=None):
    package = skill_packages.write_new(paths, slug, files)
    form = package.method.model_copy(update={"previous": previous})
    return resources.create_skill(paths.database, form, package=package)


def ask(paths, skill, **kw):
    person = service.save_member(
        paths.database,
        Member(
            name="核对员",
            role="核查",
            runtime=kw.pop("runtime", "agy"),
            model="model",
            skills=[skill["id"]],
            **kw,
        ),
    )
    chat = service.create_chat(paths.database, Chat(member_id=person["id"]))
    service.send(paths.database, chat["id"], Message(revision=1, id=new_id(), body="找出访视条件"))
    return start(paths, person["id"])


@pytest.mark.parametrize("runtime", ["agy", "codex"])
def test_home_update_respects_running_grants(paths, runtime):
    old = install(paths)
    record = paths.skills / "sample-review"
    (record / "references/key.md").write_text("new rule", encoding="utf-8")
    edited = skill_packages.load(record)
    form = edited.method.model_copy(update={"previous": old["id"]})
    new = resources.create_skill(paths.database, form, package=edited)
    assert new["version"] == 2 and new["sha256"] != old["sha256"]
    assert resources.create_skill(paths.database, form, package=edited) == new
    with pytest.raises(Problem, match="原技能目录"):
        resources.create_skill(paths.database, form)
    record.rename(paths.skills / "out-of-view")
    job = ask(paths, old, runtime=runtime)
    assert set(job.tools) == {"read_material", "read_skill"}
    assert job.skills[0]["version"] == 1 and "new rule" not in prompt(job, [])
    contents = invoke(job, "read_skill", id=old["id"])
    assert contents["version"] == 1 and contents["slug"] == "sample-review"
    assert sorted(FILES) == [p["path"] for p in contents["files"]]
    ref = invoke(job, "read_skill", id=old["id"], path="references/key.md")
    assert ref["text"].encode() == FILES["references/key.md"]
    assert "error" in invoke(job, "read_skill", id=new["id"], path="references/key.md")
    assert "error" in invoke(job, "run_python", name="verify.py", request_id="no")
    dest = next(iter(resources.skill_files(workspace(paths, job.session), job.member)))
    assert dest.read_text("utf-8").endswith(edited.method.body + "\n")
    assert (dest.parent / "assets/tables/sample.csv").read_bytes() == FILES["assets/tables/sample.csv"]
    with transaction(paths.database) as db:
        receipts = rows(db, "SELECT scope_json FROM context_receipts")
        assert json.loads(receipts[0]["scope_json"])["skills"][0]["sha256"] == old["sha256"]
        assert any("references/key.md" in r["title"] for r in rows(db, "SELECT title FROM events"))
        assert resources.catalog(db)["skills"][0]["file_count"] == len(FILES)
    (dest.parent / "references/key.md").write_bytes(b"interference")
    with pytest.raises(Problem, match="工作区技能文件"):
        resources.prepare_skills(job, workspace(paths, job.session))


def test_read_long_reference_and_no_other_path(paths):
    data = "文" * (CHUNK + 5)
    skill = install(paths, {**FILES, "references/long.md": data.encode()})
    job = ask(paths, skill)
    args = {"id": skill["id"], "path": "references/long.md"}
    first = invoke(job, "read_skill", **args)
    last = invoke(job, "read_skill", offset=first["nextOffset"], **args)
    assert first["text"] + last["text"] == data
    assert last["nextOffset"] is None
    for invalid in [
        {"offset": -1},
        {"offset": True},
        {"path": "references/else.md"},
        {"path": "../another.md"},
        {"path": "scripts/verify.py", "run": True},
    ]:
        assert "error" in invoke(job, "read_skill", **{**args, **invalid})
    with transaction(paths.database) as db:
        db.execute("UPDATE skill_package_files SET data=? WHERE path='references/long.md'", (b"oops",))
    assert "已损坏" in invoke(job, "read_skill", **args)["error"]


def test_sync_legacy_v13_skills_without_changing_original(paths):
    db = paths.database
    original = Skill(name="synthetic-review", description="检查", body="保留原版。")
    old = resources.create_skill(db, original)
    with transaction(db) as conn:
        conn.execute("DROP TABLE skill_package_files")
        conn.execute("DROP TABLE skill_sources")
        conn.execute("PRAGMA user_version=13")
    init(db)
    updated = install(paths, previous=old["id"])
    with transaction(db, write=False) as conn:
        assert resources.skill_record(conn, old["id"])["body"] == original.body
        assert resources.skill_record(conn, updated["id"])["version"] == 2
        assert conn.execute("SELECT count(*) FROM turns").fetchone()[0] == 0


def test_does_not_propagate_metadata_permissions_to_native_files(paths):
    raw = ENTRY.replace(b"name:", b"allowed-tools: [shell]\nname:")
    job = ask(paths, install(paths, {"SKILL.md": raw}))
    dest = next(iter(resources.skill_files(workspace(paths, job.session), job.member)))
    assert "allowed-tools" not in dest.read_text("utf-8")
    assert job.member["terminal"] == "off"
