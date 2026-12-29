import json

import pytest

from spur import starters
from tests.test_method_scripts import execute, prepare

HEADER = "endpoint,pool,a,b,both,eligible,events\n"


def test_pack_links_are_readable():
    for key in ("map", "feasibility", "protocol"):
        pack = starters.package(key)
        assert any(f.startswith("references/") for f in pack.files)
        assert any(f.startswith("assets/") for f in pack.files)
        for name in pack.files:
            if name != "SKILL.md":
                assert f"({name})" in pack.method.body


def test_cross_check_unknown_invalid_and_zero_events_separately(paths):
    skill = prepare(
        paths,
        "feasibility",
        {
            "data.csv": HEADER
            + "A,100,75,80,60,58,0\nB,100,75,80,54,45,\nC,100,75,80,,30,50\nD,100,75,80,,,\n",
            "other.csv": "test,n\none,2\n",
        },
    )
    run = execute(paths, skill / "scripts/check_counts.py")
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout) == {"endpoints": 4, "invalid": 2, "incomplete": 3}
    result = json.loads((paths.root / "outputs/counts-check.json").read_text(encoding="utf8"))
    a, b, c, d = result["rows"]
    assert a["numbers"]["events"] == 0 and not a["problems"] and a["line"] == 2
    assert b["problems"] and b["missing"] == ["events"]
    assert c["problems"] == ["events > eligible"]
    assert d["bounds"] == [55, 75] and not d["problems"] and "both" not in d["numbers"]


@pytest.mark.parametrize("text", ["", "A,10,3,4,1,1\n", "A,10,3,4,1,1,-1\n", "A,10,3,4,1,1,0\n" * 2])
def test_count_script_rejects_invalid_input(paths, text):
    skill = prepare(paths, "feasibility", {"data.csv": HEADER + text})
    run = execute(paths, skill / "scripts/check_counts.py")
    assert run.returncode != 0 and "无法复算" in run.stderr
    assert not (paths.root / "outputs/counts-check.json").exists()


def test_ambiguous_version_is_not_picked_by_name(paths):
    skill = prepare(paths, "feasibility", {"one.csv": HEADER, "two.csv": HEADER})
    run = execute(paths, skill / "scripts/check_counts.py")
    assert run.returncode != 0 and "唯一" in run.stderr
