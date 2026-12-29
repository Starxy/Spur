"""A member receives the approved snapshot, never a live view of the author's home."""

import json

import pytest

from spur import antigravity, resources, service, skill_packages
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


def ask(paths, skill, body="找出访视条件", siblings=(), **kw):
    person = service.save_member(
        paths.database,
        Member(
            name="核对员",
            role="核查",
            runtime=kw.pop("runtime", "agy"),
            model="model",
            skills=[skill["id"], *(s["id"] for s in siblings)],
            **kw,
        ),
    )
    chat = service.create_chat(paths.database, Chat(member_id=person["id"]))
    service.send(paths.database, chat["id"], Message(revision=1, id=new_id(), body=body))
    return start(paths, person["id"])


@pytest.mark.parametrize("runtime", ["codex", "agy"])
@pytest.mark.parametrize("explicit", [True, False])
def test_sibling_links_resolve_only_assigned_versions_in_this_turn(paths, runtime, explicit):
    def bundle(slug, instructions, *, manual=False):
        files = {
            "SKILL.md": (f"---\nname: {slug}\ndescription: Read notes.\n---\n{instructions}").encode()
        }
        if manual:
            files["agents/openai.yaml"] = b"policy:\n  allow_implicit_invocation: false\n"
        return install(paths, files, slug)

    entry = bundle(
        "entry",
        "[Review](../review/SKILL.md) [Again](../review/SKILL.md#notes) "
        "[Check](../check/SKILL.md) [Draft](../draft/SKILL.md) "
        "[Other](../../private/SKILL.md) [Outside](https://example.org/../out/SKILL.md)",
    )
    with transaction(paths.database, write=False) as db:
        assert resources.catalog(db)["skills"][0]["related_slugs"] == ["review", "check", "draft"]
    review = bundle("review", "first version only")
    manual = bundle("check", "manual check", manual=True)
    hidden = bundle("draft", "unassigned")
    target = paths.skills / "review" / "SKILL.md"
    target.write_bytes(target.read_bytes() + b"\nversion two")
    revised = skill_packages.load(target.parent)
    newer = resources.create_skill(
        paths.database,
        revised.method.model_copy(update={"previous": review["id"]}),
        package=revised,
    )
    job = ask(
        paths,
        entry,
        body="$entry $check" if explicit else "$entry",
        siblings=(review, manual),
        runtime=runtime,
    )
    result = invoke(job, "read_skill", id=entry["id"])
    links = result["related_skills"]
    assert links == [
        {"package": s["slug"], "id": s["id"], "version": 1}
        for s in ([review, manual] if explicit else [review])
    ]
    assert invoke(job, "read_skill", id=links[0]["id"])["body"] == "first version only"
    for other in [hidden, newer]:
        assert other["id"] not in str(result)
        assert "error" in invoke(job, "read_skill", id=other["id"])
    assert "error" in invoke(job, "read_skill", id=entry["id"], path="../review/SKILL.md")
    assert "private" not in str(result["notes"]) and "out" not in str(result["notes"])


@pytest.mark.parametrize("runtime", ["agy", "codex"])
def test_home_update_respects_running_grants(paths, runtime):
    old = install(paths)
    record = paths.skills / "sample-review"
    (record / "references/key.md").write_text("new rule", encoding="utf-8")
    edited = skill_packages.load(record)
    form = edited.method.model_copy(update={"previous": old["id"]})
    new = resources.create_skill(paths.database, form, package=edited)
    assert new["version"] == 2 and new["sha256"] != old["sha256"]
    assert new["file_count"] == len(FILES)
    assert resources.create_skill(paths.database, form, package=edited) == new
    with pytest.raises(Problem, match="原技能目录"):
        resources.create_skill(paths.database, form)
    record.rename(paths.skills / "out-of-view")
    job = ask(paths, old, runtime=runtime)
    assert set(job.tools) == {"read_material", "read_skill"}
    if runtime == "agy":
        assert "read_skill(id, path?, offset?, paths?)" in antigravity.tool_guide(job)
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


def test_batch_of_references_and_script_is_bounded_atomic_and_resumable(paths):
    data = "字" * (CHUNK + 1)
    long = "references/long.md"
    skill = install(paths, {**FILES, long: data.encode()})
    job = ask(paths, skill)
    names = ["references/key.md", long, "scripts/verify.py", "assets/tables/sample.csv"]
    args = {"id": skill["id"], "paths": names}
    result = invoke(job, "read_skill", **args)
    parts = result["parts"]
    assert [part["path"] for part in parts] == names
    assert sum(len(part["text"]) for part in parts) <= CHUNK * 2
    assert parts[2]["text"].encode() == FILES[names[2]]
    last = invoke(job, "read_skill", id=skill["id"], path=long, offset=parts[1]["nextOffset"])
    assert parts[1]["text"] + last["text"] == data
    assert parts[1]["sha256"] == last["sha256"]
    for invalid in (
        None,
        [],
        long,
        [42],
        [long, long],
        names + ["SKILL.md"],
        [long, "../key.md"],
        [long, "references/absent.md"],
    ):
        assert "error" in invoke(job, "read_skill", id=skill["id"], paths=invalid)
    assert "error" in invoke(job, "read_skill", **args, offset=1)
    assert "error" in invoke(job, "read_skill", **args, path=long)
    with transaction(paths.database, write=False) as db:
        # Failed batches must not leave a record of partial reads.
        assert (
            db.execute("SELECT count(*) FROM events WHERE title LIKE '读取技能文件 %'").fetchone()[0]
            == 5
        )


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


def test_script_run_uses_signed_off_bytes_and_existing_execution_permission(paths, monkeypatch):
    from spur import experiments
    from spur.materials import digest

    script = b"print('approved')\r\n"
    skill = install(paths, {**FILES, "scripts/verify.py": script})
    job = ask(paths, skill, environment="python", tools=["run_python", "write_output"])
    submitted = []

    def fake_execute(_paths, _folder, frozen, tick, *, skill_args):
        assert skill_args == []
        tick(None)
        submitted.append(frozen.read_bytes())
        return {"exit_code": 0, "stdout": "approved", "stderr": ""}

    monkeypatch.setenv("SPUR_EXEC_HOME", str(paths.codex))
    monkeypatch.setattr(experiments, "execute", fake_execute)
    (paths.skills / "sample-review/scripts/verify.py").write_bytes(b"changed")
    args = {"skill_id": skill["id"], "name": "scripts/verify.py", "request_id": "once"}
    for bad in [
        {"skill_id": new_id()},
        {"name": "assets/tables/sample.csv"},
        {"name": "scripts/../script.py"},
        {"name": "scripts/missing.py"},
        {"args": []},
    ]:
        assert "error" in invoke(job, "run_python", **{**args, **bad})
    assert "error" in invoke(job, "run_python", name=args["name"], request_id="without-version")
    result = invoke(job, "run_python", **args)
    assert result["sha256"] == digest(script) and result["path"] == args["name"]
    assert result["skill_id"] == skill["id"]
    assert invoke(job, "run_python", **args)["duplicate"]
    assert submitted == [script]
    with transaction(paths.database, write=False) as db:
        commands = rows(db, "SELECT title,detail FROM events WHERE kind='command'")
        assert any(
            "synthetic-review v1" in r["title"] and digest(script) in r["detail"] for r in commands
        )


def test_skill_argv_sibling_import_and_relative_assets_are_reproducible(paths, monkeypatch):
    import subprocess
    import sys

    from spur import experiments, python_env

    payload = {
        **FILES,
        "scripts/helper.py": b"prefix='saved:'\n",
        "scripts/verify.py": b"import sys,helper\nfrom pathlib import Path\nprint(helper.prefix+sys.argv[1]+(Path(__file__).parents[1]/'references/key.md').read_text('utf-8'))\n",
    }
    skill = install(paths, payload)
    job = ask(paths, skill, environment="python", tools=["run_python", "write_output"])

    def execute(_paths, folder, script, tick, *, skill_args):
        tick(None)
        check = subprocess.run(
            python_env.command(sys.executable, script, skill_args=skill_args),
            cwd=folder,
            capture_output=True,
            encoding="utf-8",
            timeout=10,
        )
        return {"exit_code": check.returncode, "stdout": check.stdout, "stderr": check.stderr}

    monkeypatch.setenv("SPUR_EXEC_HOME", str(paths.codex))
    monkeypatch.setattr(experiments, "execute", execute)
    (paths.skills / "sample-review/scripts/helper.py").write_text("raise RuntimeError", encoding="utf-8")
    (paths.skills / "sample-review/references/key.md").unlink()
    args = dict(skill_id=skill["id"], name="scripts/verify.py", request_id="one", argv=["a b&1"])
    result = invoke(job, "run_python", **args)
    assert result["exit_code"] == 0 and result["stdout"].strip() == "saved:a b&1按访视编号配对。"
    assert result["package_sha256"] == skill["sha256"] and result["argv"] == args["argv"]
    assert invoke(job, "run_python", **args)["duplicate"]
    for bad in (["later"], [None], {"key": "later"}, ["a"] * 33, ["a" * 513], ["\0"]):
        assert "error" in invoke(job, "run_python", **{**args, "argv": bad})


@pytest.mark.parametrize("runtime", ["codex", "agy"])
@pytest.mark.parametrize(
    "text, selected",
    [("请核对", False), ("$sample-review-more", False), ("请用 $sample-review 核查。", True)],
)
def test_explicit_only_must_be_mentioned_and_dependencies_are_inert(paths, text, selected, runtime):
    config = b"""interface:
  display_name: Review
  default_prompt: Use $sample-review
policy:
  allow_implicit_invocation: false
dependencies:
  tools:
    - type: mcp
      value: not_authorized
"""
    skill = install(paths, {**FILES, "agents/openai.yaml": config})
    with transaction(paths.database, write=False) as db:
        entry = resources.catalog(db)["skills"][0]
        assert entry["explicit_only"] and "starter" not in entry
    job = ask(paths, skill, body=text, runtime=runtime)
    folder = workspace(paths, job.session)
    native = next(iter(resources.skill_files(folder, job.member)))
    assert not native.parent.exists()
    if runtime == "agy":
        assert resources.skill_name(skill["id"]) not in antigravity.prepare_role(job, folder)
    assert "not_authorized" not in job.tools
    result = invoke(job, "read_skill", id=skill["id"])
    if selected:
        assert result["explicit_only"] and result["display_name"] == "Review"
        assert job.skills[0]["requested"]
        assert result["default_prompt"] == "Use $sample-review"
        assert invoke(job, "read_skill", id=skill["id"], path="references/key.md")["text"]
    else:
        assert "明确点名" in result["error"] and not job.skills
        assert "明确点名" in invoke(job, "read_skill", id=skill["id"], path="references/key.md")["error"]
        assert (
            "明确点名" in invoke(job, "read_skill", id=skill["id"], paths=["references/key.md"])["error"]
        )


def test_readable_pdf_and_opaque_assets_keep_their_own_checksums(paths):
    from .test_authorization import synthetic_pdf

    pdf = synthetic_pdf().getvalue()
    skill = install(
        paths,
        {
            **FILES,
            "references/article.pdf": pdf,
            "assets/letter.docx": b"PK\x03\x04\x00",
            "LICENSE.txt": b"Synthetic",
        },
    )
    job = ask(paths, skill)
    record = invoke(job, "read_skill", id=skill["id"], path="references/article.pdf")
    assert "Synthetic record Q48" in record["text"] and "第 1 页" in record["text"]
    assert "二进制" in invoke(job, "read_skill", id=skill["id"], path="assets/letter.docx")["error"]
    with transaction(paths.database, write=False) as db:
        assert resources.skill_snapshot(db, skill["id"])[1]["references/article.pdf"] == pdf
        info = resources.catalog(db)["skills"][0]
        assert info["asset_count"] == info["reference_count"] == 2 and info["script_count"] == 1
