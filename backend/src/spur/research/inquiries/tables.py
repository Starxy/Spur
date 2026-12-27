"""Read-only analysis on explicitly named in-memory input tables."""

import math
import operator
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from time import monotonic

from spur.research.inquiries.tools import number


def preview(value):
    return value if len(value) <= 120 else value[:119] + "…"


def inspect(docs):
    rows = []
    for key, doc in docs.items():
        for pos, name in enumerate(doc.columns):
            filled = [cells[pos] for _, cells in doc.rows if cells[pos].strip()]
            distinct = len(set(filled))
            numeric = sum(number(v) is not None for v in filled)
            rows.append({
                "source": key, "column": name, "rows": len(doc.rows), "blank": len(doc.rows) - len(filled),
                "distinct": distinct, "numeric": numeric, "uniqueKey": bool(filled) and distinct == len(doc.rows),
                "sample": [preview(v) for v in list(dict.fromkeys(filled))[:3]],
                "frequencies": ([{"value": preview(v), "count": n} for v, n in Counter(filled).items()]
                                if distinct <= 12 else []),
            })
    return {"facts": {"columns": len(rows)}, "rows": rows[:48], "omitted": max(len(rows) - 48, 0)}


def distribution(profile):
    """A compact, exact cross-check for small categorical columns, never a sample estimate."""
    result = []
    for row in profile:
        groups = row.get("frequencies")
        if (not groups or row["uniqueKey"] or len(groups) > 8
                or any(len(g["value"]) > 48 for g in groups)):
            continue
        result.append({"source": row["source"], "column": row["column"], "rows": row["rows"],
                       "blank": row["blank"], "groups": groups})
        if len(result) >= 8:
            break
    return result


def distributions(evidence):
    result = {}
    for obs in evidence:
        for item in obs["facts"].get("distribution", []):
            key = item["source"], item["column"]
            result.setdefault(key, {**item, "evidence": obs["id"]})
    return list(result.values())


def align(docs, query):
    def index(source):
        doc = docs[source]
        key = doc.columns.index(query["key"])
        col = doc.columns.index(query["column"] or query["key"])
        groups = defaultdict(list)
        for line, cells in doc.rows:
            groups[cells[key]].append((line, cells[col]))
        return groups

    left, right = index(query["left"]), index(query["right"])
    counts, transitions = Counter(), Counter()
    rows = []
    for key in dict.fromkeys([*left, *right]):
        a, b = left[key], right[key]
        if not key.strip():
            status = "空键"
        elif len(a) > 1 or len(b) > 1:
            status = "重复"
        elif not a or not b:
            status = "仅左表" if a else "仅右表"
        else:
            before, after = a[0][1], b[0][1]
            status = "相同" if before == after else "变化"
            transitions[(before, after)] += 1
        counts[status] += 1
        if status == "相同":
            continue
        if len(rows) < 64:
            row = {"key": preview(key), "status": status}
            for side, cells in (("left", a), ("right", b)):
                if len(cells) == 1:
                    row[side + "Line"], row[side] = cells[0][0], preview(cells[0][1])
                elif cells:
                    row[side + "Lines"] = [n for n, _ in cells[:24]]
                    row[side + "Count"] = len(cells)
            rows.append(row)
    facts = {
        "counts": dict(counts), "pairs": sum(transitions.values()),
        "transitions": [{"left": preview(a), "right": preview(b), "count": n}
                        for (a, b), n in transitions.most_common(20)],
        "otherTransitions": max(len(transitions) - 20, 0),
    }
    return {"facts": facts, "rows": rows, "omitted": sum(counts.values()) - counts["相同"] - len(rows)}


BOUNDS = {"至少": operator.ge, "不低于": operator.ge, "至多": operator.le, "不超过": operator.le,
          "高于": operator.gt, "低于": operator.lt, "大于": operator.gt, "小于": operator.lt}


def comparisons(question, rows):
    # Bind only mathematical facts, never map them to a metric or authorize an outcome.
    values = sorted({x for row in rows for x in row if type(x) in (float, int)})
    if not 0 < len(values) <= 32:
        return []
    result = []
    for m in re.finditer(r"(至少|不低于|至多|不超过|高于|低于|大于|小于)\s*(-?\d+(?:\.\d+)?)", question):
        if re.match(r"\s*[%％/]", question[m.end():]):
            continue
        compare, target = BOUNDS[m[1]], number(m[2])
        if target is not None:
            result.append({"criterion": m[0], "satisfied": [v for v in values if compare(v, target)],
                           "outside": [v for v in values if not compare(v, target)]})
    return result[:4]


FUNCTIONS = frozenset("""
    abs avg cast coalesce count date datetime dense_rank first_value glob group_concat ifnull iif
    instr julianday lag last_value lead length like lower ltrim max min nth_value ntile nullif
    percent_rank rank replace round row_number rtrim sign strftime substr substring sum time
    total trim typeof unixepoch upper
""".split())


def statements(sql):
    # SQLite recognizes comments and quoted semicolons. Never execute a script.
    start = 0
    for index, char in enumerate(sql, 1):
        if char == ";" and sqlite3.complete_statement(sql[start:index]):
            if sql[start:index].strip(" ;\r\n\t"):
                yield sql[start:index]
            start = index
    if sql[start:].strip():
        yield sql[start:]


def key_matches(docs, columns, rows, reads):
    """Trace exact values in a projected leading column. A match is not SQL lineage."""
    if not columns or not rows:
        return [], []
    name = columns[0]
    cells = Counter(r[0] for r in rows if isinstance(r[0], str) and 0 < len(r[0]) <= 64)
    refs, repeated, counts = [], [], {}
    for source, doc in docs.items():
        if doc.columns[0] != name or name not in reads.get(source, ()):
            continue
        counts[source] = Counter()
        for line, row in doc.rows:
            if row[0] in cells:
                counts[source][row[0]] += 1
                if len(refs) < 200:
                    refs.append({"source": source, "key": row[0], "line": line})
    for value, total in cells.items():
        if total > 1 and counts and len(repeated) < 16:
            repeated.append({"key": value, "column": name,
                             "occurrences": {s: count[value] for s, count in counts.items()}})
    return refs, repeated


def sql_query(docs, sql):
    queries = list(statements(sql))
    if not 1 <= len(queries) <= 6:
        raise ValueError("一次可提交 1 至 6 条只读 SQL。")
    reads = defaultdict(set)

    def authorize(action, obj, field, schema, origin):
        if action == sqlite3.SQLITE_READ and obj in docs:
            reads[obj].add(field)
            return sqlite3.SQLITE_OK
        if (action == sqlite3.SQLITE_SELECT
                or action == sqlite3.SQLITE_FUNCTION and field in FUNCTIONS):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    def quoted(name):
        return '"' + name.replace('"', '""') + '"'

    def scalar(value):
        if isinstance(value, (bytes, str)) and (isinstance(value, bytes) or "\0" in value):
            raise ValueError("请只返回文字和数值。")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("数值超出范围。")
        return value

    with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA trusted_schema=OFF")
        for name, doc in docs.items():
            cols = ", ".join(quoted(c) + " TEXT" for c in doc.columns)
            db.execute(f'CREATE TABLE {quoted(name)} ("_line" INTEGER, {cols})')
            marks = ", ".join("?" for _ in range(1 + len(doc.columns)))
            db.executemany(f"INSERT INTO {quoted(name)} VALUES ({marks})",
                           ((line, *cells) for line, cells in doc.rows))
        db.execute("PRAGMA query_only=ON")
        for limit, value in (
            (sqlite3.SQLITE_LIMIT_LENGTH, 131072), (sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 40),
            (sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 8), (sqlite3.SQLITE_LIMIT_COLUMN, 64),
            (sqlite3.SQLITE_LIMIT_LIKE_PATTERN_LENGTH, 120), (sqlite3.SQLITE_LIMIT_VDBE_OP, 4000),
            (sqlite3.SQLITE_LIMIT_ATTACHED, 0), (sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 0),
        ):
            db.setlimit(limit, value)
        budget, deadline = 2000, monotonic() + 1.5

        def exhausted():
            nonlocal budget
            budget -= 1
            return int(budget <= 0 or monotonic() > deadline)

        db.set_progress_handler(exhausted, 1000)
        db.set_authorizer(authorize)
        results, refs, repeated = [], [], []
        for i, statement in enumerate(queries, 1):
            reads.clear()
            try:
                cursor = db.execute(statement)
                if not cursor.description:
                    raise ValueError("请使用只读 SELECT。")
                rows, size = [], 0
                for row in cursor:
                    size += sum(len(str(x)) for x in row)
                    if len(rows) >= 100 or size > 10000 // len(queries):
                        break
                    rows.append([scalar(value) for value in row])
                else:
                    size = 0
                columns = [c[0] for c in cursor.description]
                matches, duplicates = key_matches(docs, columns, rows, reads)
                refs.extend(matches)
                repeated.extend(duplicates)
                results.append({"columns": columns, "returned": len(rows), "truncated": size > 0,
                                "tables": sorted(reads), "values": rows})
            except (sqlite3.Error, ValueError, OverflowError) as exc:
                if len(queries) == 1:
                    raise
                results.append({"error": str(exc)[:200], "statement": i})
        if all("error" in result for result in results):
            raise ValueError(results[0]["error"])
        if len(results) == 1:
            facts = results[0]
            rows = facts.pop("values")
        else:
            rows = results
            facts = {"sets": len(results), "tables": sorted({s for r in results for s in r.get("tables", [])}),
                     "truncated": any(r.get("truncated") for r in results)}
        if repeated:
            facts["repeatedKeys"] = repeated[:16]
            facts["keyScope"] = "结果中同名首列值的原表出现次数。跨表同号不表示单表重复。"
        output = {"facts": facts, "rows": rows, "omitted": 0}
        if refs:
            output["keyRefs"] = refs[:200]
        return output
