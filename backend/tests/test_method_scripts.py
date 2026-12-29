"""Execute only the repository's own utilities against synthetic, temporary files."""

import json
import subprocess
import sys

import pytest

from spur import research_case, skill_home
from spur.db import new_id


def prepare(paths, key, inputs):
    slug = skill_home.starter(paths, key)["slug"]
    for folder in ("inputs", "outputs"):
        (paths.root / folder).mkdir()
    for name, value in inputs.items():
        dest = paths.root / "inputs" / (new_id() + "_" + name)
        dest.write_bytes(value if isinstance(value, bytes) else value.encode())
    return paths.skills / slug


def execute(paths, script):
    return subprocess.run(
        [sys.executable, "-I", "-B", "-S", "-X", "utf8", str(script)],
        cwd=paths.root,
        capture_output=True,
        encoding="utf-8",
        timeout=10,
    )


def test_confirmed_clock_pairs(paths):
    skill = prepare(paths, "coverage", research_case.sources())
    config = skill / "assets/pairing.json"
    (paths.root / "outputs/pairing.json").write_bytes(config.read_bytes())
    result = execute(paths, skill / "scripts/pair_audit.py")
    assert result.returncode == 0, result.stderr
    check = json.loads(result.stdout)
    assert [check[k] for k in ("union", "common", "one_to_one", "valid")] == [123, 117, 116, 113]
    assert check["by_reason"] == {
        "unmatched": 6,
        "duplicate": 1,
        "missing": 2,
        "invalid": 1,
        "valid": 113,
    }
    details = json.loads((paths.root / "outputs/pair-audit.json").read_bytes())
    assert details["examples"]["invalid"][0]["key"] == ["0073", "V1"]
    assert len(details["examples"]["invalid"][0]["lines"]) == 3
    assert all(len(s["sha256"]) == 64 for s in details["sources"])


@pytest.mark.parametrize("bad", ["unknown", "same", "ambiguous", "short", "column", "absent"])
def test_reject_inapplicable_pairings(paths, bad):
    items = {"a.csv": "id,x\n1,0\n", "b.csv": "id,x\n1,1\n"}
    if bad == "short":
        items["b.csv"] = "id,x\n1\n"
    skill = prepare(paths, "coverage", items)
    if bad == "ambiguous":
        (paths.root / "inputs/b.csv").write_text(items["b.csv"])
    entries = [{"file": k, "keys": ["id"], "value": "x"} for k in items]
    if bad == "same":
        entries[1]["file"] = "a.csv"
    if bad == "unknown":
        entries[0]["file"] = "../b.csv"
    if bad == "column":
        entries[0]["value"] = "id"
    if bad != "absent":
        (paths.root / "outputs/pairing.json").write_text(json.dumps({"tables": entries}))
    result = execute(paths, skill / "scripts/pair_audit.py")
    assert result.returncode != 0 and "无法复算" in result.stderr
    assert not (paths.root / "outputs/pair-audit.json").exists()


def test_doi_groups_are_not_independent_observations(paths):
    inputs = research_case.sources()
    skill = prepare(
        paths, "literature", {k: v for k, v in inputs.items() if k.endswith((".json", ".ris"))}
    )
    result = execute(paths, skill / "scripts/doi_audit.py")
    assert result.returncode == 0, result.stderr
    check = json.loads(result.stdout)
    assert [check[k] for k in ("records", "unique_dois", "with_abstract", "skipped_files")] == [
        3,
        2,
        1,
        0,
    ]
    assert "未核实" in check["scope"]
    details = json.loads((paths.root / "outputs/doi-audit.json").read_bytes())
    assert len(details["groups"]["10.0000/mock.clock.a"]) == 2
    assert details["warnings"][0]["doi"] == "10.0000/mock.clock.a"


def test_doi_coverage_marks_skips_and_missing_values(paths):
    datasets = {
        "list.json": '{"items":[{"title":"A"},{"title":"B", "DOI": "bad"}]}',
        "records.ris": "TY  - JOUR\nTI  - C\nDO  - 10.1234/B\nAB  - \n   included\nER  - \n",
        "incomplete.ris": "TY  - JOUR\nDO  - 10.1234/B",
        "bad.json": "not JSON",
        "data.csv": "id,title\n1,example\n",
    }
    skill = prepare(paths, "literature", datasets)
    result = execute(paths, skill / "scripts/doi_audit.py")
    assert result.returncode == 0
    check = json.loads(result.stdout)
    assert check["without_identifiable_doi"] == 2 and check["records"] == 3
    assert check["with_abstract"] == 1 and check["skipped_files"] == 3
