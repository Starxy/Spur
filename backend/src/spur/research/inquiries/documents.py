"""Line-preserving, local full-text retrieval and version comparison."""

from collections import Counter
from difflib import SequenceMatcher
from heapq import nlargest
from itertools import zip_longest
from math import log


def retrieve(docs, query):
    terms = list(dict.fromkeys(t.casefold() for t in query["terms"]))
    hits = []
    frequency = Counter()
    total = 0
    for name, doc in docs.items():
        for line, value in enumerate(doc.lines, 1):
            total += 1
            normalized = value.casefold()
            found = {term: normalized.count(term) for term in terms if term in normalized}
            if found:
                frequency.update(found.keys())
                hits.append((name, line, value, found))

    def score(hit):
        _, _, value, found = hit
        return sum(log((total + 1) / (frequency[t] + 0.5)) * n / (n + .7 + len(value) / 300)
                   for t, n in found.items())

    rows = []
    for name, line, value, found in nlargest(20, hits, key=score):
        row = {"source": name, "line": line, "text": value, "terms": list(found)}
        if len(value) > 450:
            start = max(0, min(value.casefold().find(t) for t in found) - 85)
            row.update(text=value[start:start+450], truncated=True)
        rows.append(row)
    return {"facts": {"matches": len(hits), "lines": total}, "rows": rows, "omitted": len(hits) - len(rows)}


def diff(docs, query):
    a, b = (docs[query[side]].lines for side in ("left", "right"))
    if max(len(a), len(b)) > 4500:
        raise ValueError("文本超过 4500 行，请先选取较小的版本进行比较。")
    counts, rows = Counter(), []
    for tag, left, i, right, j in SequenceMatcher(None, a, b).get_opcodes():
        if tag == "equal":
            continue
        for old, new in zip_longest(range(left, i), range(right, j)):
            action = "新增" if old is None else "删除" if new is None else "改写"
            counts[action] += 1
            if len(rows) >= 40:
                continue
            row = {"status": action}
            for label, lines, index in (("left", a, old), ("right", b, new)):
                if index is not None:
                    row[label + "Line"] = index + 1
                    row[label] = lines[index][:300]
                    if len(lines[index]) > 300:
                        row["truncated"] = True
            rows.append(row)
    return {"facts": {"counts": dict(counts)}, "rows": rows, "omitted": sum(counts.values()) - len(rows)}
