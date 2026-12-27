"""Catch unsupported numeric tokens and flag unqualified causal wording for revision.

This is a scope check, not a proof that a verbal interpretation is correct.
"""

import ast
import json
import operator
import re
from decimal import Decimal

from spur.research.inquiries import tables
from spur.research.inquiries.tools import number

TOKEN = re.compile(r"(?<![A-Za-z0-9_])(?:[A-Za-z]+[0-9]+[A-Za-z0-9_]*|[0-9]+(?:\.[0-9]+)?)(?![A-Za-z0-9_])")
PERCENT = re.compile(r"(?<![A-Za-z0-9_])([+-]?[0-9]+(?:\.[0-9]+)?)\s*[%％]")
FEEDBACK = {
    "wrong artifact": "陈述中的文件位置与实际产出不一致。请核对文件名、版本和所引依据。",
    "repeated finding": "两项的结果和依据相同。请合并重复内容，补齐尚未回答的问题，或说明缺口。",
    "false comparison": "列出的数值比较不成立。请核对左右数值、单位与比较符号。",
    "unknown location": "引文位置必须出现在这一项所引的完整原行或段落中。请核对材料编号和行号，多份材料时写明对应的材料。",
    "repeated assignment": "同一成员刚交回了完全相同的问题。请先看其结果和局限。可以根据新证据重新委派，调整问题，或依据已有发现作答。",
    "output limit": "刚才的输出达到长度上限，未执行任何动作。请缩短内容，缩小单次处理规模或选用其他方法。",
    "count conflict": "逐列计数与表格不符。请按材料、列名和取值分别核对 distribution。",
    "missing deliverable": "成果清单里还有未交付项。请完成这些工作或交回部分结果并说明局限。",
    "invalid action": "上个动作的格式不符合本轮约定，未执行。只返回一个当前可选动作，补全必填字段，参数按列出的类型和长度填写。",
    "shared key": "同一编号分别出现在不同的表中。请看 repeatedKeys 对原表分别计数，不能把合并后的重复行当作原表异常。",
    "contradicted bound": "你将不满足界限的数值写为达标。请按 comparisons 分别列出满足和未满足的值，不能笼统写为均达标。",
    "unknown evidence": "请在 cites 使用你已查到的证据编号，如 E1，不要引用材料名、其他成员未共享的结果或重复编号。",
    "unknown material": "上次选择的材料不适用于该工具，未执行。请核对文件编号，表格工具仅可选有列名的文件。比较需两份不同的材料。",
    "same record": "你把差异归给了各表实际取值相同的记录。核对两侧的编号和值，不能把净差当成一条具体记录。",
    "unfinished answer": "回答里有未闭合引文或不完整的建议。请用简洁完整的句子重写，直接引用证据编号。",
    "unsupported number": "刚才写到了依据中没有的数字或编号。请只用已查结果中的数值，不自行换算或补充举例。",
    "unverified percent": "刚才给出的百分数没有计算依据。人数、均值、合计不能当作百分比。缺少计算时应先追加查询，不能心算。",
    "causal claim": "删去解释原因的整句。只写测量结果和局限，用户会看到选中的原文。不要用‘因’‘导致’‘造成’。",
    "unread source": "准备查阅的材料有内容。请描述已查明的事实和要核对的问题，不预判尚未查阅的材料。",
    "source conflict": "提交的文件有内容。请区分整份文件、字段缺失、检索未命中和上下文未展示。",
    "missing input": "你指出必需的数据缺失，无法给出完整结果。请用 needs_input 交回已查明的事实，在 next 指明请研究者补齐的内容。",
}


class UnsupportedClaim(ValueError):
    def __init__(self, reason, unverified=(), *, duplicate=None, fields=()):
        super().__init__(reason)
        self.unverified = [item[:48] for item in unverified[:12]]
        self.duplicate = duplicate
        self.fields = fields
        self.checked_findings = []


def duplicate_finding(items):
    """Duplicating an assertion with the same evidence adds no result."""
    seen = {}
    for index, item in enumerate(items, 1):
        key = item["result"].strip(), frozenset(item["cites"])
        if key in seen:
            return seen[key], index
        seen[key] = index
    return None


def supported(token, available):
    if token in available:
        return True
    value = number(token)
    if value is None:
        return False
    places = max(0, -value.as_tuple().exponent)
    return any((v := number(candidate)) is not None and abs(v - value) <= Decimal("0.5").scaleb(-places)
               for candidate in available)


def check_presence(statement, docs):
    # Only explicit absence of a whole nonempty document is decidable here.
    # A specific field or the evidence sought by the researcher may still be absent.
    missing = r"(?:目前|当前|仍然|暂时|仍|现)?(?:为空(?:文件)?|是空文件|无内容|不存在|未上传|是空的|缺失|未提供)"
    conflicts = []
    for source, doc in docs.items():
        handle = rf"(?:{re.escape(source)}(?![A-Za-z0-9_])|{re.escape(doc.name)})"
        if re.search(r"(?<![A-Za-z0-9_])" + handle + r"\s*(?:文件|的?内容)?\s*" + missing
                     + r"(?=$|[，。！？,.;；\s])", statement):
            conflicts.append(source)
    if conflicts:
        raise UnsupportedClaim("source conflict", conflicts)


def check_artifact_paths(statement, observations):
    """Resolve explicit workspace addresses against the immutable outputs, including recalls."""
    for match in re.finditer(r"workspace/(E[0-9]+)/([\w-][\w .-]{0,62}?\.(?:csv|tsv|txt|md|json))(?![A-Za-z0-9_])",
                             statement, flags=re.IGNORECASE):
        ref, name = match.groups()
        versions = {obs["query"].get("evidence", obs["id"]) for obs in observations.values()
                    if name in obs.get("outputs", {})}
        if ref not in versions:
            locations = [f"workspace/{key}/{name}" for key in sorted(versions)[:4]]
            raise UnsupportedClaim("wrong artifact", fields=locations or ["未找到对应文件"])


def without_list_markers(statement):
    """Strip consecutive Markdown list prefixes, never numbers inside list items."""
    marks = list(re.finditer(r"(?m)^[ \t]*(\d{1,3})[.)、][ \t]+", statement))
    if len(marks) < 2 or [int(m[1]) for m in marks] != list(range(1, len(marks) + 1)):
        return statement
    for m in reversed(marks):
        statement = statement[:m.start()] + statement[m.end():]
    return statement


def numeric_basis(statement, evidence):
    """Line and paragraph coordinates support a locator only, never a measurement."""
    values, positions = [], set()
    for obs in evidence:
        rows = obs["rows"]
        if obs.get("originalQuery", obs["query"]).get("tool") in (
            "read", "search", "retrieve", "paper", "annotate", "relations", "test_rule",
        ):
            for row in rows:
                if row.get("truncated"):
                    continue
                source = row.get("source", obs["facts"].get("pmcid"))
                for field, unit in (("line", "行"), ("paragraph", "段")):
                    if field in row:
                        positions.add((source, unit, str(row[field])))
            rows = [{k: v for k, v in row.items() if k not in ("line", "paragraph")} for row in rows]
        values.append({"facts": obs["facts"], "rows": rows})

    def locator(match):
        source, index = match["source"], match["index"]
        unit = match.groupdict().get("unit", "行")
        if not any(k == unit and value == index and (not source or doc == source)
                   for doc, k, value in positions):
            raise UnsupportedClaim("unknown location", [match[0]])
        return " "

    text = without_list_markers(statement)
    # L followed by a number can also be a record ID. Interpret it as a
    # locator only in a bracketed citation or a material-qualified address.
    text = re.sub(r"[(（\[【]\s*(?:(?P<source>M\d+)\s*[,，:：]\s*)?L(?P<index>\d+)\s*[)）\]】]",
                  locator, text)
    text = re.sub(r"(?<!\w)(?P<source>M\d+):L(?P<index>\d+)(?![A-Za-z0-9_])", locator, text)
    if positions:
        text = re.sub(r"(?:(?P<source>M\d+|PMC\d+)\s*)?第\s*(?P<index>\d+)\s*(?P<unit>行|段)", locator, text)
        # A compact row label needs an explicit separator. A number after
        # a verb ending in 行 (e.g. 运行) remains a potential measurement.
        text = re.sub(r"(?:(?P<source>M\d+)\s*)?(?:行号\s*[:：]?\s*|(?<!\w)行(?:\s+|(?=\d+\s*[:：])))"
                      r"(?P<index>\d+)(?![\d.])",
                      locator, text)
    return values, text


COMPARISONS = {
    ">": operator.gt, "≥": operator.ge, ">=": operator.ge, "<": operator.lt, "≤": operator.le,
    "<=": operator.le, "=": operator.eq, "==": operator.eq, "≠": operator.ne, "!=": operator.ne,
}
NUMERAL = r"[+-]?\d+(?:\.\d+)?"
COMPARISON = re.compile(rf"(?<![A-Za-z0-9_.])({NUMERAL})\s*(>=|<=|!=|==|[>≥<≤=≠])\s*({NUMERAL})(?![A-Za-z0-9_.])")


def check_comparisons(statement):
    """Check only asserted, standalone comparisons of two literal decimals."""
    arithmetic = ("/", "*", "+", "-", "^", "×", "÷")
    for clause in re.split(r"[，,；;。\n]", statement):
        if re.search(r"错误|不正确|不成立|不满足|不符合|反例|误写|不是|并非|为假|若|如果|假设|是否|[?？%％]", clause):
            continue
        for m in COMPARISON.finditer(clause):
            if clause[:m.start()].rstrip().endswith(arithmetic) or clause[m.end():].lstrip().startswith(arithmetic):
                continue
            left, right = number(m[1]), number(m[3])
            if left is not None and right is not None and not COMPARISONS[m[2]](left, right):
                raise UnsupportedClaim("false comparison", fields=[m[0][:70]])


def verify_claim(statement, evidence, question, destination=None, *, material_ids=(), explicit_causality=False):
    # Only the question (e.g. a target), observed values and row references
    # can ground a numeric claim. Never trust a previous model's arithmetic.
    values, measured = numeric_basis(statement, evidence)
    raw = json.dumps([question, *values], ensure_ascii=False)
    available = set(TOKEN.findall(raw))
    available.update(material_ids)
    if destination:
        available.add(destination)
        if re.search(re.escape(destination) + r"\s*(?:是空的|为空|无内容|缺失|不存在)", statement):
            raise UnsupportedClaim("unread source")
    percents = set(PERCENT.findall(raw))
    for item in evidence:
        available.add(item["id"])
        available.update(item.get("sources", []))
        if "source" in item["query"]:
            available.add(item["query"]["source"])
        if item["query"].get("tool") == "ratio":
            percents.update(str(r["percent"]) for r in item["rows"] if r["percent"] is not None)
        if re.search("[%％]", item["query"].get("column", "")):
            percents.update(str(r[k]) for r in item["rows"] for k in ("mean", "min", "max") if r.get(k) is not None)
    if bad := [t for t in PERCENT.findall(statement) if not supported(t, percents)]:
        raise UnsupportedClaim("unverified percent", bad)
    if bad := [t for t in dict.fromkeys(TOKEN.findall(measured)) if not supported(t, available)]:
        raise UnsupportedClaim("unsupported number", bad)
    check_comparisons(measured)
    if causal_wording(statement, explicit_only=explicit_causality):
        raise UnsupportedClaim("causal claim")


def causal_wording(statement, *, explicit_only=False):
    """Connectives can also introduce the rationale for a decision."""
    for sentence in re.split("[。！？；\\n]", statement):
        # Explaining why a quantity cannot be calculated is an epistemic
        # limitation, not a causal claim about the observations.
        if re.search("无法|不能|不足以|未能|难以", sentence):
            sentence = re.sub(r"(?:因为?|由于)(?=[^，]{0,16}(?:缺|未提供|未记录|不足|不全|不同|不一致|不匹配))", "", sentence)
        for clause in sentence.split("，"):
            causal = re.search(r"导致|造成|致使|归因于|源于|缘于"
                               r"|(?:证明|证实|确立|确定|构成|形成).{0,12}因果(?:关系|路径|联系)", clause)
            if not explicit_only and not causal:
                causal = re.search(r"由于|(?<![原基动诱成])因(?!果|素|此|而|应)", clause)
            if causal and not re.search(r"可能|或许|未必|不能|不足|无法|尚不|未能|不确定|有待|是否|疑似|推测|不清楚"
                                        r"|未证实|难以|不明|未证明|(?:没有|无|缺乏)(?:充分|足够|直接)?证据", clause):
                return True
    return False


def verify_outcome(action, summary, next_step):
    # Ask for an explicit decision when the answer itself rules out a
    # requested calculation. Never silently rewrite an agent's chosen action.
    if (action == "answer" and re.search("缺少|缺失|缺乏|未提供|缺数据|需补|补充|因缺|索取", summary + next_step)
            and re.search("(无法|不能|不足以|没法|未能)(直接|据此|准确)?(算出|计算|比较|对比|回答|给出|得出)", summary)):
        raise UnsupportedClaim("missing input")


def cited_rows(statement, evidence, docs):
    """Link literal row keys to lines the caller actually observed, never an unseen match."""
    keys = {key for key in TOKEN.findall(statement) if any(ch.isalpha() for ch in key)}
    if not keys:
        return []
    seen = {}
    for obs in evidence:
        query = obs.get("originalQuery", obs["query"])
        if query["tool"] in ("read", "search", "retrieve", "relations", "annotate", "test_rule"):
            for row in obs["rows"]:
                if not row.get("truncated"):
                    seen.setdefault(row["source"], set()).add(row["line"])
        elif query["tool"] == "align":
            for row in obs["rows"]:
                for side in ("left", "right"):
                    if line := row.get(side + "Line"):
                        seen.setdefault(query[side], set()).add(line)
        elif query["tool"] == "sql":
            for ref in obs.get("keyRefs", []):
                if ref["key"] in keys:
                    seen.setdefault(ref["source"], set()).add(ref["line"])
        elif query["tool"] in ("python", "analysis_job"):
            # An exact key in stdout connects to the selected input rows, not to
            # hidden files. It does not prove which operations produced stdout.
            matches = keys.intersection(TOKEN.findall(obs["facts"].get("stdout", "")))
            for source in query["sources"]:
                for line, cells in docs[source].rows:
                    if cells[0] in matches:
                        seen.setdefault(source, set()).add(line)
    refs = []
    for source, doc in docs.items():
        if source not in seen:
            continue
        if doc.columns:
            refs.extend({"key": cells[0], "source": source, "line": line}
                        for line, cells in doc.rows if line in seen[source] and cells[0] in keys)
        else:
            for line, value in enumerate(doc.lines, 1):
                if line not in seen[source]:
                    continue
                refs.extend({"key": key, "source": source, "line": line}
                            for key in dict.fromkeys(TOKEN.findall(value)) if key in keys)
    return refs[:160]


def source_check(refs, docs):
    """Show comparable values next to IDs, without guessing what a code means."""
    wanted = {(r["source"], r["line"]) for r in refs}
    if len({s for s, _ in wanted}) < 2:
        return []
    groups = {}
    for name, doc in docs.items():
        if not 2 <= len(doc.columns) <= 6:
            continue
        for line, row in doc.rows:
            if (name, line) in wanted:
                groups.setdefault((row[0], tuple(doc.columns)), {}).setdefault(name, []).append(row)
    result = []
    for (key, columns), rows in groups.items():
        if len(rows) < 2 or any(len(values) != 1 for values in rows.values()):
            continue
        for index, column in enumerate(columns[1:], 1):
            values = {name: cells[0][index] for name, cells in rows.items()}
            if max(map(len, values.values())) <= 64:
                result.append({"key": key, "column": column, "values": values})
    result.sort(key=lambda r: len(set(r["values"].values())) < 2)
    return result[:24]


def literal_rules(code):
    """Detect per-record branches and lookup tables, not a filter for a list of IDs."""
    try:
        tree = ast.parse(code)
    except (ValueError, SyntaxError, RecursionError):
        return [], []
    rules = []
    records = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.If, ast.IfExp)):
            rules.append({v.value for v in ast.walk(node.test)
                          if isinstance(v, ast.Constant) and isinstance(v.value, str)})
        elif isinstance(node, ast.Dict):
            rules.extend({k.value} for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str))
            fields = {k.value: str(v.value) for k, v in zip(node.keys, node.values, strict=True)
                      if isinstance(k, ast.Constant) and isinstance(k.value, str) and isinstance(v, ast.Constant)}
            if len(fields) >= 2:
                records.append(fields)
    return rules, records


def code_checks(observations, docs):
    """A model can encode its own labels. Show the overlap with actual keys for review."""
    checks, inspected = [], set()
    for obs in observations:
        query = obs.get("originalQuery", obs["query"])
        if query["tool"] not in ("python", "analysis_job") or query["code"] in inspected:
            continue
        inspected.add(query["code"])
        rules, records = literal_rules(query["code"])
        if len(rules) < 3 and len(records) < 2:
            continue
        literals = set().union(*rules)
        matches = set()
        copied = set()
        for source in query["sources"]:
            doc = docs[source]
            if doc.columns:
                matches.update(row[0] for _, row in doc.rows if row[0] in literals)
                key = doc.columns[0]
                by_key = {}
                for record in records:
                    if key in record:
                        by_key.setdefault(record[key], []).append(record)
                for _, row in doc.rows:
                    for record in by_key.get(row[0], []):
                        if row[0].strip() and any(record.get(col) == value for col, value in zip(doc.columns[1:], row[1:])):
                            copied.add(row[0])
            else:
                matches.update(m.group() for line in doc.lines if (m := TOKEN.match(line.lstrip()))
                               and m.group() in literals)
        # A predicate can also check text. Multiple IDs in one filter are not separate rules.
        separate = set()
        for rule in rules:
            if len(keys := rule & matches) == 1:
                separate.update(keys)
        if len(copied) >= 2:
            checks.append({"evidence": obs["id"], "keys": sorted(copied)[:12], "copied": True})
        elif len(separate) >= 3:
            checks.append({"evidence": obs["id"], "keys": sorted(separate)[:12]})
    return checks


def check_attribution(statement, evidence, docs):
    # Reject only an unambiguous count of one explicitly named column value
    # in one table. Other prose remains a human review, alongside the actual counts.
    for distribution in tables.distributions(evidence):
        source, column = distribution["source"], distribution["column"]
        for clause in re.split(r"[，,。！？；;\n]", statement):
            if set(TOKEN.findall(clause)).intersection(docs) != {source}:
                continue
            for group in distribution["groups"]:
                key = re.escape(column) + r"\s*[=＝]\s*" + re.escape(group["value"])
                count = re.search(r"(?<![a-zA-Z0-9_])" + key +
                                  r"\s*(?:的)?\s*(?:共有|有|共|计数为|数量为|计|为)\s*([0-9]+)(?![0-9.%％/])", clause)
                if count and count[1] != str(group["count"]):
                    label = f"{source} {column}={group['value']} 有 {group['count']} 条"
                    raise UnsupportedClaim("count conflict", fields=[label])
    for obs in evidence:
        for match in obs["facts"].get("repeatedKeys", []):
            counts = match["occurrences"].values()
            if sum(counts) < 2 or max(counts) > 1:
                continue
            for clause in re.split(r"[。！？；，\n]", statement):
                if (match["key"] in TOKEN.findall(clause)
                        and re.search(r"(?:编号|ID|记录|键|数据|题号)重复|重复(?:编号|ID|记录|键|数据|题号)", clause, re.I)
                        and not re.search(r"无|没有|合并|跨表|并非|未发现|不是|结果集", clause)):
                    raise UnsupportedClaim("shared key")
    by_key = {}
    for ref in cited_rows(statement, evidence, docs):
        doc = docs[ref["source"]]
        if len(doc.columns) < 2:
            continue
        line, key = ref["line"], ref["key"]
        values = [tuple(cells[1:]) for index, cells in doc.rows if index == line]
        if values:
            by_key.setdefault((key, tuple(doc.columns)), {}).setdefault(ref["source"], []).extend(values)
    for (key, _), values in by_key.items():
        if len(values) < 2 or any(len(v) != 1 for v in values.values()) or len({v[0] for v in values.values()}) != 1:
            continue
        # A net difference does not identify an individual. Only reject direct attribution
        # if identical records can be seen on both sides of a comparison.
        for sentence in re.split(r"[。！？\n]", statement):
            if key not in TOKEN.findall(sentence):
                continue
            difference = r"相差|差异|差别|[多少]了?\s*\**\d|变化|变为|增至|降至|仅在|不一致"
            if (re.search(difference, sentence) and not re.search(r"未变|相同|相等|没有差异|并非|不能|无法|无关|一致的记录", sentence)
                    and len(set(TOKEN.findall(sentence)) & {k for k, _ in by_key}) == 1):
                raise UnsupportedClaim("same record")


def value_checks(statement, evidence):
    """Show numeric relations, without deciding what any value measures or which group passed."""
    values = {v for t in TOKEN.findall(re.sub(r"/\d+(?:\.\d+)?", "", statement)) if (v := number(t)) is not None}
    checks = {}
    for obs in evidence:
        if obs.get("provenance", {}).get("kind") in ("unlinked", "record_bound", "derived"):
            continue
        for bound in obs["facts"].get("comparisons", []):
            included = {side: [v for v in bound[side] if v in values] for side in ("satisfied", "outside")}
            if not any(included.values()):
                continue
            key = bound["criterion"]
            entry = checks.setdefault(key, {"criterion": key, "satisfied": [], "outside": [], "evidence": []})
            if obs["id"] not in entry["evidence"]:
                entry["evidence"].append(obs["id"])
            for side, numbers in included.items():
                entry[side] = sorted(set(entry[side]).union(numbers))
    return list(checks.values())


def bound_conflicts(statement, evidence):
    """Flag an explicit 'all meet <bound>' contradicted by the listed observations.

    Only compare numbers that the selected result evaluated against this exact bound.
    Never infer a metric from an unrelated number elsewhere in the report.
    """
    conflicts = []
    for obs in evidence:
        for bound in obs["facts"].get("comparisons", []):
            target = re.sub(r"\s+", "", bound["criterion"])
            sentences = re.split(r"[。！？\n]", re.sub(r"[ \t]+", "", statement))
            for index, sentence in enumerate(sentences):
                claim = re.search(r"(?:均|都|全部)(?:已)?(?:满足|达到|符合)[^\d，；。！？]{0,16}?" + re.escape(target)
                                  + r"(?![\d.%％])", sentence)
                if not claim or re.search(r"未|并非|不|无法|不能|假设|若|是否", sentence[:claim.start()]):
                    continue
                # Omit denominators and material/row identifiers.
                before = sentence[:claim.start()]
                if not before and index:
                    before = sentences[index - 1]
                values = re.sub(r"/\d+(?:\.\d+)?", "", before)
                listed = {number(token) for token in TOKEN.findall(values)}
                outside = [v for v in bound["outside"] if v in listed]
                if outside:
                    conflicts.append({"evidence": obs.get("id"), "criterion": bound["criterion"], "values": outside})
                    break
    return conflicts


def check_bounds(statement, evidence):
    if bound_conflicts(statement, evidence):
        raise UnsupportedClaim("contradicted bound")


def check_complete(summary, next_step):
    if any(summary.count(left) > summary.count(right) for left, right in (("“", "”"), ("（", "）"), ("「", "」"))):
        raise UnsupportedClaim("unfinished answer")
    if next_step.strip() and not any(c.isalnum() for c in next_step):
        raise UnsupportedClaim("unfinished answer")
