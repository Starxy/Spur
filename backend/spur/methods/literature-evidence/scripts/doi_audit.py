"""Group local CSL JSON and RIS records by explicit DOI. No web requests."""

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path


def clean(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def normalize(value):
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", clean(value), flags=re.I)
    return doi.casefold() if re.fullmatch(r"10\.[0-9]{4,9}/\S+", doi) else ""


def ris_records(text):
    current = None
    for line, raw in enumerate(text.splitlines(), 1):
        if not raw.strip():
            continue
        field = re.match(r"^([A-Z0-9]{2})  -\s?(.*)$", raw)
        if field:
            key, value = field.groups()
            if key == "TY":
                if current is not None:
                    raise ValueError("重复的 TY")
                current = {"line": line}
            if current is None:
                raise ValueError("缺少 TY")
            if key == "ER":
                yield {
                    "title": current.get("TI") or current.get("T1"),
                    "abstract": current.get("AB") or current.get("N2"),
                    "DOI": current.get("DO"),
                    "line": current["line"],
                }
                current = None
            else:
                current[key] = value
        elif current is not None and raw[0].isspace():
            current[key] += " " + raw.strip()
        else:
            raise ValueError(f"第 {line} 行格式不符")
    if current is not None:
        raise ValueError("缺少 ER")


def records(path, data):
    if path.suffix.lower() == ".ris":
        items = list(ris_records(data))
    else:
        items = json.loads(data)
        if isinstance(items, dict):
            items = items.get("items")
    if (
        not isinstance(items, list)
        or not items
        or any(
            not isinstance(r, dict) or not (r.keys() & {"title", "DOI", "doi", "abstract"})
            for r in items
        )
    ):
        raise ValueError("未找到支持的题录列表")
    return items


def audit():
    groups = defaultdict(list)
    missing, skipped, warnings, sources = [], [], [], []
    for path in sorted(Path("inputs").iterdir()):
        if path.suffix.lower() not in {".json", ".ris"}:
            skipped.append({"file": path.name, "reason": "本脚本只统计 CSL JSON 和 RIS"})
            continue
        data = path.read_bytes()
        try:
            items = records(path, data.decode("utf-8-sig"))
        except (ValueError, RecursionError) as error:
            skipped.append({"file": path.name, "reason": str(error)})
            continue
        sources.append(
            {"file": path.name, "sha256": hashlib.sha256(data).hexdigest(), "records": len(items)}
        )
        for index, row in enumerate(items, 1):
            doi = normalize(row.get("DOI") or row.get("doi"))
            summary = clean(row.get("abstract"))
            ref = {
                "file": path.name,
                "record": index,
                "title": clean(row.get("title"))[:300],
                "abstract_sha256": hashlib.sha256(summary.encode()).hexdigest() if summary else None,
            }
            if path.suffix.lower() == ".ris":
                ref["line"] = row["line"]
            if not doi:
                missing.append(ref)
            else:
                groups[doi].append(ref)
    for doi, refs in groups.items():
        if (
            len({r["title"].casefold() for r in refs}) > 1
            or len({r["abstract_sha256"] for r in refs}) > 1
        ):
            warnings.append({"doi": doi, "reason": "题名或摘要存在版本差异，请回到原件核对"})
    summary = {
        "records": sum(s["records"] for s in sources),
        "unique_dois": len(groups),
        "with_abstract": sum(any(r["abstract_sha256"] for r in refs) for refs in groups.values()),
        "without_identifiable_doi": len(missing),
        "skipped_files": len(skipped),
        "scope": "只统计题录与摘要覆盖，未核实样本独立性和研究结论。",
    }
    return {
        "summary": summary,
        "groups": groups,
        "sources": sources,
        "missing_doi": missing,
        "skipped": skipped,
        "warnings": warnings,
    }


if __name__ == "__main__":
    report = audit()
    Path("outputs/doi-audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
    )
    print(json.dumps(report["summary"], ensure_ascii=False))
