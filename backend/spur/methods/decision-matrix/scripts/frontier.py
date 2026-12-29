"""Find the nondominated complete candidates after inclusive constraint checks."""

import json
import math
import re
from pathlib import Path


def number(x):
    if type(x) not in (float, int) or not math.isfinite(x):
        raise ValueError("每项指标须为有限数值，未知用 null")
    return x


def frontier(spec):
    rules, options = spec["rules"], spec["options"]
    if (
        not isinstance(rules, dict)
        or not 1 <= len(rules) <= 24
        or not isinstance(options, dict)
        or not 1 <= len(options) <= 500
    ):
        raise ValueError("需要 1 至 24 项指标，1 至 500 个候选")
    for rule in rules.values():
        if set(rule) - {"min", "max", "direction"} or rule["direction"] not in ("minimize", "maximize"):
            raise ValueError("检查 direction、min、max")
        for key in ("min", "max"):
            if key in rule:
                number(rule[key])
        if rule.get("min", -math.inf) > rule.get("max", math.inf):
            raise ValueError("约束冲突")
    skipped, valid = {}, {}
    for name, values in options.items():
        if not isinstance(values, dict) or values.keys() - rules.keys():
            raise ValueError(f"请检查 {name} 的指标名")
        missing, failed, score = [], [], []
        for key, rule in rules.items():
            if values.get(key) is None:
                missing.append(key)
                continue
            value = number(values[key])
            if not rule.get("min", -math.inf) <= value <= rule.get("max", math.inf):
                failed.append(key)
            score.append(value if rule["direction"] == "minimize" else -value)
        if failed or missing:
            skipped[name] = {"conflicts": failed, "missing": missing}
        else:
            valid[name] = score
    dominated = {}
    for name, left in valid.items():
        for other, right in valid.items():
            if left != right and all(x >= y for x, y in zip(left, right, strict=True)):
                dominated[name] = other
                break
    return {
        "frontier": [k for k in valid if k not in dominated],
        "dominated_by": dominated,
        "excluded": skipped,
    }


if __name__ == "__main__":
    try:
        output = Path("outputs")
        output.mkdir(exist_ok=True)
        file = output / "options.json"
        if not file.exists():
            (file,) = [
                p
                for p in Path("inputs").iterdir()
                if re.sub("^[a-f0-9]{32}_", "", p.name) == "options.json"
            ]
        report = frontier(json.loads(file.read_text("utf-8-sig")))
        (output / "frontier.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(report, ensure_ascii=False))
    except (OSError, KeyError, TypeError, ValueError, OverflowError, AttributeError) as exc:
        raise SystemExit(f"检查 options.json。{exc}") from None
