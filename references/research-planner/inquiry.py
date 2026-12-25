"""让一个新的反方问题进入计划。这里只使用已经验收的数值和授权内的分组差值。
提案者可以交来未预先列举的方向组合。签名、成本、工具与结果解释由宿主生成。
"""

from collections import Counter
from copy import deepcopy
from fractions import Fraction
from itertools import combinations
from math import gcd

from analysis_tools import metric, recount
from planner import put


def context(s, policy):
    """可供外部角色读取的视图。首次提案不得读取批 Y 的分来源误差。"""
    d = s["done"]
    if "mix" not in d or "slices" not in d or "external" not in d:
        raise ValueError("缺少两批和构成核查")
    if s["flags"].get("mix_ok") is not True or d["mix"]["report"].get("residual") != 0:
        raise ValueError("这里只检查构成核算恰好对上的情况")
    if "inquiry" in s or "Q1" in s["h"]:
        raise ValueError("已受理过一次新问题")
    if s["stopped"] or s["review_freeze"]:
        raise ValueError("委托已停止或复核有争议")
    if not policy["allow_sample_diagnosis"] or any(
        k not in policy["allowed"] or k in s["paused"] for k in ("compute", "transfer")
    ):
        raise ValueError("权限不足，不能提取诊断材料")
    labels = sorted(d["slices"]["report"])
    weights = d["mix"]["report"]["weights"]
    if set(labels) != set(weights) or not 2 <= len(labels) <= 5:
        raise ValueError("需要二至五个两批共有的来源")
    return {
        "parent": "M." + str(s["h"]["M"]["version"]),
        "basis": [d[k]["ref"] for k in ("slices", "external", "mix")],
        "labels": labels,
        "counts": deepcopy(weights),
        "tolerance": policy["tolerance"],
    }


def critic(packet):
    """规则反方按实际权重构造反例。没有读取 Y 的组内变化。"""
    keys = packet["labels"]
    base = {k: 0 for k in keys}
    result = [{"label": "全部不变", "changes": base}]
    for u, v in combinations(keys, 2):
        i, j = packet["counts"][u], packet["counts"][v]
        scale = int(packet["tolerance"]) + 1
        for sign in (-1, 1):
            changes = {
                **base,
                u: sign * scale * (j // gcd(i, j)),
                v: -sign * scale * (i // gcd(i, j)),
            }
            pos, neg = (u, v) if sign == 1 else (v, u)
            result.append({"label": f"{pos}升、{neg}降", "changes": changes})
    return {
        "parent": packet["parent"],
        "basis": packet["basis"],
        "proposer": "反方研究员",
        "tool": "direction",
        "question": "各来源差值都保持稳定，还是有方向相反的变化相互抵消？",
        "hypotheses": result,
    }


def sign(x, tol):
    return 1 if x > tol else -1 if x < -tol else 0


def compile_request(packet, request):
    """从可审计的反例生成候选检查。输入提问和情形名仅作标注，不参与执行。"""
    if type(request) is not dict or set(request) != {
        "parent",
        "basis",
        "proposer",
        "tool",
        "question",
        "hypotheses",
    }:
        raise ValueError("新问题字段不完整或含多余字段")
    if request["parent"] != packet["parent"] or request["basis"] != packet["basis"]:
        raise ValueError("问题版本或所据证据不对应")
    if request["tool"] != "direction":
        raise ValueError("只授权既有两批的差值方向核查")

    def title(v, cap):
        return type(v) is str and 1 <= len(v) <= cap and v.isprintable() and v.strip() == v

    if not title(request["question"], 250) or not title(request["proposer"], 60):
        raise ValueError("请说明问题和提案者")
    hypotheses = request["hypotheses"]
    if type(hypotheses) is not list or not 2 <= len(hypotheses) <= 25:
        raise ValueError("需要二至二十五种可比较的预期")
    keys = packet["labels"]
    seen = set()
    seen_text = set()
    for h in hypotheses:
        if (
            type(h) is not dict
            or set(h) != {"label", "changes"}
            or not title(h["label"], 210)
            or h["label"] in seen_text
        ):
            raise ValueError("情形标注格式错误或重复")
        seen_text.add(h["label"])
        changes = h["changes"]
        if (
            type(changes) is not dict
            or set(changes) != set(keys)
            or not all(type(z) in (float, int) and abs(z) <= 1000000000 for z in changes.values())
        ):
            raise ValueError("反例需要逐一列出已验收来源的有限变化量")
        if sum(packet["counts"][k] * Fraction(str(changes[k])) for k in keys) != 0:
            raise ValueError("该反例不能重现本轮的零余差")
        signs = tuple(sign(changes[k], packet["tolerance"]) for k in keys)
        if signs in seen:
            raise ValueError("已列情形无法通过授权的方向核查区分")
        seen.add(signs)
    if (0,) * len(keys) not in seen:
        raise ValueError("缺失原先的稳定解释")
    menu = []
    for size in range(1, len(keys) + 1):
        for group in combinations(keys, size):
            outcomes = [
                [sign(h["changes"][k], packet["tolerance"]) for k in group] for h in hypotheses
            ]
            worst = max(Counter(tuple(o) for o in outcomes).values())
            menu.append(
                {
                    "groups": list(group),
                    "predicted": outcomes,
                    "worst_kept": worst,
                    "gain": len(hypotheses) - worst,
                    "cost": 1,
                }
            )
    # 同样成本下覆盖更多来源，便于识别偏离全部已列模式的观察。
    menu.sort(key=lambda q: (-q["gain"], q["cost"], -len(q["groups"]), q["groups"]))
    if not menu[0]["gain"]:
        raise ValueError("没有鉴别力")
    return {"request": deepcopy(request), "choices": menu, "tolerance": packet["tolerance"]}


def register(s, p, request):
    packet = context(s, p)
    plan = compile_request(packet, request)
    n = deepcopy(s)
    n["inquiry"] = plan
    key = "Q1"
    put(
        n,
        key,
        "探索性待查",
        "原总体核算恰好吻合。反方提出了能产生相同总差的其他模式。",
        packet["basis"][-1],
        request["question"],
        "来源内部变化",
    )
    n["h"][key]["basis"] = packet["basis"]
    return n, plan


def inspect(packet, second=False):
    query = packet["inquiry"]
    selected = query["choices"][0]
    engine = recount if second else metric

    def score(rows, g):
        return engine([r for r in rows if r["origin"] == g], ("simple", "full"))["delta"]["simple"]

    detail = {
        g: round(score(packet["outside"], g) - score(packet["local"], g), 6)
        for g in selected["groups"]
    }
    signal = [sign(x, query["tolerance"]) for x in detail.values()]
    matches = [i + 1 for i, v in enumerate(selected["predicted"]) if v == signal]
    return {
        "detail": detail,
        "signal": signal,
        "patterns": matches,
        "covered": selected["groups"],
        "offset": 1 in signal and -1 in signal,
        "stable": not any(signal),
    }
