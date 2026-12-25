"""从已经验收的来源清单编译补查方案。输入可以是外部角色提交的有限结构提案。
只允许使用既有的两批汇总和本地固定运算；不解释任何可执行代码。
"""

from collections import Counter
from fractions import Fraction
from itertools import combinations


def names_of(state):
    return sorted(state["done"]["slices"]["report"])


def applicable(state):
    if state["flags"].get("mix_ok") is not False:
        return False
    a = names_of(state)
    b = state["done"]["external"]["report"]["counts"]
    return 2 <= len(a) <= 5 and set(a) == set(b) and state["done"]["mix"]["report"]["residual"] < 0


def auto_bids(labels):
    """角色请求一个来源或全部来源。输入中没有固定的具体来源名。"""
    return (
        [{"tool": "any_drop", "groups": list(labels), "proposer": "资料助手"}]
        + [{"tool": "drop_pattern", "groups": [x], "proposer": "局部核查员"} for x in labels]
        + [{"tool": "drop_pattern", "groups": list(labels), "proposer": "反方研究员"}]
    )


def competition(state, bids=None):
    """在显式假想集内，最大化最坏情况下能区分的解释数。不把分数当作科学置信度。"""
    if not applicable(state):
        return []
    names = names_of(state)
    worlds = [list(x) for n in range(1, len(names) + 1) for x in combinations(names, n)]
    menu = []
    if bids is None:
        bids = auto_bids(names)
    if type(bids) is not list or not 0 < len(bids) <= 20:
        raise ValueError("补查提案数量异常")
    seen = set()
    for v in bids:
        if type(v) is not dict or set(v) != {"tool", "groups", "proposer"}:
            raise ValueError("提案只允许工具、来源和提出者")
        tool = v["tool"]
        groups = v["groups"]
        if tool not in ("any_drop", "drop_pattern"):
            raise ValueError("未登记的补查工具")
        if type(v["proposer"]) is not str or not 0 < len(v["proposer"].strip()) <= 50:
            raise ValueError("缺少提案角色")
        if (
            type(groups) is not list
            or not groups
            or any(g not in names for g in groups)
            or len(set(groups)) != len(groups)
        ):
            raise ValueError("提案引用未验收来源或重复来源")
        groups = sorted(groups)
        if (tool, tuple(groups)) in seen:
            continue
        seen.add((tool, tuple(groups)))
        # 每种假想下会看到哪些标志。最坏的观察会留下最大的一组假想。
        signatures = [tuple(int(g in w) for g in groups) for w in worlds]
        if tool == "any_drop":
            signatures = [(int(any(x)),) for x in signatures]
        largest = max(Counter(signatures).values())
        gain = len(worlds) - largest
        title = (
            ("只问是否有来源下降" if tool == "any_drop" else "逐项查哪些来源下降")
            + "（"
            + "、".join(groups)
            + "）"
        )
        menu.append(
            {
                "title": title,
                "tool": tool,
                "groups": groups,
                "proposer": v["proposer"],
                "worlds": worlds,
                "partition": signatures,
                "possibilities": len(worlds),
                "worst_kept": largest,
                "gain": gain,
                "cost": 1,
            }
        )
    menu.sort(key=lambda a: (-a["gain"], a["cost"], len(a["groups"]), a["title"]))
    return menu


def perform(packet, second=False):
    """首次路径读取验收过的分层差值；复核路径从约定的逐行键自己重算。"""
    bid = packet["winner"]
    g = bid["groups"]
    if bid["gain"] == 0:
        raise ValueError("所有解释下观察相同")
    if second:

        def d(rows, k):
            part = [r for r in rows if r["origin"] == k]

            def error(r, t):
                return abs(Fraction(str(r[t])) - Fraction(str(r["observed"])))

            return round(
                float(sum(error(r, "simple") - error(r, "full") for r in part) / len(part)), 6
            )

        delta = {k: round(d(packet["outside"], k) - d(packet["local"], k), 6) for k in g}
    else:

        def d1(k):
            rows = [r for r in packet["outside"] if r["origin"] == k]
            return round(
                sum(abs(r["simple"] - r["observed"]) - abs(r["full"] - r["observed"]) for r in rows)
                / len(rows),
                6,
            )

        delta = {k: round(d1(k) - packet["a"][k]["delta"]["simple"], 6) for k in g}
    seen = tuple(int(delta[k] < -packet["tolerance"]) for k in g)
    if bid["tool"] == "any_drop":
        seen = (int(any(seen)),)
    remain = [w for w, sg in zip(bid["worlds"], bid["partition"]) if tuple(sg) == seen]
    # 只提交所选问题的回答，不能擅自把其他材料写成验证结论。
    return {
        "selected": bid["title"],
        "shapes": remain,
        "detail": delta if bid["tool"] == "drop_pattern" else {},
        "bits": list(seen),
        "index_before": bid["possibilities"],
        "worst_kept": bid["worst_kept"],
    }
