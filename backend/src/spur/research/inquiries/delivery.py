"""Machine-checkable outputs. Presence, scientific validity and generalization are distinct."""

import csv
import io
from typing import Annotated, Literal

from pydantic import Field

from spur.research.toolbox import CATALOG

Deliverables = Annotated[list[Literal["table", "plot", "checked_rule"]], Field(max_length=3)]
LABELS = {"table": "可下载的数据表格", "plot": "分析图", "checked_rule": "经换号和换序检验的逐条规则"}


def producers(order, missing, delegates=None):
    """Granted capabilities, not a prescription to run any particular tool."""
    return {
        product: {profile["name"]: tools for key, profile in order["roster"].items()
                  if (key == "lead" or delegates is None or profile["name"] in delegates)
                  and (tools := [name for name in order["scopes"][key] if product in CATALOG[name].produces])}
        for product in missing
    }


def table_shape(name, text):
    suffix = name.lower().rsplit(".", 1)[-1]
    if suffix not in ("csv", "tsv"):
        return None
    reader = csv.reader(io.StringIO(text), delimiter="\t" if suffix == "tsv" else ",", strict=True)
    try:
        columns = next(reader, [])
        if not columns or not all(key.strip() for key in columns) or len(set(columns)) != len(columns):
            return None
        count = 0
        for row in reader:
            if len(row) != len(columns):
                return None
            count += 1
        return (count, columns) if count else None
    except csv.Error:
        return None


def artifacts(seen, *, include_columns=False):
    room = 1200
    for ref, obs in seen.items():
        if obs.get("error") or obs["query"]["tool"] == "recall":
            continue
        kind = obs.get("provenance", {}).get("kind", "unclassified")
        item = {"evidence": ref, "kind": kind}
        for name, text in obs.get("outputs", {}).items():
            if shape := table_shape(name, text):
                rows, columns = shape
                table = {**item, "type": "table", "file": name, "rows": rows}
                size = sum(len(key) + 3 for key in columns)
                if include_columns and size <= min(320, room):
                    table["columns"] = columns
                    room -= size
                yield table
        if obs.get("image"):
            yield {**item, "type": "plot"}
        if kind == "tested" and obs["query"]["tool"] == "test_rule":
            yield {**item, "type": "checked_rule", "rows": obs["facts"]["tested"]}


def for_sequence(order, sequence, seen):
    return status(order, (step.answer for step in sequence[:-1]), seen)


def comparable_columns(products, seen):
    """Align complete saved tables only. Use the explicit key for a rule's line-by-line export."""
    for item in products:
        if item["type"] != "table" or not 2 <= item["rows"] <= 256 or not item.get("columns"):
            continue
        ref, name = item["evidence"], item["file"]
        obs = seen[ref]
        rows = csv.reader(io.StringIO(obs["outputs"][name]), delimiter="\t" if name.lower().endswith(".tsv") else ",")
        headers = next(rows)
        rule = obs["query"]["tool"] == "test_rule"
        # The rule exporter writes source, line, original key, then output.
        key = obs["query"]["key"] if rule else headers[0]
        fields = list(zip(*rows, strict=True))
        ids = fields[-2] if rule else fields[0]
        if not all(v.strip() and len(v) <= 96 for v in ids) or len(set(ids)) != len(ids):
            continue
        for col in ([-1] if rule else range(1, len(headers))):
            labels = fields[col]
            if not 2 <= len(set(labels)) <= 16 or not all(v.strip() and len(v) <= 96 for v in labels):
                continue
            typed = rule and all(type(row["value"]) is bool for row in obs["rows"])
            yield (key, frozenset(ids)), (ref, name, headers[col], rule, typed, dict(zip(ids, labels, strict=True)))


def differences(products, seen):
    """Report a difference, never decide which of two analyses is right."""
    if len({p["evidence"] for p in products if p["type"] == "table"}) < 2:
        return []
    first, issues = {}, []
    for signature, entry in comparable_columns(products, seen):
        ref, name, column, rule, typed, values = entry
        earlier = first.setdefault(signature, {})
        for old, file, other, was_rule, was_typed, previous in earlier.values():
            if old == ref or not (rule or was_rule or column == other):
                continue
            # The exporter renders booleans as 是/否. Compare against the
            # original type only when one side actually returned booleans.
            aliases = {"True": "是", "False": "否"} if typed or was_typed else {}

            def normal(value):
                return aliases.get(value, value)

            if set(map(normal, previous.values())) != set(map(normal, values.values())):
                continue
            keys = sorted(k for k in values if normal(previous[k]) != normal(values[k]))
            if not keys:
                continue
            issues.append({"key": signature[0], "refs": [old, ref], "files": [file, name],
                           "columns": [other, column], "count": len(keys), "examples": [
                               {"id": k, "values": [previous[k], values[k]]} for k in keys[:4]]})
            if len(issues) == 3:
                return issues
        earlier.setdefault((column, frozenset(values.values())), entry)
    return issues


def status(order, answers, seen):
    requested = list(dict.fromkeys(order.get("deliverables", [])))
    planned = []
    for answer in answers:
        if answer and "deliverables" in answer:
            planned = list(dict.fromkeys(answer["deliverables"]))
    products = list(artifacts(seen, include_columns="criteria" in order))
    available = {p["type"] for p in products}
    missing = [t for t in requested if t not in available]
    unproduced = [t for t in planned if t not in available and t not in requested]
    result = {"requested": requested, "planned": planned, "artifacts": products,
              "missing": missing, "unproduced": unproduced}
    if "criteria" in order and (issues := differences(products, seen)):
        result["differences"] = issues
    return result
