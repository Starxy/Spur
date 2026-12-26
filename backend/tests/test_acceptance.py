"""M1-04 · Deterministic review, without a database or a model."""

from dataclasses import replace

import pytest

from spur.acceptance import Submission, assess
from spur.coverage import check_coverage
from spur.diagnosis import build_packet

from .support import R17
from .test_diagnosis import report


def sample(predictions="P1", log="L1"):
    refs = {"expected": "E1", "predictions": predictions, "log": log}
    raw = {key: (R17 / "inputs" / (value + (".txt" if key == "log" else ".csv"))).read_bytes()
           for key, value in refs.items()}
    return refs, raw, check_coverage("E1", raw["expected"], predictions, raw["predictions"])


def sent(facts, refs, raw, answer, *, first=1, last=4):
    packet = build_packet(facts, refs["log"], raw["log"], first=first, last=last)
    return Submission(first, last, packet.digest, packet.scope, answer)


def test_recompute_three_of_four_is_deliverable_but_still_blocks_comparison():
    refs, raw, facts = sample()
    review = assess("coverage/v1", refs, raw, facts, sent(facts, refs, raw, report("diagnosis")))
    assert review.passed and not facts["passed"]
    assert review.checks == {
        "coverage": "matched", "unassigned": 0,
        "items": [{"id": "D04", "expectedLine": 5, "status": "skip_recorded", "logLine": 3}],
    }


def test_only_clean_coverage_can_pass_without_a_role():
    refs, raw, facts = sample("P2", "L2")
    assert assess("coverage/v1", refs, raw, facts, None).passed
    bogus = sent(facts, refs, raw, report("diagnosis"))
    assert assess("coverage/v1", refs, raw, facts, bogus).reason == "unexpected_candidate"
    refs, raw, facts = sample()
    assert assess("coverage/v1", refs, raw, facts, None).reason == "missing_candidate"


@pytest.mark.parametrize("change", [
    {"rev": "L2"}, {"line": 2}, {"quote": "D04 skipped: input missing "},
    {"quote": "D04 skipped: another reason"},
])
def test_recheck_each_original_citation_even_after_a_valid_native_receipt(change):
    refs, raw, facts = sample()
    answer = report("diagnosis")
    answer["findings"][0]["citation"].update(change)
    review = assess("coverage/v1", refs, raw, facts, sent(facts, refs, raw, answer))
    assert not review.passed and review.reason == "invalid_citation"


def test_different_basis_or_scope_cannot_reuse_the_candidate():
    refs, raw, facts = sample()
    candidate = sent(facts, refs, raw, report("diagnosis"))
    assert assess("coverage/v2", refs, raw, facts, candidate).reason == "rule_changed"
    for changed in (facts | {"coveredCount": 4}, facts | {"missingEvidence": []},
                    facts | {"passed": 0}, facts | {"scanned": {"startLine": 3, "endLine": 4}}):
        assert assess("coverage/v1", refs, raw, changed, candidate).reason == "coverage_mismatch"
    alternate = raw | {"predictions": (R17 / "inputs/P2.csv").read_bytes()}
    assert assess("coverage/v1", refs, alternate, facts, candidate).reason == "coverage_mismatch"
    for changed in (replace(candidate, last=2), replace(candidate, packet_sha256="0" * 64),
                    replace(candidate, scope=candidate.scope | {"lines": [1, 3]})):
        assert assess("coverage/v1", refs, raw, facts, changed).reason == "packet_mismatch"
    assert assess("coverage/v1", refs | {"log": "L2"}, raw, facts, candidate).reason == "packet_mismatch"
