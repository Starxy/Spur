"""Find exact shared source identifiers. Absence of overlap is not independence."""

import json
from collections import defaultdict
from pathlib import Path


def label(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("记录、用途和已知来源的标识不能为空。")
    return value.strip()


def audit(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError("请提供 1 至 1000 条来源记录。")
    sources = defaultdict(list)
    uses = {}
    unresolved = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("roots"), list):
            raise ValueError("每条记录需列出原始来源，未知时用空数组。")
        key = label(row.get("id"))
        if key in uses:
            raise ValueError(f"记录标识重复：{key}")
        uses[key] = label(row.get("use"))
        if not row["roots"]:
            unresolved.append(key)
        for root in dict.fromkeys(label(v) for v in row["roots"]):
            sources[root].append(key)
    shared = []
    for root, ids in sources.items():
        if len(ids) > 1:
            shared.append({"root": root, "records": ids, "uses": sorted({uses[i] for i in ids})})
    return {"shared": shared, "unresolved": unresolved}


if __name__ == "__main__":
    try:
        source = Path("outputs/lineage.json").read_text(encoding="utf-8-sig")
        print(json.dumps(audit(json.loads(source)), ensure_ascii=False))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"请核对来源表：{exc}") from exc
