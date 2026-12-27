"""Check a declared list of matching or differing records against cited, observed values."""

import re
from typing import Literal

from spur.research import Model
from spur.research.inquiries import provenance


class ListClaim(Model):
    id: str
    goal: str
    claim: Literal["all_different", "some_different", "all_same", "some_same", "other"]


INSTRUCTIONS = """
lists 为答复列举的记录及所引两表中的逐列核对结果。按答复原意为每个列表给出对应要求编号 goal 和 claim。
all_different 表示列出此列取值不同的全部记录，some_different 只举不同的例子。all_same 和 some_same 用于相同值。
当答复比较的是另一列、经过筛选或变换的值、混合情况或其他含义时用 other。只标注主张的含义，系统另查清单是否正确。"""


def named_keys(text, keys):
    """Only consider explicit lists, never infer the meaning of a number in prose."""
    labels = [k for k in keys if k and len(k) <= 48 and not k.isdecimal()]
    if len(labels) < 2:
        return []
    alternatives = "|".join(map(re.escape, sorted(labels, key=len, reverse=True)))
    pattern = re.compile(r"(?<![A-Za-z0-9_])(?:" + alternatives + r")(?![A-Za-z0-9_])")
    matches = list(pattern.finditer(text))
    if not 2 <= len(matches) <= 48:
        return []
    # A later explanation can name one member again. Never combine separate
    # lists, which may be making opposite claims.
    groups = [[matches[0][0]]]
    for a, b in zip(matches, matches[1:]):
        if not re.fullmatch(r"[、,，/|\s`'“”\"和与及]+", text[a.end():b.start()]):
            groups.append([])
        groups[-1].append(b[0])
    lists = [list(dict.fromkeys(group)) for group in groups if len(set(group)) > 1]
    return lists[0] if len(lists) == 1 else []


def named_sources(text, ids, docs):
    """A broad citation may accompany a comparison that names just two inputs."""
    selected = []
    for key in ids:
        name = docs[key].name
        stem = name.rsplit(".", 1)[0]
        labels = [key, name]
        if len(stem) >= 3 and not stem.isdecimal():
            labels.append(stem)
        if any(re.search(r"(?<![A-Za-z0-9_])" + re.escape(label) + r"(?![A-Za-z0-9_])", text) for label in labels):
            selected.append(key)
    return selected


def audited_lists(proposal, seen, docs):
    checks = []
    for number, finding in enumerate(proposal.get("findings", []), 1):
        observations = {ref: seen[ref] for ref in finding["cites"]}
        covered = provenance.coverage(docs, observations)
        ids = [key for key, info in covered.items() if info["complete"] and docs[key].columns]
        if len(ids) > 2:
            ids = named_sources(finding["result"], ids, docs)
        if len(ids) != 2:
            continue
        left, right = [docs[key] for key in ids]
        if (left.columns != right.columns or not 2 <= len(left.columns) <= 6
                or len(left.rows) != len(right.rows) or not 2 <= len(left.rows) <= 512):
            continue
        a, b = ({row[0]: row for _, row in doc.rows} for doc in (left, right))
        if len(a) != len(left.rows) or a.keys() != b.keys() or "" in a:
            continue
        named = named_keys(finding["result"], a)
        if len(named) < 2:
            continue
        for i, column in enumerate(left.columns[1:], 1):
            if any(not a[k][i].strip() or not b[k][i].strip() for k in a):
                continue
            # Only exact literal cells. Counts are scoped to the supplied pair.
            same = {k for k in a if a[k][i] == b[k][i]}
            item = {"id": f"L{len(checks)+1}", "finding": number, "sources": ids, "column": column, "named": named,
                    "same": [k for k in named if k in same], "different": [k for k in named if k not in same],
                    "sameTotal": len(same), "differentTotal": len(a) - len(same)}
            for kind, group in [("same", same), ("different", a.keys() - same)]:
                item[kind + "Others"] = [k[:48] for k in a if k in group and k not in named][:8]
            checks.append(item)
            if len(checks) == 4:
                return checks
    return checks


def conflict(item, meaning):
    if meaning == "other":
        return None
    group = "same" if meaning.endswith("_same") else "different"
    opposite = "different" if group == "same" else "same"
    issues = []
    if wrong := item[opposite]:
        actual = "相同" if opposite == "same" else "不同"
        issues.append(f"{'、'.join(wrong[:6])} 的取值{actual}，与清单的说法不符")
    if meaning.startswith("all_") and (omitted := item[group + "Others"]):
        issues.append("清单遗漏 " + "、".join(omitted[:6]))
    if issues:
        scope = " / ".join(item["sources"]) + " 的「" + item["column"] + "」"
        return f"核对第 {item['finding']} 项所引 {scope}。{'。'.join(issues)}。请结合原值复核范围。"
    return None
