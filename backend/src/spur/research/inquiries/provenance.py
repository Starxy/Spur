"""Derive evidence properties from the executed tool and its inputs, never from a model assertion."""

from spur.research.inquiries.grounding import code_checks


def coverage(docs, seen):
    """Durable, actor-local coverage. A search miss or truncated row is not a complete read."""
    lines = {source: set() for source in docs}
    bases = {source: [] for source in docs}
    for ref, obs in seen.items():
        query = obs.get("originalQuery", obs["query"])
        if obs.get("error") or query["tool"] not in ("read", "search", "retrieve"):
            continue
        for row in obs["rows"]:
            source, line = row["source"], row["line"]
            if source in lines and not row.get("truncated") and line not in lines[source]:
                lines[source].add(line)
                if not bases[source] or bases[source][-1] != ref:
                    bases[source].append(ref)
    return {source: {"readLines": len(lines[source]), "complete": len(lines[source]) == len(doc.lines),
                     "evidence": bases[source]} for source, doc in docs.items()}


def classify(obs, seen, docs):
    query = obs["query"]
    name = query["tool"]
    parents = []
    if obs.get("error"):
        kind = "error"
    elif name == "read_skill":
        kind = "guidance"
    elif name == "recall":
        original = seen[query["evidence"]]
        return {**original.get("provenance", {"kind": "unclassified"}), "parents": [original["id"]]}
    elif name in ("annotate", "relations"):
        kind = "annotation"
        parents = [row["basis"] for row in obs["rows"]]
    elif name == "paths":
        kind = "conditional"
        parents = [k for k, item in seen.items()
                   if item.get("originalQuery", item["query"])["tool"] == "relations" and item.get("rows")]
    elif name in ("python", "analysis_job"):
        # Access is diagnostic, not proof of how a result was computed. Old
        # receipts lack this field, so retain their possible dependencies.
        access = obs["facts"].get("access")
        used = access["files"] if access is not None else obs.get("workspaceInputs", ())
        inputs = {path.split("/", 1)[0] for path in used}
        parents = [k for k, item in seen.items() if item["query"].get("evidence", k) in inputs and item.get("outputs")]
        kinds = {seen[k].get("provenance", {}).get("kind") for k in parents}
        if code_checks([obs], docs) or "record_bound" in kinds:
            kind = "record_bound"
        elif access is not None and not (access["sources"] or access["files"]):
            kind = "unlinked"
        elif kinds.intersection({"annotation", "conditional", "derived", "unlinked"}):
            kind = "derived"
        else:
            kind = "exploratory"
    elif name in ("read", "search", "retrieve", "paper", "literature"):
        kind = "source"
        if obs["facts"].get("basis"):
            parents.append(obs["facts"]["basis"])
    elif name == "inspect":
        kind = "profile"
    elif name in ("diff", "align"):
        kind = "measurement"
    elif name == "test_rule":
        kind = "tested" if obs["facts"]["distinct"] > 1 and not obs["facts"].get("missingReads") else "inconclusive"
    elif name == "sql":
        kind = "exploratory" if obs["facts"].get("tables") else "unlinked"
    else:
        kind = "extension"
    return {"kind": kind, "parents": list(dict.fromkeys(parents))}


def grounding_view(obs):
    """Do not let model-authored labels or literal assignments substantiate a new measured number."""
    kind = obs.get("provenance", {}).get("kind")
    if kind in ("record_bound", "derived", "unlinked", "inconclusive"):
        return {**obs, "facts": {}, "rows": []}
    if kind == "annotation":
        return {**obs, "rows": [{key: row[key] for key in ("source", "line", "quote")} for row in obs["rows"]]}
    if obs.get("originalQuery", obs["query"])["tool"] == "sql" and obs["facts"].get("sets"):
        return {**obs, "rows": [row for row in obs["rows"] if row.get("tables")]}
    return obs


def index(seen, *, receipts=False):
    """Compact, durable facts that survive history trimming. Never index another member's private work."""
    result = {}
    profiled = set()
    column_budget = 1200
    for ref, obs in seen.items():
        query = obs.get("originalQuery", obs["query"])
        kind = obs.get("provenance", {}).get("kind", "unclassified")
        if kind == "guidance" or obs.get("error"):
            continue
        entry = {"kind": kind, "tool": query["tool"], "sources": obs["sources"]}
        if receipts:
            entry["state"] = "succeeded"
            if obs["query"]["tool"] == "recall":
                entry["reusedFrom"] = obs["query"]["evidence"]
        if access := obs["facts"].get("access"):
            entry["readSources"] = access["sources"]
        counts = []
        for item in obs["facts"].get("distribution", []):
            key = item["source"], item["column"]
            if key not in profiled and len(profiled) < 12:
                counts.append(item)
                profiled.add(key)
        if counts:
            entry["distribution"] = counts
        if obs["facts"].get("comparisons") and kind not in ("unlinked", "derived", "record_bound"):
            entry["comparisons"] = obs["facts"]["comparisons"]
        if query["tool"] == "align":
            entry["scope"] = {k: query[k] for k in ("left", "right", "key", "column")}
            entry["counts"] = obs["facts"].get("counts", {})
        if query["tool"] == "sql" and column_budget > 0:
            # Distinguish projections over the same files without supplying
            # more values or guessing which result supports a claim.
            sets = obs["rows"] if obs["facts"].get("sets") else [obs["facts"]]
            columns = [s["columns"] for s in sets if s.get("tables") and s.get("columns")]
            size = sum(len(name) + 3 for group in columns for name in group)
            if columns and size <= min(260, column_budget):
                entry["resultColumns"] = columns
                column_budget -= size
        if query["tool"] == "test_rule":
            facts = obs["facts"]
            if receipts:
                entry["checks"] = [
                    {"operation": name, "tested": facts["tested"], "changed": facts[name]}
                    for name in ("renamed", "reordered", "rotated", "repeated") if name in facts
                ]
                entry.update({k: facts[k] for k in ("distinct", "missingReads") if k in facts})
            else:
                entry["checks"] = {k: facts[k] for k in (
                    "tested", "renamed", "reordered", "rotated", "repeated", "distinct", "missingReads"
                ) if k in facts}
        if parents := obs.get("provenance", {}).get("parents"):
            entry["parents"] = parents[:6]
        result[ref] = entry
    return result
