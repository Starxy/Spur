import os
from pathlib import Path

import pytest

from spur import skill_packages as packages
from spur.db import Problem

ENTRY = b"---\nname: synthetic-review\ndescription: >\n  Check\n  pairs.\n---\nRead references/key.md."
FILES = {
    "SKILL.md": ENTRY,
    "references/key.md": "按访视编号配对。\r\n".encode(),
    "assets/tables/sample.csv": b"id,value\n01,0\n",
    "scripts/verify.py": b"raise AssertionError('discovery ran a script')\n",
}


def test_home_contains_only_opt_in_copies(paths):
    assert packages.home(paths) == paths.root / "home" / "skills"
    assert not paths.skills.exists()
    saved = packages.write_new(paths, "synthetic-review", FILES)
    assert saved.method.description == "Check pairs."
    assert saved.files == FILES
    assert saved.checksum == packages.load(paths.skills / saved.slug).checksum
    with pytest.raises(Problem, match="不会覆盖"):
        packages.write_new(paths, saved.slug, {"SKILL.md": ENTRY})
    source = paths.skills / saved.slug
    (source / "references/key.md").write_text("changed", "utf-8")
    (source / ".env").write_text("do not include", "utf-8")
    (source / "extra.txt").write_text("do not include", "utf-8")
    edited = packages.load(source)
    assert edited.ignored == 2
    assert edited.checksum != saved.checksum
    assert set(edited.files) == set(FILES)


@pytest.mark.parametrize("code", [5, 32])
def test_working_copy_retries_a_short_windows_directory_lock(paths, monkeypatch, code):
    rename = Path.rename
    attempts = []

    def locked(source, target):
        attempts.append(source)
        if len(attempts) == 1:
            error = PermissionError("folder in use")
            error.winerror = code
            raise error
        return rename(source, target)

    monkeypatch.setattr(Path, "rename", locked)
    saved = packages.write_new(paths, "synthetic-review", FILES)
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    assert packages.load(paths.skills / saved.slug).files == FILES
    assert list(paths.skills.iterdir()) == [paths.skills / saved.slug]


@pytest.mark.parametrize(("code", "attempts"), [(5, 4), (1314, 1)])
def test_working_copy_propagates_persistent_or_unrelated_denials(paths, monkeypatch, code, attempts):
    calls = []

    def denied(source, target):
        calls.append(source)
        error = PermissionError("denied")
        error.winerror = code
        raise error

    monkeypatch.setattr(Path, "rename", denied)
    with pytest.raises(PermissionError, match="denied"):
        packages.write_new(paths, "synthetic-review", FILES)
    assert len(calls) == attempts
    assert not list(paths.skills.iterdir())


def test_retry_never_overwrites_a_new_working_copy(paths, monkeypatch):
    def competing_copy(source, target):
        target.mkdir()
        (target / "SKILL.md").write_bytes(b"local changes")
        error = PermissionError("busy")
        error.winerror = 5
        raise error

    monkeypatch.setattr(Path, "rename", competing_copy)
    with pytest.raises(Problem, match="不会覆盖"):
        packages.write_new(paths, "synthetic-review", FILES)
    assert (paths.skills / "synthetic-review" / "SKILL.md").read_bytes() == b"local changes"


def test_bom_crlf_descriptive_title_and_permissions_are_plain_data():
    raw = (
        "---\nname: test-method\nmetadata:\n  display-name: 样本核查\ndescription: 'Check: zero'\n"
        "allowed-tools: [shell]\n---\n## 核实\n\n保持 0。"
    ).replace("\n", "\r\n")
    parsed = packages.parse(raw.encode("utf-8-sig"))
    assert parsed.name == "样本核查"
    assert parsed.description == "Check: zero"
    assert parsed.body == "## 核实\n\n保持 0。"
    assert "tools" not in parsed.model_dump()


@pytest.mark.parametrize(
    "header",
    [
        "description: test",
        "name: name\ndescription: ",
        "name: []\ndescription: test",
        "name: a\nname: b\ndescription: c",
        "name: &x user\ndescription: *x",
        "name: x\ndescription: {a: b}",
        "name: a\ndescription: " + "z" * 1025,
        "name: :\ndescription: fold",
    ],
)
def test_invalid_metadata_is_rejected(header):
    with pytest.raises(Problem):
        packages.parse(f"---\n{header}\n---\nSome instructions".encode())


@pytest.mark.parametrize(
    "filename",
    [
        "scripts/../bad.py",
        "C:/test.py",
        "references/info.md:doc",
        "assets/aux.json",
        "assets/.git/x.md",
        "references/test/SKILL.md",
        "scripts/run.exe",
        r"scripts\a.py",
        "references/1/2/3/4/5.txt",
        "references/note.md ",
        "SKILL.md/child.txt",
        "assets/.. /escape.txt",
        "references/_/?.py",
    ],
)
def test_invalid_bundle_paths(paths, filename):
    with pytest.raises(Problem):
        packages.write_new(paths, "review", {"SKILL.md": ENTRY, filename: b"bad"})
    assert not paths.skills.exists()


@pytest.mark.parametrize("folder", ["../escape", ".codex", "nul", "C:dir", "./bin", "a/b", ""])
def test_rejects_outside_directory(paths, folder):
    with pytest.raises(Problem):
        packages.write_new(paths, folder, FILES)


@pytest.mark.parametrize("bad", [b"z" * (packages.MAX_FILE + 1), b"\xff", b"bad\0text"])
def test_failed_copy_does_not_leave_incomplete_skill(paths, bad):
    with pytest.raises(Problem):
        packages.write_new(paths, "review", {**FILES, "assets/info.md": bad})
    assert not list(paths.skills.iterdir())


def test_hardlinks_to_unrelated_files_are_rejected(paths):
    packages.write_new(paths, "review", FILES)
    folder = paths.skills / "review"
    private = Path(paths.root, "unrelated.txt")
    private.write_text("unrelated")
    os.link(private, folder / "references/private.txt")
    with pytest.raises(Problem, match="普通文件"):
        packages.load(folder)


def test_total_and_file_count_limits(paths, monkeypatch):
    monkeypatch.setattr(packages, "MAX_TOTAL", 99)
    with pytest.raises(Problem, match="总大小"):
        packages.write_new(paths, "review", FILES)
    monkeypatch.setattr(packages, "MAX_TOTAL", 30000)
    with pytest.raises(Problem, match="64 份"):
        packages.write_new(
            paths, "review", {"SKILL.md": ENTRY, **{f"assets/{i}.md": b"a" for i in range(64)}}
        )
