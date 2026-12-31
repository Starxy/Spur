import asyncio

import pytest

from spur import desktop, resources, skill_home, skill_packages, starters
from spur.db import Problem, transaction
from spur.models import Skill
from tests.test_api import make_client
from tests.test_skill_packages import FILES


def request(paths, action, **more):
    msg = {"op": "skills", "action": action, **more}
    return asyncio.run(desktop.dispatch(paths, None, msg))["value"]


def test_private_discovery_review_save_and_stale_checks(paths):
    assert request(paths, "scan")["items"] == []
    assert not paths.skills.exists()
    assert request(paths, "open") == {"directory": str(paths.skills)}
    slug = "quality"
    skill_packages.write_new(paths, slug, FILES)
    broken = paths.skills / "missing"
    broken.mkdir()
    items = request(paths, "scan")["items"]
    assert items[0]["state"] == "error" and items[1]["state"] == "new"
    assert items[1]["count"] == len(FILES) and items[1]["scripts"] == 1
    assert "files" not in items[1]
    assert request(paths, "open", slug=slug)["directory"] == str(paths.skills / slug)
    preview = request(paths, "review", slug=slug)
    assert all(f["state"] == "new" for f in preview["files"])
    save = {"slug": slug, "checksum": preview["sha256"], "previous": None}
    old = request(paths, "save", **save)
    assert request(paths, "save", **save)["id"] == old["id"]
    assert request(paths, "scan")["items"][1]["state"] == "same"
    source = paths.skills / slug
    (source / "references/key.md").write_text("first change")
    (source / "scripts/verify.py").unlink()
    preview = request(paths, "review", slug=slug)
    assert preview["removed"] == ["scripts/verify.py"]
    assert preview["previous"]["id"] == old["id"]
    assert {f["path"] for f in preview["files"] if f["state"] == "changed"} == {"references/key.md"}
    save.update(previous=old["id"], checksum=preview["sha256"])
    (source / "references/key.md").write_text("second change")
    with pytest.raises(Problem, match="文件有变化"):
        request(paths, "save", **save)
    save.update(checksum=request(paths, "review", slug=slug)["sha256"])
    with pytest.raises(Problem, match="已有更新"):
        request(paths, "save", **{**save, "previous": None})
    new = request(paths, "save", **save)
    assert new["version"] == 2 and new["family"] == old["family"]
    with transaction(paths.database, write=False) as db:
        assert not db.execute("SELECT count(*) FROM turns").fetchone()[0]
        assert len(resources.catalog(db)["skills"]) == 2


def test_web_skill_working_copy_and_frozen_file_preview(paths):
    first = resources.create_skill(
        paths.database, Skill(name="样本", description="表格", body="请看 0。")
    )
    slug = "sample"
    request(paths, "copy", key=first["id"], slug=slug)
    preview = request(paths, "review", slug=slug)
    assert preview["previous"]["id"] == first["id"]
    assert preview["name"] == "样本"
    second = request(paths, "save", slug=slug, previous=first["id"], checksum=preview["sha256"])
    assert second["version"] == 2
    with make_client(paths) as api:
        for method in ("get", "post"):
            assert getattr(api, method)("/api/desktop/skills").status_code == 404
        base = f"/api/skills/{second['id']}/files/"
        assert api.get(base + "0").json()["text"] == preview["files"][0]["text"]
        assert api.get(base + "-1").status_code == 404
        assert api.get(base + "1").status_code == 404
    with pytest.raises(Problem, match="不会覆盖"):
        request(paths, "copy", key=second["id"], slug=slug)


def test_import_is_a_copy_and_cannot_select_other_folders(paths):
    source = paths.root / "example"
    for key, data in FILES.items():
        target = source / key
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(data)
    (source / ".env").write_text("not copied")
    result = request(paths, "import", directory=str(source))
    assert result == {"slug": "example", "ignored": 1}
    assert not (paths.skills / "example/.env").exists()
    assert not (paths.skills / "example").samefile(source)
    for bad in ["..", "../example", str(source), "C:", "aux"]:
        with pytest.raises(Problem):
            request(paths, "open", slug=bad)
        with pytest.raises(Problem):
            request(paths, "review", slug=bad)
    with pytest.raises(Problem):
        request(paths, "import", directory=str(source))
    assert skill_home.scan(paths)["items"][0]["state"] == "new"


@pytest.mark.parametrize("key", starters.STARTERS)
def test_starters_retain_original_files_without_assigning_members(paths, key):
    index = request(paths, "scan")["starters"]
    slug = index[key]["slug"]
    assert request(paths, "starter", key=key) == {"slug": slug}
    info = request(paths, "review", slug=slug)
    assert index[key]["name"] == info["name"]
    assert index[key]["scripts"] == info["scripts"]
    assert index[key]["category"] == "research"
    entry = next(f["text"] for f in info["files"] if f["path"] == "SKILL.md")
    assert info["name"] in entry
    package = skill_packages.load(paths.skills / slug)
    assert package.ignored == 0 and package.checksum == starters.STARTERS[key]["sha256"]
    assert {f["path"] for f in info["files"]} == set(package.files)
    assert any(f.startswith(("references/", "core/")) for f in package.files)
    with transaction(paths.database, write=False) as db:
        assert not resources.catalog(db)["skills"]
        assert not db.execute("SELECT count(*) FROM members").fetchone()[0]
    with pytest.raises(Problem, match="不会覆盖"):
        request(paths, "starter", key=key)


@pytest.mark.parametrize("key", ["frame", "review", "common"])
def test_desktop_starter_saves_its_verified_prerequisites_together(paths, key):
    name = request(paths, "starter", key=key)["slug"]
    group = starters.group((key,))
    assert {item["starter"] for item in request(paths, "scan")["items"]} == set(group)
    summary = request(paths, "review", slug=name)
    assert summary["required_slugs"] == starters.dependencies(key)
    saved = request(paths, "save", slug=name, checksum=summary["sha256"])
    with transaction(paths.database, write=False) as db:
        actual = resources.catalog(db)["skills"]
        by_id = {item["id"]: item["starter"] for item in actual}
        assert len(actual) == len(group)
        assert tuple(by_id[sid] for sid in [saved["id"], *saved["required_ids"]]) == group
        assert not db.execute("SELECT 1 FROM members").fetchone()


def test_conflicting_personal_preflight_keeps_its_contents_and_rolls_back_other_installs(paths):
    name = request(paths, "starter", key="frame")["slug"]
    path = paths.skills / "ccf-common/references/preferences.md"
    changed = path.read_bytes() + b"\nPersonal notes\n"
    path.write_bytes(changed)
    info = request(paths, "review", slug="ccf-common")
    mine = request(paths, "save", slug="ccf-common", checksum=info["sha256"])
    assert "starter" not in mine
    summary = request(paths, "review", slug=name)
    with pytest.raises(Problem, match="ccf-common"):
        request(paths, "save", slug=name, checksum=summary["sha256"])
    with pytest.raises(Problem, match="ccf-common"):
        skill_home.save_method(paths.database, "frame")
    assert path.read_bytes() == changed
    with transaction(paths.database, write=False) as db:
        assert [s["id"] for s in resources.catalog(db)["skills"]] == [mine["id"]]


def test_desktop_authoring_is_file_backed_and_never_overwrites(paths):
    form = {"name": "表格_核查", "description": "请查单位和空值。", "body": "从原件的第一行开始。"}
    info = request(paths, "create", slug="table-check", method=form)
    saved = (paths.skills / "table-check/SKILL.md").read_bytes()
    assert skill_packages.parse(saved).body == form["body"]
    assert request(paths, "scan")["items"][0]["previous"]["id"] == info["id"]
    with pytest.raises(Problem, match="同名"):
        request(paths, "create", slug="another", method=form)
    with pytest.raises(Problem, match="不会覆盖"):
        request(paths, "create", slug="table-check", method={**form, "name": "新技能"})
    assert saved == (paths.skills / "table-check/SKILL.md").read_bytes()
    assert not (paths.skills / "another").exists()
