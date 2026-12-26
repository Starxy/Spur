"""M1-03 · Evidence and candidate checks use only the supplied fragment."""

import json

import pytest
from jsonschema import Draft202012Validator

from spur.coverage import check_coverage
from spur.diagnosis import build_packet, validate_candidate

from .contract import DOCS
from .support import R17


def report(name):
    return json.loads((R17 / f"reports/{name}.json").read_text(encoding="utf-8"))


def test_full_lines_only_and_physical_numbers_survive_truncation():
    full = "😺" * 512
    too_long = "D04 skipped: " + "😺" * 500
    raw = f"\ufeffprivate\r\n{too_long}\r\nD04 skipped: input missing\r\n{full}\r\nprivate"
    packet = build_packet(report("C1"), "L1", raw.encode(), first=2, last=4)
    assert packet.log == {
        "rev": "L1",
        "lines": [
            {"line": 3, "quote": "D04 skipped: input missing"},
            {"line": 4, "quote": full},
        ],
        "truncated": True,
        "omitted": {"overlongLines": [2], "lineBudget": 0, "count": 1},
    }
    assert validate_candidate(packet, json.dumps(report("diagnosis"))) == report("diagnosis")


def test_only_the_first_32_missing_in_e1_order_and_counts_are_disclosed():
    ids = [f"X{i}" for i in range(40, 0, -1)]
    facts = check_coverage(
        "E", ("id\n" + "\n".join(ids) + "\ncovered").encode(),
        "P", b"id,score\ncovered,private\nextra,0\nextra,1",
    )
    packet = build_packet(facts, "L", b"B started", first=1, last=1)
    assert packet.coverage == {
        "expected": "E", "predictions": "P", "ruleRevision": "coverage/v1",
        "expectedCount": 41, "coveredCount": 1, "scanned": {"startLine": 2, "endLine": 4},
        "missing": ids[:32], "missingTotal": 40, "missingOmitted": 8,
        "duplicateCount": 1, "extraCount": 1,
    }
    assert len(facts["missing"]) == 40
    candidate = report("unknown")
    item = candidate["findings"][0]
    candidate["findings"] = [item | {"id": key} for key in ids[:32]]
    assert validate_candidate(packet, json.dumps(candidate)) == candidate
    for wrong in (ids[32], ids[0]):
        candidate["findings"][-1]["id"] = wrong
        with pytest.raises(ValueError, match="finding_ids"):
            validate_candidate(packet, json.dumps(candidate))


def test_encoded_size_limit_removes_only_complete_lines():
    line = "😺" * 512
    raw = ((line + "\n") * 20).encode()
    packet = build_packet(report("C1"), "L1", raw, first=1, last=20)
    sent = packet.log["lines"]
    assert 0 < len(sent) < 20 and len(packet.content().encode()) <= 8192
    assert all(item["quote"] == line for item in sent)
    assert packet.scope["truncated"]
    assert packet.scope["omitted"] == {
        "overlongLines": [], "lineBudget": 20 - len(sent), "count": 20 - len(sent),
    }


def test_unseen_skip_is_not_evidence_or_a_claim_about_the_whole_log():
    long_line = "D04 skipped: " + "x" * 500
    skip = "D04 skipped: input missing"
    raw = "\r\n".join([skip, long_line, "\u2028 \t", "B started"] + [""] * 29 + [skip])
    packet = build_packet(report("C1"), "L1", raw.encode(), first=2, last=34)
    assert packet.log["lines"][:2] == [
        {"line": 3, "quote": "\u2028 \t"}, {"line": 4, "quote": "B started"},
    ]
    assert packet.scope["lines"] == list(range(3, 34))
    assert packet.scope["truncated"]
    assert packet.scope["omitted"] == {"overlongLines": [2], "lineBudget": 1, "count": 2}
    assert "skipped" not in packet.content()
    assert validate_candidate(packet, json.dumps(report("unknown"))) == report("unknown")
    for number, quote in [(1, skip), (2, long_line[:512]), (2, long_line), (34, skip)]:
        fake = report("diagnosis")
        fake["findings"][0]["citation"].update(line=number, quote=quote)
        with pytest.raises(ValueError):
            validate_candidate(packet, json.dumps(fake))


@pytest.mark.parametrize("raw", [b"\n  \r\n", b"x" * 513, b"\xef\xbb\xbf"])
def test_no_usable_fragment_cannot_yield_an_unknown_diagnosis(raw):
    packet = build_packet(report("C1"), "L1", raw, first=1, last=32)
    assert not packet.has_evidence
    with pytest.raises(ValueError, match="no_fragment"):
        validate_candidate(packet, json.dumps(report("unknown")))


def test_exactly_512_codepoints_can_be_quoted_with_spaces_and_no_normalization():
    quote = "D04 skipped: " + "😺" * 498 + " "
    assert len(quote) == 512
    packet = build_packet(report("C1"), "L1", ("\ufeff" + quote + "\n").encode(), first=1, last=2)
    assert packet.scope["lines"] == [1] and not packet.scope["truncated"]
    answer = report("diagnosis")
    citation = answer["findings"][0]["citation"]
    citation.update(line=1, quote=quote)
    assert validate_candidate(packet, json.dumps(answer)) == answer
    citation["quote"] = quote.strip()
    with pytest.raises(ValueError, match="invalid_citation"):
        validate_candidate(packet, json.dumps(answer))


def test_contract_and_full_coverage_of_assigned_ids():
    schema = json.loads((DOCS / "contracts/diagnosis.v1.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    raw = (R17 / "inputs/L1.txt").read_bytes()
    packet = build_packet(report("C1"), "L1", raw, first=1, last=4)
    good = report("diagnosis")
    validator.validate(validate_candidate(packet, json.dumps(good)))
    wrong_line = report("wrong-line")
    validator.validate(wrong_line)
    record = good["findings"][0]
    for bad in (
        wrong_line, report("unknown"), good | {"findings": []},
        good | {"findings": [record, record]}, good | {"nextStep": "run_job"},
        good | {"tools": ["shell"]}, good | {"explanation": " "}, good | {"explanation": "a\0b"},
        good | {"findings": [record | {"status": "not_explained"}]},
        good | {"findings": [record | {"citation": None}]},
        good | {"findings": [record | {"citation": record["citation"] | {"rev": "L2"}}]},
        good | {"findings": [record | {"citation": record["citation"] | {"line": True}}]},
    ):
        with pytest.raises(ValueError):
            validate_candidate(packet, json.dumps(bad))
    for invalid in ("", "{}", "[]", "text " + json.dumps(good), json.dumps(good) * 2,
                    '{"nextStep":"run_job",' + json.dumps(good)[1:]):
        with pytest.raises(ValueError):
            validate_candidate(packet, invalid)


def test_id_match_is_exact_and_excess_or_duplicate_only_gets_no_findings():
    facts = report("C1")
    raw = b"DD04 skipped: input missing\nd04 skipped: input missing\nD040 skipped: input missing"
    packet = build_packet(facts, "L1", raw, first=1, last=3)
    valid = report("unknown")
    assert validate_candidate(packet, json.dumps(valid)) == valid
    other = report("diagnosis")
    other["findings"][0]["citation"].update(line=1, quote=raw.splitlines()[0].decode())
    with pytest.raises(ValueError, match="invalid_citation"):
        validate_candidate(packet, json.dumps(other))
    facts = check_coverage("E", b"id\nD04", "P", b"id,score\nD04,0\nD04,1")
    packet = build_packet(facts, "L1", raw, first=1, last=3)
    candidate = {"findings": [], "explanation": "有重复项，未确认原因。", "nextStep": "recheck_input"}
    assert validate_candidate(packet, json.dumps(candidate)) == candidate


def test_ambiguous_skip_delimiter_is_not_definitive_evidence_for_either_id():
    facts = check_coverage("E", b"id\nA\nA skipped: B\n", "P", b"id,score\n")
    line = "A skipped: B skipped: missing"
    packet = build_packet(facts, "L", line.encode(), first=1, last=1)
    cite = {"line": 1, "rev": "L", "quote": line}
    candidate = report("unknown") | {"findings": [
        {"id": key, "status": "skip_recorded", "citation": cite} for key in facts["missing"]
    ]}
    with pytest.raises(ValueError, match="invalid_citation"):
        validate_candidate(packet, json.dumps(candidate))
    for item in candidate["findings"]:
        item.update(status="not_explained", citation=None)
    assert validate_candidate(packet, json.dumps(candidate)) == candidate


def test_only_scan_bounds_may_leave_the_coverage_record():
    facts = report("C1")
    facts["scanned"]["private"] = {"nested": "NOT-A-SCAN-BOUND"}
    packet = build_packet(facts, "L1", b"B started", first=1, last=1)
    assert packet.coverage["scanned"] == {"startLine": 2, "endLine": 4}
    assert "NOT-A-SCAN-BOUND" not in packet.content()
