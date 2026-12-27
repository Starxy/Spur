"""Recompute short-answer evidence from the registered exports, never from a role's prose."""

import csv
import re
from io import StringIO

from spur.acceptance import same_json
from spur.coverage import InvalidCSV, check_coverage
from spur.errors import Failure


def flags(data: bytes):
    # Run after coverage/v1 has checked headers, widths, quoting and physical lines.
    reader = csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    next(reader)
    for line, (identifier, flag) in enumerate(reader, 2):
        yield line, identifier, flag


def measure(task: dict, files: dict[str, bytes]) -> dict:
    if "inputError" in task:
        return {"issue": task["inputError"], "parsed": None, "failed": []}
    refs = task["inputs"]
    facts = check_coverage(refs["expected"], files["expected"], refs["predictions"], files["predictions"])
    if not same_json(facts, task["coverage"]):
        raise Failure("unavailable", reason="coverage_integrity")
    return parse_result(facts, files)


def parse_result(facts, files):
    result = {
        "covered": facts["coveredCount"], "missing": facts["missing"],
        "duplicates": [d["id"] for d in facts["duplicates"]], "extra": [d["id"] for d in facts["extra"]],
        "parsed": None, "failed": [], "issue": None, "logMismatch": None,
    }
    if facts["duplicates"] or facts["extra"]:
        return result
    failed = []
    exported = {}
    for line, item, flag in flags(files["predictions"]):
        if flag not in ("0", "1"):
            return result | {"issue": {"code": "invalid_flag", "line": line, "slot": "predictions"}}
        exported[item] = flag
        if flag == "0":
            failed.append({"id": item, "line": line})
    result.update(parsed=facts["coveredCount"] - len(failed), failed=failed)
    for n, line in enumerate(StringIO(files["log"].decode("utf-8-sig"), newline=""), 1):
        line = line.strip()
        count = re.fullmatch(r"已写入 (\d{1,6}) 条(?:，(?:(\d{1,6}) 条主答案可解析|保留解析失败记录))?", line)
        if not count:
            # Keep scanning for a count conflict, which takes precedence over individual rows.
            if result["logMismatch"] is None:
                result["logMismatch"] = item_mismatch(n, line, exported)
            continue
        parsed = int(count[2]) if count[2] else None
        if int(count[1]) != result["covered"] or (parsed is not None and parsed != result["parsed"]):
            result["logMismatch"] = {"line": n, "covered": int(count[1]), "parsed": parsed}
            break
    return result


def item_mismatch(number: int, line: str, exported: dict[str, str]) -> dict | None:
    """Recognize only complete event lines in the synthetic short-answer logs."""
    skipped = re.fullmatch(r"(Q[0-9]{2,3}) skipped: \S.*", line)
    if skipped and skipped[1] in exported:
        return {"line": number, "id": skipped[1], "kind": "skipped"}
    written = re.fullmatch(r"(Q[0-9]{2,3}) written", line)
    if written and written[1] not in exported:
        return {"line": number, "id": written[1], "kind": "written"}
    failures = re.fullmatch(r"(Q[0-9]{2,3}(?:、Q[0-9]{2,3})*) 的主答案未能解析", line)
    if failures:
        for item in failures[1].split("、"):
            if exported.get(item) != "0":
                return {"line": number, "id": item, "kind": "flag"}
    return None


def compare(previous, files, command):
    revised = {"predictions": command.predictions.encode(), "log": command.log.encode()}
    try:
        facts = check_coverage("", files["expected"], "", revised["predictions"])
    except InvalidCSV:
        raise Failure("invalid_request") from None
    result = parse_result(facts, revised)
    if not facts["passed"] or result["issue"]:
        raise Failure("invalid_request")
    if all(revised[key] == files[key] for key in revised):
        raise Failure("task_conflict")
    comparable = not previous["issue"] and not previous["duplicates"] and not previous["extra"]
    old = {k: v for _, k, v in flags(files["predictions"])} if comparable else {}
    new = {k: v for _, k, v in flags(revised["predictions"])}
    return {
        "digest": command.fingerprint, "previousTaskId": command.taskId,
        "fromParsed": previous["parsed"], "toParsed": result["parsed"],
        "added": [k for k in new if k not in old] if comparable else None,
        "changed": [k for k in new if k in old and old[k] != new[k]] if comparable else None,
        "logChanged": revised["log"] != files["log"], "logMismatch": result["logMismatch"],
    }


def latest(checks):
    by_position = {c["position"]: c for c in checks}  # ordered by version
    return [by_position[i] for i in sorted(by_position)]


def summarize(checks: list[dict], minimum: int) -> dict | None:
    active = latest(checks)
    if not active or any(
        not c["reportId"] or not c["result"] or c["result"]["parsed"] is None or c["result"]["missing"]
        for c in active
    ):
        return None
    below = [c["position"] for c in active if c["result"]["parsed"] < minimum]
    conflicts = [c["position"] for c in active if c["result"]["logMismatch"]]
    return {
        "parsed": sum(c["result"]["parsed"] for c in active),
        "below": below, "conflicts": conflicts, "meetsMinimum": not below,
    }
