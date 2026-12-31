"""Integration checks for locked directories, shared resources and permissions."""

import re

import pytest
import yaml

from spur import antigravity, resources, service, skill_packages, starters, welcome
from spur.db import Problem, new_id, transaction
from spur.models import Chat, Member, Message
from spur.native import prompt
from spur.workspace import workspace

from .test_teams import invoke
from .test_work import start


def test_complete_bundles_and_nature_manifests(paths):
    welcome.install(paths)
    saved = service.overview(paths.database)["skills"]
    slugs = {s["slug"] for s in saved}
    assert slugs == {p.parent.name for p in starters.METHODS.glob("*/SKILL.md")}
    assert slugs == {s["slug"] for s in starters.STARTERS.values()}
    assert len(saved) == len(slugs) == len(starters.BY_CHECKSUM)
    for skill in saved:
        key = skill["starter"]
        spec = starters.STARTERS[key]
        package = skill_packages.load(paths.skills / skill["slug"])
        assert package.checksum == skill["sha256"] == spec["sha256"]
        assert package.files == starters.package(key).files
        assert package.ignored == 0
        assert starters.LOCK["sources"][spec["source"]]["license"] in package.files
        assert set(skill["required_slugs"]) <= set(skill["related_slugs"]) <= slugs
        for path in re.findall(
            r"`((?:assets|references|scripts)/[\w./-]+\.[a-z]+)`", package.method.body
        ):
            assert path in package.files
        if "manifest.yaml" in package.files:
            manifest = yaml.safe_load(package.files["manifest.yaml"])
            assert manifest["name"] == package.slug
            required = list(manifest.get("always_load") or [])
            for group in ("references", "core", "journal_formats"):
                required.extend(item["path"] for item in manifest.get(group, {}).get("on_demand", []))
            if "quality_tools" in manifest:
                required.append(manifest["quality_tools"]["consistency_script"])
            for name in required:
                target = (paths.skills / package.slug / name).resolve(strict=True)
                assert target.relative_to(paths.skills).parts[0] in [
                    package.slug,
                    *skill["required_slugs"],
                ]
    with pytest.raises(Problem):
        starters.package("quantity")


def test_ccfa_preflight_and_cross_directory_links_are_accounted_for():
    external = set()
    for key, spec in starters.STARTERS.items():
        if spec["source"] != "ccfa":
            continue
        bundle = starters.package(key)
        if key not in ("humanization", "common"):
            required = starters.dependencies(key)
            assert required == ["ccf-humanization", "ccf-common"]
            links = [f"../{slug}/SKILL.md" for slug in required]
            assert bundle.method.body.index(links[0]) < bundle.method.body.index(links[1])
        for name, data in bundle.files.items():
            if not name.endswith(".md"):
                continue
            # Inline examples sometimes use a path relative to the owner entry
            # instead of the reference file. Check the exact target in its sibling.
            for path in re.findall(
                r"(?:\]\(|`)(?:\.\./)+(ccf-[\w-]+/[\w./-]+\.(?:md|py))(?=[`)#])", data.decode()
            ):
                if not (starters.METHODS / path).is_file():
                    external.add(path)
    assert external == set(starters.LOCK["sources"]["ccfa"]["external_references"])


def test_incomplete_or_modified_prerequisite_is_never_granted(paths):
    welcome.install(paths)
    saved = {s["starter"]: s for s in service.overview(paths.database)["skills"]}
    role = Member(name="甲", role="构想", runtime="codex", model="model")
    old = saved["common"]
    folder = paths.skills / old["slug"]
    path = folder / "references/preferences.md"
    path.write_bytes(path.read_bytes() + b"changed")
    with pytest.raises(Problem, match="上游清单"):
        starters.package("common", paths.skills)
    edited = skill_packages.load(folder)
    other = resources.create_skill(
        paths.database, edited.method.model_copy(update={"previous": old["id"]}), package=edited
    )
    for skills in (
        [saved["frame"]["id"]],
        [saved[k]["id"] for k in ("humanization", "frame")] + [other["id"]],
    ):
        with pytest.raises(Problem, match="ccf-common"):
            service.save_member(paths.database, role.model_copy(update={"skills": skills}))
    templates = welcome.role_templates(service.overview(paths.database)["skills"])
    for template in templates:
        assert not set(template["skills"]) & {old["id"], other["id"], saved["frame"]["id"]}


@pytest.mark.parametrize("runtime", ["codex", "agy"])
def test_native_and_restricted_cross_package_files_use_granted_originals(paths, runtime):
    welcome.install(paths)
    ids = {s["starter"]: s["id"] for s in service.overview(paths.database)["skills"]}
    keys = starters.group(("frame", "reading", "review"), related=True)
    person = service.save_member(
        paths.database,
        Member(name="甲", role="评议", runtime=runtime, model="model", skills=[ids[k] for k in keys]),
    )
    chat = service.create_chat(paths.database, Chat(member_id=person["id"]))
    service.send(
        paths.database,
        chat["id"],
        Message(native_tools=False, id=new_id(), revision=1, body="$ccf-idea-optimizer"),
    )
    job = start(paths, person["id"])
    folder = workspace(paths, job.session)
    role = antigravity.prepare_role(job, folder)
    assert "../skills/ccf-idea-optimizer" in role and "../skills/nature-shared" not in role
    assert "ccf-humanization、ccf-common" in prompt(job, [])
    idea = invoke(job, "read_skill", id=ids["frame"])
    assert [s["id"] for s in idea["related_skills"]] == [
        ids[k] for k in ("humanization", "common", "literature", "critique")
    ]
    for name in ("ccf-common", "ccf-humanization"):
        assert resources.skill_path(folder, name).is_file()
    read = invoke(job, "read_skill", id=ids["common"], path="references/preferences.md")
    assert "Resolve Once" in read["text"]
    assert "error" in invoke(job, "read_skill", id=ids["sources"])
    for owner, path in (
        ("review", "core/consistency-sweep.md"),
        ("reading", "core/paper-type-taxonomy.md"),
    ):
        document = invoke(job, "read_skill", id=ids[owner])
        (shared,) = document["related_skills"]
        assert shared["id"] == ids["shared"] and shared["references_only"]
        target = resources.skill_path(folder, document["slug"]).parent / "../nature-shared" / path
        assert (
            target.read_bytes() == invoke(job, "read_skill", id=shared["id"], path=path)["text"].encode()
        )
        assert "error" in invoke(job, "read_skill", id=ids[owner], path="../nature-shared/" + path)
    assert not resources.skill_path(folder, "nature-shared").exists()
    for opts in (
        {},
        {"path": "SKILL.md"},
        {"paths": ["core/consistency-sweep.md", "scripts/check_consistency.py"]},
    ):
        assert "error" in invoke(job, "read_skill", id=ids["shared"], **opts)


def test_only_service_level_mcp_connections_are_persisted(paths):
    with transaction(paths.database, write=False) as db:
        schema = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    assert "mcp_servers" in schema
    assert not {"mcp_tools", "mcp_receipts"} & schema
