"""One bounded data-role packet and an untrusted diagnosis/v1 candidate."""

import json
from dataclasses import dataclass
from hashlib import sha256
from io import StringIO
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from spur.validation import Question, nonblank

MISSING_LIMIT = 32
LOG_LINE_LIMIT = 32
QUOTE_LIMIT = 512
# Leave room for the role instructions, chat template and completion in a 16k context.
MAX_PACKET_BYTES = 8192


@dataclass(frozen=True)
class TaskPacket:
    coverage: dict
    log: dict

    def content(self) -> str:
        return json.dumps(
            {"coverage": self.coverage, "log": self.log},
            ensure_ascii=False, separators=(",", ":"), sort_keys=True,
        )

    @property
    def digest(self) -> str:
        return sha256(self.content().encode()).hexdigest()

    @property
    def has_evidence(self) -> bool:
        return any(entry["quote"].strip() for entry in self.log["lines"])

    @property
    def scope(self) -> dict:
        """Retain positions and omissions, without duplicating the log."""
        return {
            "missingTotal": self.coverage["missingTotal"],
            "missingSent": len(self.coverage["missing"]),
            "missingOmitted": self.coverage["missingOmitted"],
            "logRev": self.log["rev"],
            "lines": [entry["line"] for entry in self.log["lines"]],
            "truncated": self.log["truncated"],
            "omitted": self.log["omitted"],
        }


def build_packet(facts: dict, rev: str, raw: bytes, *, first: int, last: int) -> TaskPacket:
    if first < 1 or last < first:
        raise ValueError("invalid_log_range")
    missing = facts["missing"]
    coverage = {key: facts[key] for key in (
        "expected", "predictions", "ruleRevision", "expectedCount", "coveredCount",
    )}
    coverage["scanned"] = {key: facts["scanned"][key] for key in ("startLine", "endLine")}
    coverage.update(
        missing=missing[:MISSING_LIMIT], missingTotal=len(missing),
        missingOmitted=max(0, len(missing) - MISSING_LIMIT),
        duplicateCount=len(facts["duplicates"]), extraCount=len(facts["extra"]),
    )
    lines, overlong = [], []
    beyond_budget = 0
    # splitlines() would turn Unicode separators into invented physical lines.
    for number, line in enumerate(StringIO(raw.decode("utf-8-sig"), newline="\n"), 1):
        if number > last:
            break
        if number < first:
            continue
        if number >= first + LOG_LINE_LIMIT:
            beyond_budget += 1
            continue
        quote = line.removesuffix("\r\n") if line.endswith("\r\n") else line.removesuffix("\n")
        if "\r" in quote:
            raise ValueError("invalid_log_line_ending")
        if len(quote) > QUOTE_LIMIT:
            overlong.append(number)
        else:
            lines.append({"line": number, "quote": quote})
    omitted = len(overlong) + beyond_budget
    packet = TaskPacket(coverage, {
        "rev": rev, "lines": lines, "truncated": bool(omitted),
        "omitted": {"overlongLines": overlong, "lineBudget": beyond_budget, "count": omitted},
    })
    # The serialized size includes JSON escaping. Never slice a quote or an ID to fit.
    while lines and len(packet.content().encode()) > MAX_PACKET_BYTES:
        lines.pop()
        packet.log["truncated"] = True
        packet.log["omitted"]["lineBudget"] += 1
        packet.log["omitted"]["count"] += 1
    return packet


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    rev: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    line: int = Field(ge=1)
    quote: Annotated[str, Field(max_length=QUOTE_LIMIT), AfterValidator(nonblank)]


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: Question
    status: Literal["skip_recorded", "not_explained"]
    citation: Citation | None


class Diagnosis(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    findings: list[Finding] = Field(max_length=MISSING_LIMIT)
    explanation: Question
    nextStep: Literal["inspect_latest_export", "request_evidence", "recheck_input"]


def _unique(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("duplicate_field")
        fields[key] = value
    return fields


def validate_candidate(packet: TaskPacket, content: str) -> dict:
    """Check candidate evidence against the actual packet, never hidden log lines."""
    if not packet.has_evidence:
        raise ValueError("no_fragment")
    try:
        diagnosis = Diagnosis.model_validate(json.loads(content, object_pairs_hook=_unique))
    except (ValueError, RecursionError):
        raise ValueError("invalid_diagnosis") from None
    ids = [item.id for item in diagnosis.findings]
    expected = packet.coverage["missing"]
    if len(ids) != len(expected) or set(ids) != set(expected):
        raise ValueError("finding_ids")
    # IDs may themselves contain the separator. Ambiguous lines do not settle any ID.
    skips = {}
    for entry in packet.log["lines"]:
        quote = entry["quote"]
        parts = quote.split(" skipped: ")
        if len(parts) == 2 and parts[1].strip() and quote.count(" skipped:") == 1:
            skips.setdefault(parts[0], {})[entry["line"]] = quote
    for item in diagnosis.findings:
        matches = skips.get(item.id, {})
        cite = item.citation
        if item.status == "not_explained":
            if cite is not None or matches:
                raise ValueError("missing_evidence")
        elif not cite or cite.rev != packet.log["rev"] or matches.get(cite.line) != cite.quote:
            raise ValueError("invalid_citation")
    return diagnosis.model_dump()
