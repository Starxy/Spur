import json

import pytest

from spur.reading_case import sources

from .test_method_scripts import execute, prepare


def test_paired_recount_and_reasons(paths):
    skill = prepare(paths, "evidence", sources())
    result = execute(paths, skill / "scripts/audit.py")
    assert result.returncode == 0, result.stderr
    scores = json.loads(result.stdout)
    assert scores["local"]["gained"] == ["P09", "P10"]
    assert scores["local"]["lost"] == ["P04"]
    assert scores["local"]["neither"] == ["P11"]
    assert scores["verified"] == dict(
        denominator=4,
        baseline=2,
        revision=2,
        gained=["P08"],
        lost=["P05"],
        both=["P02"],
        neither=["P11"],
    )
    output = json.loads((paths.root / "outputs/evidence-audit.json").read_bytes())
    assert output["missing"]["P04"] == [[], ["S8"]]
    assert output["missing"]["P11"] == [["S7"], ["S7"]]
    assert len(output["sha256"]) == 3


@pytest.mark.parametrize("change", ["duplicate", "missing", "repeated", "header"])
def test_rejects_incomplete_comparisons(paths, change):
    inputs = sources()
    lines = inputs["回引五句.csv"].splitlines()
    if change == "header":
        lines[0] = lines[0][:-2]
    elif change == "duplicate":
        lines.append(lines[-1])
    elif change == "missing":
        lines.pop()
    else:
        lines[-1] = "P01,S1,S1,S2,S3,S4"
    inputs["回引五句.csv"] = "\n".join(lines)
    skill = prepare(paths, "evidence", inputs)
    result = execute(paths, skill / "scripts/audit.py")
    assert result.returncode and "无法复算" in result.stderr
    assert not (paths.root / "outputs/evidence-audit.json").exists()
