"""Catch unsupported numeric tokens and flag unqualified causal wording for revision.

This is a scope check, not a proof that a verbal interpretation is correct.
"""

import json
import re
from decimal import Decimal

from spur.research.inquiries.tools import number

TOKEN = re.compile(r"(?<![A-Za-z0-9_])(?:[A-Za-z]+[0-9]+[A-Za-z0-9_]*|[0-9]+(?:\.[0-9]+)?)(?![A-Za-z0-9_])")
PERCENT = re.compile(r"(?<![A-Za-z0-9_])([+-]?[0-9]+(?:\.[0-9]+)?)\s*[%％]")
FEEDBACK = {
    "unsupported number": "刚才写到了依据中没有的数字或编号。请只用已查结果中的数值，不自行换算或补充举例。",
    "unverified percent": "刚才给出的百分数没有计算依据。人数、均值、合计不能当作百分比。缺少计算时应先追加查询，不能心算。",
    "causal claim": "删去解释原因的整句。只写测量结果和局限，用户会看到选中的原文。不要用‘因’‘导致’‘造成’。",
    "unread source": "准备查阅的材料有内容。请描述已查明的事实和要核对的问题，不预判尚未查阅的材料。",
    "missing input": "你指出必需的数据缺失，无法给出完整结果。请用 needs_input 交回已查明的事实，在 next 指明请研究者补齐的内容。",
}


class UnsupportedClaim(ValueError):
    pass


def supported(token, available):
    if token in available:
        return True
    value = number(token)
    if value is None:
        return False
    places = max(0, -value.as_tuple().exponent)
    return any((v := number(candidate)) is not None and abs(v - value) <= Decimal("0.5").scaleb(-places)
               for candidate in available)


def verify_claim(statement, evidence, question, destination=None):
    # Only the question (e.g. a target), observed values and row references
    # can ground a numeric claim. Never trust a previous model's arithmetic.
    raw = json.dumps([question, *[{"facts": e["facts"], "rows": e["rows"]} for e in evidence]],
                     ensure_ascii=False)
    available = set(TOKEN.findall(raw))
    if destination:
        available.add(destination)
        if re.search(re.escape(destination) + r"\s*(?:是空的|为空|无内容|缺失|不存在)", statement):
            raise UnsupportedClaim("unread source")
    percents = set(PERCENT.findall(raw))
    for item in evidence:
        available.update((item["id"], item["query"]["source"]))
        if item["query"].get("tool") == "ratio":
            percents.update(str(r["percent"]) for r in item["rows"] if r["percent"] is not None)
        if re.search("[%％]", item["query"].get("column", "")):
            percents.update(str(r[k]) for r in item["rows"] for k in ("mean", "min", "max") if r.get(k) is not None)
    if any(not supported(t, percents) for t in PERCENT.findall(statement)):
        raise UnsupportedClaim("unverified percent")
    if any(not supported(t, available) for t in set(TOKEN.findall(statement)) - available):
        raise UnsupportedClaim("unsupported number")
    for sentence in re.split("[。！？；\\n]", statement):
        # Explaining why a quantity cannot be calculated is an epistemic
        # limitation, not a causal claim about the observations.
        if re.search("无法|不能|不足以|未能|难以", sentence):
            sentence = re.sub(r"(?:因为?|由于)(?=[^，]{0,16}(?:缺|未提供|未记录|不足|不全))", "", sentence)
        for clause in sentence.split("，"):
            if (re.search("导致|造成|致使|归因于|源于|由于|缘于|(?<![原基动诱成])因(?!果|素|此|而|应)", clause)
                    and not re.search("可能|或许|未必|不能|不足|无法|尚不|未能|不确定|有待|是否|疑似|推测|不清楚|未证实|难以|不明", clause)):
                raise UnsupportedClaim("causal claim")


def verify_outcome(action, summary, next_step):
    # Ask for an explicit decision when the answer itself rules out a
    # requested calculation. Never silently rewrite an agent's chosen action.
    if (action == "answer" and re.search("缺少|缺失|缺乏|未提供|缺数据|需补|补充|因缺|索取", summary + next_step)
            and re.search("(无法|不能|不足以|没法|未能)(直接|据此|准确)?(算出|计算|比较|对比|回答|给出|得出)", summary)):
        raise UnsupportedClaim("missing input")
