"""离线、只读的白名单检查。结果均用于演示调度，不作显著性或因果推断。"""

from collections import Counter, defaultdict
from fractions import Fraction
from math import fsum, isfinite
from statistics import mean


def label(x):
    return type(x) is str and bool(x.strip()) and x == x.strip() and len(x) <= 80


def valid_number(x):
    return type(x) in (int, float) and abs(x) <= 100000 and isfinite(x)


def check_rows(rows, excluded, keys=(), cols=("observed", "weak", "simple", "full")):
    """本例假定一个对象对应一行。真实多行数据不可静默去重。"""
    flaws = []
    if not isinstance(rows, list) or not rows:
        return ["尚无可读取的记录"]
    if not isinstance(excluded, list) or not excluded or not all(label(i) for i in excluded):
        return ["缺少有效的禁重对象清单"]
    if len(set(excluded)) != len(excluded):
        flaws.append("禁重清单自身有重复")
    used = set(excluded)
    rowset = set(keys)
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            flaws.append(f"第 {i} 行记录格式错误")
            continue
        for field in ("key", "unit", "origin"):
            if not label(r.get(field)):
                flaws.append(f"第 {i} 行缺少有效 {field}")
        for field in cols:
            if not valid_number(r.get(field)):
                flaws.append(f"第 {i} 行缺少有效数值 {field}")
        if label(r.get("unit")):
            if r["unit"] in used:
                flaws.append(f"第 {i} 行对象在批内或与既有批次重叠")
            used.add(r["unit"])
        if label(r.get("key")):
            if r["key"] in rowset:
                flaws.append(f"第 {i} 行行键重复")
            rowset.add(r["key"])
    return list(dict.fromkeys(flaws))


def audit_input(data, action):
    d = data["declarations"]
    if action == "review_scope":
        issues = check_rows(data["local"], data["train_units"])
        if d.get("fixed_before_scores") is not True:
            issues.append("比较规则未在读分数前冻结")
        if d.get("same_predictions_task") is not True:
            issues.append("无法确认同一预测任务")
    elif action == "control":
        issues = check_rows(
            data["local"], data["train_units"], cols=("observed", "neutral", "full")
        )
        if d.get("matched_information") is not True or d.get("matched_complexity") is not True:
            issues.append("尚未确认两方法的信息和容量条件匹配")
    elif action == "external":
        internal = data["local"]
        issues = check_rows(
            data["outside"],
            data["train_units"] + [r["unit"] for r in internal],
            [r["key"] for r in internal],
            ("observed", "simple", "full"),
        )
        if d.get("external_not_used_for_selection") is not True:
            issues.append("外部批已参与选型或用途不明")
    else:
        issues = []
    return issues


def metric(rows, fields=("weak", "simple", "full")):
    """执行端，整行配对，先得到绝对误差再汇总。"""
    n = len(rows)
    errors = {k: [abs(r["observed"] - r[k]) for r in rows] for k in fields}
    values = {k: round(fsum(errors[k]) / n, 6) for k in fields}
    delta = {
        k: round(fsum(a - b for a, b in zip(errors[k], errors["full"])) / n, 6)
        for k in fields
        if k != "full"
    }
    votes = {}
    for k in delta:
        a = errors[k]
        b = errors["full"]
        votes[k] = [
            sum(u > v for u, v in zip(a, b)),
            sum(u == v for u, v in zip(a, b)),
            sum(u < v for u, v in zip(a, b)),
        ]
    return {"n": n, "mae": values, "delta": delta, "wins_ties_losses": votes}


def recount(rows, fields):
    """从头复核。按键重排并改用有理数运算，不读取执行端的中间量。"""

    def q(x):
        return Fraction(str(x))

    record = {r["key"]: r for r in rows}
    if len(record) != len(rows) or not record:
        raise ValueError("复核行键不完整")
    totals = Counter()
    counts = defaultdict(lambda: [0, 0, 0])
    for key in sorted(record):
        r = record[key]
        ref = abs(q(r["full"]) - q(r["observed"]))
        for k in fields:
            v = abs(q(r[k]) - q(r["observed"]))
            totals[k] += v
            if k != "full":
                counts[k][0 if v > ref else (1 if v == ref else 2)] += 1
    n = len(record)
    return {
        "n": n,
        "mae": {k: round(float(v / n), 6) for k, v in totals.items()},
        "delta": {
            k: round(float((v - totals["full"]) / n), 6) for k, v in totals.items() if k != "full"
        },
        "wins_ties_losses": dict(counts),
    }


def divided(rows, fn=metric):
    return {
        k: fn([r for r in rows if r["origin"] == k], ("simple", "full"))
        for k in sorted({r["origin"] for r in rows})
    }


def by_action(data, action, second=False):
    engine = recount if second else metric
    local = data["local"]
    if action == "compare":
        return engine(local, ("weak", "simple", "full"))
    if action == "control":
        return engine(local, ("neutral", "full"))
    if action == "slices":
        return divided(local, engine)
    if action == "external":
        return {
            "overall": engine(data["outside"], ("simple", "full")),
            "counts": dict(Counter(r["origin"] for r in data["outside"])),
        }
    if action == "mix":
        rows = data["outside"]
        observed = engine(rows, ("simple", "full"))["delta"]["simple"]
        outside = Counter(row["origin"] for row in rows)
        have = {r["origin"] for r in local}
        extra = sorted(set(outside) - have)
        if extra:
            return {"unseen": extra}
        if not second:
            d = divided(local)
            expected = round(
                fsum(v * d[k]["delta"]["simple"] for k, v in outside.items()) / len(rows), 6
            )
        else:
            # 第二条实现直接使用批 X 的逐对象差异，按批 Y 的每个来源读回。
            v = defaultdict(list)
            for r in local:
                y = Fraction(str(r["observed"]))
                v[r["origin"]].append(
                    abs(Fraction(str(r["simple"])) - y) - abs(Fraction(str(r["full"])) - y)
                )
            expected = round(float(mean([mean(v[r["origin"]]) for r in rows])), 6)
        return {
            "weights": dict(outside),
            "expected": expected,
            "observed": observed,
            "residual": round(observed - expected, 6),
        }
    raise ValueError("未登记的复算类型")


def equivalent(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(equivalent(a[k], b[k]) for k in a)
    if type(a) is float and type(b) is float:
        return abs(a - b) <= 0.0000021
    return type(a) is type(b) and a == b
