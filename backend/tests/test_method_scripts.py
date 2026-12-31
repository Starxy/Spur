"""One explicit environment and test entry per shipped executable skill."""

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from spur import skill_home, starters

SUITES = Path(__file__).with_name("skills")
ENVIRONMENTS = tomllib.loads((SUITES / "skill-requirements.toml").read_text("utf-8"))
SCRIPTS = {p.parent.parent.name for p in starters.METHODS.glob("*/scripts/*.py")}


def test_every_executable_skill_has_a_declared_environment_and_independent_suite():
    assert set(ENVIRONMENTS) == SCRIPTS == {p.stem for p in SUITES.glob("*.py")}


@pytest.mark.parametrize("slug", sorted(SCRIPTS))
def test_isolated_script_suite(paths, slug):
    spec = ENVIRONMENTS[slug]
    key = next(k for k, (name, _) in starters.STARTERS.items() if name == slug)
    bundle = paths.skills / skill_home.starter(paths, key)["slug"]
    (paths.root / "outputs").mkdir()
    # Mirror Spur's restricted, standard-library-only runtime for current bundles.
    # A new dependency must also be supported in the runtime before release.
    assert spec["packages"] == []
    assert spec["python"] == f"{sys.version_info.major}.{sys.version_info.minor}"
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-S", "-X", "utf8", SUITES / f"{slug}.py", bundle],
        cwd=paths.root,
        capture_output=True,
        encoding="utf-8",
        timeout=10,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Ran 0 tests" not in result.stderr
    assert not list(paths.root.glob("outputs/*.py"))
