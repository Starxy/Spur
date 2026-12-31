"""Group exact decimal amounts without treating missing observations as zero."""

import csv
import hashlib
import io
import json
import re
from decimal import Decimal, getcontext
from pathlib import Path


def find(name):
    files = [
        p for p in Path("inputs").iterdir() if name in (p.name, re.sub("^[a-f0-9]{32}_", "", p.name))
    ]
    if len(files) != 1:
        raise ValueError(f"需要唯一的输入文件 {name}")
    return files[0]


def summarize(settings):
    getcontext().prec = 72
    table = find(settings["file"])
    keys, value = settings["group"], settings["value"]
    markers = settings.get("missing", [])
    if not isinstance(markers, list) or not all(isinstance(x, str) for x in markers) or "0" in markers:
        raise ValueError("缺失编码须为文本数组，不能把 0 当作缺失")
    missing = set(markers) | {""}
    if (
        table.suffix.lower() not in (".csv", ".tsv")
        or not isinstance(keys, list)
        or not 1 <= len(keys) <= 6
    ):
        raise ValueError("请选择 CSV 或 TSV 和 1 至 6 个分组列")
    raw = table.read_bytes()
    rows = csv.reader(
        io.StringIO(raw.decode("utf-8-sig"), newline=""),
        delimiter="\t" if table.suffix.lower() == ".tsv" else ",",
        strict=True,
    )
    header = next(rows, [])
    columns = [*keys, value]
    if (
        len(header) != len(set(header))
        or len(set(columns)) != len(columns)
        or not set(columns) <= set(header)
    ):
        raise ValueError("列名重复或与配置不匹配")
    indices = [header.index(k) for k in keys]
    amount = header.index(value)
    groups, unassigned, count = {}, [], 0
    for row in rows:
        if not row:
            continue
        line = rows.line_num
        if len(row) != len(header):
            raise ValueError(f"第 {line} 行列数与表头不同")
        count += 1
        group = tuple(row[i].strip() for i in indices)
        if any(k in missing for k in group):
            unassigned.append(line)
            continue
        item = groups.setdefault(
            group, {"group": group, "valid": 0, "missing": [], "invalid": [], "sum": Decimal(0)}
        )
        x = row[amount].strip()
        if x in missing:
            item["missing"].append(line)
        elif not re.fullmatch(r"[+-]?(?:[0-9]{1,30}(?:\.[0-9]{1,20})?|\.[0-9]{1,20})", x):
            item["invalid"].append(line)
        else:
            item["sum"] += Decimal(x)
            item["valid"] += 1
    if not count:
        raise ValueError("没有可汇总的明细行")
    for item in groups.values():
        item["mean"] = str(item["sum"] / item["valid"]) if item["valid"] else None
        item["sum"] = str(item["sum"]) if item["valid"] else None
    return {
        "source": table.name,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "rows": count,
        "columns": columns,
        "unassigned": unassigned,
        "groups": list(groups.values()),
    }


if __name__ == "__main__":
    try:
        out = Path("outputs")
        out.mkdir(exist_ok=True)
        spec = out / "summary.json"
        if not spec.exists():
            spec = find("summary.json")
        result = summarize(json.loads(spec.read_text("utf-8-sig")))
        text = json.dumps(result, ensure_ascii=False, indent=2)
        (out / "summary-result.json").write_text(text, encoding="utf-8", newline="\n")
        print(text[:4000])
    except (OSError, ValueError, TypeError, KeyError, csv.Error, AttributeError) as exc:
        raise SystemExit(f"无法汇总，请核对原表和 summary.json。{exc}") from None
