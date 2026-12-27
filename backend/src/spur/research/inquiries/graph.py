"""Candidate statements are model annotations. Only the original passages are observations."""

import csv
import io
from collections import Counter, defaultdict, deque
from typing import Annotated, Literal

from pydantic import Field

from spur.research import Model
from spur.validation import Identifier, Question

Term = Annotated[Question, Field(max_length=64)]


class Edge(Model):
    source: Identifier
    line: int = Field(ge=1)
    excerpt: Annotated[Question, Field(max_length=400)]
    fromNode: Term
    fromState: str = Field(max_length=64)
    toNode: Term
    toState: str = Field(max_length=64)
    relation: Term
    stance: Literal["支持", "否定", "相关", "推测", "证据不足"]
    condition: str = Field(max_length=140)


class Relations(Model):
    tool: Literal["relations"]
    edges: list[Edge] = Field(min_length=1, max_length=12)


class Paths(Model):
    tool: Literal["paths"]
    start: str = Field(max_length=64)
    end: str = Field(max_length=64)
    maxDepth: int = Field(ge=2, le=4)


def table_result(name, columns, facts, rows, omitted=0):
    """Make the cited candidate rows available to other tools without retyping them."""
    def cell(value):
        if isinstance(value, list):
            value = " / ".join(value)
        if isinstance(value, bool):
            return "是" if value else "否"
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(columns.values())
    for row in rows:
        writer.writerow([cell(row.get(k, "")) for k in columns])
    result = {"facts": facts, "rows": rows, "omitted": omitted}
    if rows and len(output.getvalue().encode()) <= 32 * 1024:
        result["outputs"] = {name: output.getvalue()}
    return result


def origin(obs):
    return obs.get("originalQuery", obs["query"])["tool"]


def passages(seen):
    """Complete local lines and open paragraphs actually returned to this actor."""
    refs = {}
    versions = defaultdict(set)
    for item in seen.values():
        kind = origin(item)
        if kind not in ("read", "search", "retrieve", "paper"):
            continue
        for row in item["rows"]:
            if row.get("truncated"):
                continue
            ref = {"basis": item["id"], "quote": row["text"]}
            if kind == "paper":
                source, line = row["pmcid"], row["paragraph"]
                digest = item["facts"]["sha256"]
                versions[source].add(digest)
                ref.update(paragraph=line, sha256=digest)
            else:
                source, line = row["source"], row["line"]
            refs[source, line] = ref
    # One identifier must never silently combine paragraphs from different editions.
    return {k: v for k, v in refs.items() if len(versions.get(k[0], ())) <= 1}


def collect(query, seen):
    refs = passages(seen)
    rows, issues = [], []
    for edge in query["edges"]:
        source, line = edge["source"], edge["line"]
        unit = "段" if source.startswith("PMC") else "行"
        excerpt = edge["excerpt"]
        if (source, line) not in refs:
            issues.append(f"{source} 第 {line} {unit}未完整查阅。请先读取原文，按实际位置标注。")
            continue
        if any(edge[side] not in excerpt for side in ("fromNode", "toNode")):
            issues.append(f"{source} 第 {line} {unit}的引文中找不到两个实体的原称。请使用文中原词，属性单列。")
            continue
        if excerpt not in refs[source, line]["quote"]:
            matches = [i for (key, i), ref in refs.items() if key == source and excerpt in ref["quote"]]
            if len(matches) != 1:
                issues.append(f"{source} 第 {line} {unit}与引文不符，在已读内容中找不到唯一匹配。")
                continue
            line = matches[0]
        row = {**edge, "line": line, **refs[source, line]}
        if edge["line"] != line:
            row["requestedLine"] = edge["line"]
        if edge["stance"] == "支持" and any(term in edge["relation"] for term in ("相关", "关联", "共现")):
            row["warning"] = "标注描述的是相关性，不能作为有向路径的依据。"
        rows.append(row)
    if not rows:
        raise ValueError(issues[0])
    facts = {"stances": dict(Counter(r["stance"] for r in rows)), "kind": "模型候选，需核对原文"}
    if issues:
        facts["rejected"] = issues
    return table_result("候选关系.csv", {
        "source": "材料", "line": "行号或正文段号", "quote": "原文", "basis": "依据", "requestedLine": "修正前位置",
        **({"sha256": "论文版本 SHA-256"} if any(r.get("paragraph") for r in rows) else {}),
        "fromNode": "起点", "fromState": "起点属性", "toNode": "终点", "toState": "终点属性",
        "relation": "关系标注", "condition": "条件", "stance": "模型判断", "warning": "待核对",
    }, facts, rows)


def mismatch(left, right):
    a, b = left["toState"].strip(), right["fromState"].strip()
    if not a or not b or a in ("未知", "未说明") or b in ("未知", "未说明"):
        return "中间对象的属性不完整"
    if a != b:
        return f"属性不同，{a} 与 {b}"
    if not left["condition"].strip() or not right["condition"].strip():
        return "缺少适用条件"
    if left["condition"].strip() != right["condition"].strip():
        return "两条记录的适用条件需核对"
    return ""


def attribute_checks(observations):
    """Expose differences in the team's labels without treating annotations as facts."""
    incoming, outgoing = defaultdict(dict), defaultdict(dict)
    for obs in observations:
        if origin(obs) != "relations":
            continue
        for i, row in enumerate(obs["rows"], 1):
            if row["stance"] != "支持" or row.get("warning"):
                continue
            ref = f"{obs['id']}.{i}"
            incoming[row["toNode"]].setdefault(row["toState"].strip(), ref)
            outgoing[row["fromNode"]].setdefault(row["fromState"].strip(), ref)
    checks = []
    for node, states in incoming.items():
        for left, a in states.items():
            for right, b in outgoing.get(node, {}).items():
                if left and right and left != right and a != b:
                    checks.append({"node": node, "incoming": left, "outgoing": right, "edges": [a, b]})
                    if len(checks) == 8:
                        return checks
    return checks


def paths(query, seen):
    # Stop at the first unresolved link. Compatible labels are not proof of causation.
    graph = defaultdict(list)
    excluded = 0
    pool = deque()
    indexed = set()
    for ref, obs in seen.items():
        if origin(obs) != "relations":
            continue
        for i, edge in enumerate(obs["rows"], 1):
            identity = tuple(edge[field] for field in Edge.model_fields if field != "excerpt")
            if identity in indexed:
                continue
            indexed.add(identity)
            if edge["stance"] != "支持" or edge.get("warning"):
                excluded += 1
                continue
            item = edge | {"edge": f"{ref}.{i}"}
            graph[item["fromNode"]].append(item)
            if not query["start"] or query["start"] == item["fromNode"]:
                pool.append([item])
    rows, counts, checked = [], Counter(), 0
    while pool and checked < 1024:
        chain = pool.popleft()
        last = chain[-1]
        for edge in graph[last["toNode"]]:
            if checked >= 1024:
                break
            checked += 1
            if edge["toNode"] in {e["fromNode"] for e in chain}:
                continue
            issue = mismatch(last, edge)
            extended = [*chain, edge]
            if not query["end"] or edge["toNode"] == query["end"]:
                counts["blocked" if issue else "compatible"] += 1
                if len(rows) < 48:
                    rows.append({"path": " → ".join([chain[0]["fromNode"], *(e["toNode"] for e in extended)]),
                                 "via": last["toNode"], "reason": issue or "属性和条件文字一致，仍需复核",
                                 "compatible": not issue, "edges": [e["edge"] for e in extended]})
            if not issue and len(extended) < query["maxDepth"]:
                pool.append(extended)
    facts = {"compatible": counts["compatible"], "blocked": counts["blocked"], "excluded": excluded,
             "truncated": checked >= 1024, "scope": "只检查候选记录的衔接，不推断因果。"}
    return table_result("路径检查.csv", {
        "path": "候选路径", "via": "中间对象", "compatible": "文字一致", "reason": "说明", "edges": "关系编号",
    }, facts, rows, sum(counts.values()) - len(rows))
