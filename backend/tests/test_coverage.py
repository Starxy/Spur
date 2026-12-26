"""M1-02 · Reproduce the published facts from the original CSV bytes."""

import json

import pytest

from spur.coverage import InvalidCSV, check_coverage

from .support import R17


def sample(name):
    return (R17 / "inputs" / f"{name}.csv").read_bytes()


def test_published_c1():
    expected = json.loads((R17 / "reports/C1.json").read_text(encoding="utf-8"))
    assert check_coverage("E1", sample("E1"), "P1", sample("P1")) == expected


@pytest.mark.parametrize(("name", "covered", "missing", "extra", "duplicates", "passed"), [
    ("P2", 4, [], [], [], True),
    ("P3", 2, ["D03", "D04"], [{"id": "D05", "lines": [5]}], [{"id": "D02", "lines": [3, 4]}], False),
    ("P-empty", 0, ["D01", "D02", "D03", "D04"], [], [], False),
    ("P-case", 3, ["D04"], [{"id": "d04", "lines": [5]}], [], False),
])
def test_coverage_counts_distinct_ids(name, covered, missing, extra, duplicates, passed):
    facts = check_coverage("E1", sample("E1"), name, sample(name))
    assert facts["coveredCount"] == covered
    assert facts["missing"] == missing
    assert facts["extra"] == extra
    assert facts["duplicates"] == duplicates
    assert facts["passed"] is passed
    if name == "P-empty":
        assert facts["scanned"] == {"startLine": None, "endLine": None}


def test_duplicate_expected_id_identifies_both_lines():
    with pytest.raises(InvalidCSV) as problem:
        check_coverage("rev1", sample("E-dup"), "P1", sample("P1"))
    assert problem.value.issue == {
        "slot": "expected", "rev": "rev1", "line": 4, "code": "duplicate_id", "firstLine": 3,
    }


@pytest.mark.parametrize(("slot", "data", "line", "code"), [
    ("expected", b"ID\nD01\n", 1, "invalid_header"),
    ("expected", b"id\n", 1, "empty_expected"),
    ("expected", b"id\nD01\n\n", 3, "invalid_row"),
    ("expected", b"id\n D01\n", 2, "invalid_id"),
    ("predictions", b"score,id\n1,a", 1, "invalid_header"),
    ("predictions", sample("P-empty-id"), 3, "invalid_id"),
    ("predictions", b"id,score\nD01 \x01,1", 2, "invalid_id"),
    ("predictions", b"id,score\n" + b"a" * 2001 + b",1", 2, "invalid_id"),
    ("predictions", b"id,score\nD01", 2, "invalid_row"),
    ("predictions", b'id,score\nD01,"x\ny"\n', 2, "invalid_row"),
    ("predictions", b"id,score\nD01,3\rD02,1", 2, "invalid_row"),
])
def test_invalid_csv_locates_the_physical_line(slot, data, line, code):
    expected = data if slot == "expected" else sample("E1")
    predictions = data if slot == "predictions" else sample("P1")
    with pytest.raises(InvalidCSV) as problem:
        check_coverage("v1", expected, "v2", predictions)
    assert problem.value.issue == {
        "slot": slot, "rev": "v1" if slot == "expected" else "v2", "line": line, "code": code,
    }


def test_exact_ids_and_opaque_scores():
    original = 'id\r\n"甲,""01"""\r\n001\r\n' + "测" * 2000
    expected = original.encode("utf-8-sig")
    predictions = ('id,score\n001,\n"甲,""01""",' + "x" * 150000 + "\n" + "测" * 2000 + ",无").encode()
    facts = check_coverage("v1", expected, "v2", predictions)
    assert facts["passed"] is True
    assert facts["coveredCount"] == 3
    assert facts["scanned"] == {"startLine": 2, "endLine": 4}


@pytest.mark.parametrize("extra_row", [b"D04,", b"004,"])
def test_a_full_intersection_alone_does_not_pass(extra_row):
    facts = check_coverage("E1", sample("E1"), "v3", sample("P2") + extra_row)
    assert facts["coveredCount"] == 4 and facts["missing"] == []
    assert facts["passed"] is False
