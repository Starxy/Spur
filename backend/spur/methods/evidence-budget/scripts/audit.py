"""Coverage of two five-sentence selections under the same per-paper criteria."""

import csv
import hashlib
import io
import json
import re
from pathlib import Path


def read(name, columns, hashes):
    paths = [f for f in Path("inputs").iterdir() if re.sub(r"^[0-9a-f]{32}_", "", f.name) == name]
    if len(paths) != 1:
        raise ValueError(f"{name} 需要一个已授权版本，实有 {len(paths)} 个")
    raw = paths[0].read_bytes()
    hashes[name] = hashlib.sha256(raw).hexdigest()
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if next(rows, []) != ["paper_id", *columns]:
        raise ValueError(f"{name} 请按判据核对表头")
    result = {}
    for line, row in enumerate(rows, 2):
        if len(row) != len(columns) + 1 or not row[0].strip() or row[0] in result:
            raise ValueError(f"{name} 第 {line} 行列数不符、篇号为空或重复")
        key, *ids = row
        if key != key.strip() or any(
            not re.fullmatch(r"S[1-9][0-9]*", token)
            for role, token in zip(columns, ids, strict=True)
            if role != "confirmation" or token
        ):
            raise ValueError(f"{name} 第 {line} 行需要原样篇号和有效句号编号")
        if "s1" in columns and len(set(ids)) != len(ids):
            raise ValueError(f"{name} 第 {line} 行选句重复")
        result[key] = ids
    if not result:
        raise ValueError(f"{name} 没有样本")
    return result


def compare(pairs):
    groups = {"gained": [], "lost": [], "both": [], "neither": []}
    for key, (before, after) in pairs.items():
        bucket = ("both" if before else "gained") if after else ("lost" if before else "neither")
        groups[bucket].append(key)
    return {
        "denominator": len(pairs),
        "baseline": len(groups["lost"]) + len(groups["both"]),
        "revision": len(groups["gained"]) + len(groups["both"]),
        **groups,
    }


def main():
    hashes = {}
    truth = read("标注判据.csv", ["definition", "observation", "boundary", "confirmation"], hashes)
    columns = ["s1", "s2", "s3", "s4", "s5"]
    first, second = [read(f, columns, hashes) for f in ("邻近五句.csv", "回引五句.csv")]
    if not truth.keys() == first.keys() == second.keys():
        raise ValueError("三表篇号集合不一致，请检查缺行或多余篇号")
    local, verified, missing = {}, {}, {}
    for key, (*required, check) in truth.items():
        choices = (first[key], second[key])
        local[key] = [set(required) <= set(values) for values in choices]
        if check:
            verified[key] = [
                ok and check in values for ok, values in zip(local[key], choices, strict=True)
            ]
        expected = set(required + ([check] if check else []))
        missing[key] = [sorted(expected - set(values)) for values in choices]
    scores = {"local": compare(local), "verified": compare(verified)}
    output = Path("outputs")
    output.mkdir(exist_ok=True)
    (output / "evidence-audit.json").write_text(
        json.dumps({**scores, "sha256": hashes, "missing": missing}, indent=2, ensure_ascii=False),
        encoding="utf-8",
        newline="\n",
    )
    print(json.dumps(scores, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, csv.Error) as exc:
        raise SystemExit(f"无法复算。{exc}") from None
