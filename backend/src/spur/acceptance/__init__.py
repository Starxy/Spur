"""Reproduce C1 and verify the submitted evidence without trusting the executor."""

import json
from dataclasses import dataclass, field

from spur.coverage import InvalidCSV, check_coverage
from spur.diagnosis import MAX_PACKET_BYTES, build_packet, validate_candidate
from spur.diagnosis.executor import request_digest


@dataclass(frozen=True)
class Submission:
    first: int
    last: int
    packet_sha256: str
    scope: dict
    candidate: dict = field(repr=False)
    request_sha256: str | None = None


@dataclass(frozen=True)
class Review:
    reason: str | None = None
    checks: dict = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.reason is None


def same_json(left, right) -> bool:
    # In Python 0 == False and 1 == True, but the evidence must preserve JSON types.
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def assess(
    rule: str, refs: dict[str, str], raw: dict[str, bytes], facts: dict,
    submission: Submission | None,
) -> Review:
    if rule != "coverage/v1":
        return Review("rule_changed")
    try:
        verified = check_coverage(
            refs["expected"], raw["expected"], refs["predictions"], raw["predictions"],
        )
    except (InvalidCSV, UnicodeError):
        return Review("coverage_mismatch")
    if not same_json(verified, facts):
        return Review("coverage_mismatch")

    checks = {"coverage": "matched", "unassigned": 0, "items": []}
    if verified["passed"]:
        return Review("unexpected_candidate") if submission else Review(checks=checks)
    if submission is None:
        return Review("missing_candidate")
    try:
        packet = build_packet(
            verified, refs["log"], raw["log"], first=submission.first, last=submission.last,
        )
    except ValueError:
        return Review("packet_mismatch", checks)
    if (
        packet.digest != submission.packet_sha256 or not same_json(packet.scope, submission.scope)
        or not packet.has_evidence or len(packet.content().encode()) > MAX_PACKET_BYTES
    ):
        return Review("packet_mismatch", checks)
    if submission.request_sha256 is not None and submission.request_sha256 != request_digest(packet):
        return Review("invalid_receipt", checks)
    checks["unassigned"] = packet.scope["missingOmitted"]
    try:
        answer = validate_candidate(packet, json.dumps(submission.candidate))
    except ValueError as exc:
        return Review(str(exc), checks)

    by_id = {item["id"]: item for item in answer["findings"]}
    for required in verified["missingEvidence"][:len(by_id)]:
        item = by_id[required["id"]]
        checks["items"].append({
            **required, "status": item["status"],
            "logLine": item["citation"]["line"] if item["citation"] else None,
        })
    return Review(checks=checks)
