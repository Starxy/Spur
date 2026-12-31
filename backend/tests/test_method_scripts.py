"""Run upstream tests in separate processes against the actual installed files."""

import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from spur import python_env, skill_home, starters

SUITES = Path(__file__).with_name("skills")
ENVIRONMENTS = tomllib.loads((SUITES / "skill-requirements.toml").read_text("utf-8"))
SCRIPTS = {p.parent.parent.name for p in starters.METHODS.glob("*/scripts/*.py")}
KDENSE = Path(__file__).parents[1] / "third_party/kdense/tests"


def test_every_executable_skill_has_a_declared_environment_and_independent_suite():
    assert set(ENVIRONMENTS) == SCRIPTS
    assert len({spec["suite"] for spec in ENVIRONMENTS.values()}) == len(SCRIPTS)


def test_ccfa_source_registry_with_maintenance_dependencies(paths):
    root = paths.skills / skill_home.starter(paths, "common")["slug"]
    checks = ENVIRONMENTS["ccf-common"]["maintenance"]
    assert checks["check_sources.py"] == checks["check_v04.py"] == ["PyYAML"]
    assert all((root / "scripts" / name).is_file() for name in checks)
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", root / "scripts/check_sources.py"],
        cwd=paths.root,
        capture_output=True,
        encoding="utf-8",
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Source registry check passed." in result.stdout


@pytest.mark.parametrize("slug", [*sorted(SCRIPTS), "nature-reviewer"])
def test_upstream_script_suite(paths, slug):
    key = next(k for k, spec in starters.STARTERS.items() if spec["slug"] == slug)
    skill_home.starter(paths, key)
    spec = ENVIRONMENTS.get(slug)
    suite = spec["suite"] if spec else f"skills/{slug}/tests"
    args = [sys.executable, "-I", "-B", "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    if spec:
        assert spec["packages"] == []
        assert spec["python"] == f"{sys.version_info.major}.{sys.version_info.minor}"
    if suite.startswith("tests/"):
        # Keep K-Dense's conftest, shared _contract and relative directory layout.
        shutil.copytree(KDENSE, paths.skills.parent / "tests")
        args.append("--import-mode=importlib")
        if os.name == "nt":
            # These two checks assert a POSIX st_mode of 0600. Exercise the same
            # write, collision and force paths on Windows through Spur below.
            args += [
                "-k",
                "not test_private_output_refuses_implicit_overwrite and "
                "not test_private_json_output_refuses_implicit_overwrite",
            ]
    result = subprocess.run(
        [*args, suite],
        cwd=paths.skills.parent,
        env={
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
            "CODEX_HOME": str(paths.codex),
        },
        capture_output=True,
        encoding="utf-8",
        timeout=75,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert " passed" in result.stdout


@pytest.mark.parametrize("key", ["hypotheses", "synthesize"])
def test_private_json_output_and_overwrite_in_host_runtime(paths, key):
    bundle = paths.skills / skill_home.starter(paths, key)["slug"]
    (paths.root / "outputs").mkdir(mode=0o700)
    output = paths.root / "outputs/一份记录.json"
    if key == "synthesize":
        script = bundle / "scripts/session_scaffold.py"
        args = [
            "--session-id",
            "test",
            "--title",
            "讨论",
            "--question",
            "条件相同吗？",
            "--participant",
            "P01",
            "--output",
            str(output),
        ]
    else:
        script = bundle / "scripts/validate_hypothesis_schema.py"
        args = [str(bundle / "assets/hypothesis_record_template.json"), "--output", str(output)]
    command = python_env.command(sys.executable, script, skill_args=args, brainstorm=key == "synthesize")
    for extra, expected in [([], 0), ([], 2), (["--force"], 0)]:
        result = subprocess.run(
            [*command, *extra], cwd=paths.root, capture_output=True, encoding="utf-8", timeout=10
        )
        assert result.returncode == expected, result.stderr
        if expected:
            assert output.read_bytes() == b"existing"
            continue
        data = json.loads(output.read_bytes())
        assert data["session"]["title"] == "讨论" if key == "synthesize" else data["valid"]
        if not extra:
            output.write_bytes(b"existing")
