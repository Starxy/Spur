"""Deterministic coverage/v1 facts. No log interpretation or score evaluation."""

import csv
import unicodedata
from io import StringIO

# The score is opaque. A valid field can span almost the entire 1 MiB upload.
csv.field_size_limit(max(csv.field_size_limit(), 1024 * 1024))


class InvalidCSV(ValueError):
    def __init__(self, slot: str, rev: str, line: int, code: str, **details):
        super().__init__(code)
        self.issue = {"slot": slot, "rev": rev, "line": line, "code": code, **details}


def _ids(slot: str, rev: str, data: bytes):
    header = ["id"] if slot == "expected" else ["id", "score"]
    text = data.decode("utf-8-sig")
    if not text:
        raise InvalidCSV(slot, rev, 1, "invalid_header")
    # Parse one physical line at a time. Quoted fields may not span lines.
    for number, line in enumerate(StringIO(text, newline=""), 1):
        try:
            row = next(csv.reader([line], strict=True))
        except csv.Error:
            raise InvalidCSV(slot, rev, number, "invalid_row") from None
        if line.endswith("\r"):
            raise InvalidCSV(slot, rev, number, "invalid_row")
        if number == 1:
            if row != header:
                raise InvalidCSV(slot, rev, number, "invalid_header")
            continue
        if len(row) != len(header):
            raise InvalidCSV(slot, rev, number, "invalid_row")
        identifier = row[0]
        if (
            not 1 <= len(identifier) <= 2000
            or identifier != identifier.strip()
            or any(unicodedata.category(c) == "Cc" for c in identifier)
        ):
            raise InvalidCSV(slot, rev, number, "invalid_id")
        yield number, identifier


def check_coverage(expected_rev: str, expected: bytes, predictions_rev: str, predictions: bytes) -> dict:
    required: dict[str, int] = {}
    for line, identifier in _ids("expected", expected_rev, expected):
        if identifier in required:
            raise InvalidCSV(
                "expected", expected_rev, line, "duplicate_id", firstLine=required[identifier]
            )
        required[identifier] = line
    if not required:
        raise InvalidCSV("expected", expected_rev, 1, "empty_expected")

    observed: dict[str, list[int]] = {}
    end = None
    for end, identifier in _ids("predictions", predictions_rev, predictions):
        observed.setdefault(identifier, []).append(end)

    missing = [key for key in required if key not in observed]
    duplicates = [{"id": key, "lines": lines} for key, lines in observed.items() if len(lines) > 1]
    extra = [{"id": key, "lines": lines} for key, lines in observed.items() if key not in required]
    return {
        "ruleRevision": "coverage/v1",
        "expected": expected_rev,
        "predictions": predictions_rev,
        "expectedCount": len(required),
        "coveredCount": len(required) - len(missing),
        "missing": missing,
        "duplicates": duplicates,
        "extra": extra,
        "passed": not (missing or duplicates or extra),
        "scanned": {"startLine": 2 if end else None, "endLine": end},
        "missingEvidence": [{"id": key, "expectedLine": required[key]} for key in missing],
    }
