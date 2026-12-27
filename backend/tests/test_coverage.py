"""M1-02 · Reproduce the published facts from the original CSV bytes."""

import csv
import json
from collections import Counter
from pathlib import Path

import pytest

from spur.coverage import InvalidCSV, check_coverage

from .support import R17

SCIKG = Path(__file__).resolve().parents[2] / "docs/examples/scikg"


def test_network_questions_and_answer_key_are_separate_and_match_the_export():
    def rows(name):
        with (SCIKG / name).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    questions = rows("development/items.csv")
    answers = rows("development/key.csv")
    assert set(questions[0]) == {"id", "task", "text"}
    assert Counter(q["task"] for q in questions) == {"段落": 16, "事件": 16, "干预": 16}
    ids = [q["id"] for q in rows("inputs/questions.csv")]
    assert [q["id"] for q in questions] == [a["id"] for a in answers] == ids
    assert len(set(ids)) == 48
    assert all(q["text"] for q in questions) and all(a["judgment"] for a in answers)
    partial, complete = rows("inputs/partial.csv"), rows("inputs/complete.csv")
    assert complete == partial + [{"id": "Q48", "score": "1"}]
    assert sum(r["score"] == "1" for r in complete) == 43
    assert check_coverage("questions", (SCIKG / "inputs/questions.csv").read_bytes(),
                          "complete", (SCIKG / "inputs/complete.csv").read_bytes())["passed"]


def test_all_windows_are_covered_but_only_two_are_candidate_edges():
    inputs = SCIKG / "inputs"
    facts = check_coverage("windows", (inputs / "windows.csv").read_bytes(),
                           "evidence", (inputs / "evidence.csv").read_bytes())
    assert facts["passed"] and facts["coveredCount"] == 8
    with (inputs / "evidence.csv").open(encoding="utf-8", newline="") as stream:
        records = list(csv.DictReader(stream))
    passages = (inputs / "evidence.txt").read_text(encoding="utf-8").splitlines()[1:]
    assert [line.split()[0] for line in passages] == [r["id"] for r in records]
    assert [r["id"] for r in records if r["score"] == "1"] == ["W01", "W05"]
    assert "B 的表达" in passages[0] and "B 的活性" in passages[4]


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
