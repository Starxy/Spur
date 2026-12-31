"""Compare categorical predictions without grading the hypotheses."""

import json
from itertools import combinations
from pathlib import Path

DIRECTIONS = {"升高", "降低", "不变", "未知"}


def compare(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
        raise ValueError("请提供 1 至 200 个比较情境。")
    cases = {}
    names = None
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("每个情境须包含 condition 和 predictions。")
        condition, values = row.get("condition"), row.get("predictions")
        if not isinstance(condition, str) or not condition.strip() or condition.strip() in cases:
            raise ValueError("情境名称缺失或重复。")
        if not isinstance(values, dict) or not 2 <= len(values) <= 8:
            raise ValueError("每个情境需要 2 至 8 个假设。")
        if any(not k.strip() or k != k.strip() for k in values) or (
            names is not None and names != values.keys()
        ):
            raise ValueError("请为各情境填写同一组假设名称。")
        if any(not isinstance(v, str) or v not in DIRECTIONS for v in values.values()):
            raise ValueError("方向应为升高、降低、不变或未知。")
        if names is None:
            names = values.keys()
        cases[condition.strip()] = values
    result = []
    for a, b in combinations(names, 2):
        groups = {"different": [], "same": [], "unknown": []}
        for condition, values in cases.items():
            x, y = values[a], values[b]
            group = "unknown" if "未知" in (x, y) else "same" if x == y else "different"
            groups[group].append(condition)
        result.append({"pair": [a, b], **groups})
    return result


if __name__ == "__main__":
    try:
        source = Path("outputs/predictions.json").read_text(encoding="utf-8-sig")
        print(json.dumps(compare(json.loads(source)), ensure_ascii=False))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"请核对预测表：{exc}") from exc
