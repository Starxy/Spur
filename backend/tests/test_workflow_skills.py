"""Five default methods, with reproducible scripts retained as package resources."""

import re

from spur import resources, service, skill_packages, starters, welcome
from spur.db import transaction


def test_default_workflows_have_resolvable_references_and_no_tool_manuals(paths):
    welcome.install(paths)
    saved = service.overview(paths.database)["skills"]
    assert {s["name"] for s in saved} == {
        "凝练研究问题",
        "构想竞争假设",
        "证据溯源",
        "独立评议想法",
        "综合评议与修订",
    }
    assert len(saved) == 5
    for skill in saved:
        package = skill_packages.load(paths.skills / skill["slug"])
        assert package.checksum == skill["sha256"]
        assert all(
            path in package.files
            for path in re.findall(r"\]\(((?:assets|references|scripts)/[^)]+)\)", package.method.body)
        )
        for path, data in package.files.items():
            if path.endswith(".md"):
                assert not re.search(
                    rb"\b(read_skill|read_material|write_output|run_python|record_finding|inspect_tables)\b",
                    data,
                ), path
    source = next(s for s in saved if s["name"] == "证据溯源")
    with transaction(paths.database, write=False) as db:
        _, files = resources.skill_snapshot(db, source["id"])
        assert {
            "scripts/overlap.py",
            "references/lineage.md",
            "assets/lineage.json",
        } <= files.keys()


def test_release_contains_only_standalone_workflows(paths):
    import pytest

    from spur.db import Problem

    expected = {item[0] for item in starters.STARTERS.values()}
    assert {p.parent.name for p in starters.METHODS.glob("*/SKILL.md")} == expected
    for key, (slug, _) in starters.STARTERS.items():
        assert starters.package(key).files == skill_packages.load(starters.METHODS / slug).files
    with pytest.raises(Problem):
        starters.package("quantity")
    welcome.install(paths)
    assert all("legacy" not in s for s in service.overview(paths.database)["skills"])


def test_only_service_level_mcp_connections_are_persisted(paths):
    with transaction(paths.database, write=False) as db:
        schema = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    assert "mcp_servers" in schema
    assert not {"mcp_tools", "mcp_receipts"} & schema
