import csv
import json
import re

from spur import reading_case as case


def rows(source):
    return list(csv.DictReader(source.splitlines()))


def test_sources_are_traceable_and_need_both_measures():
    sources = case.sources()
    assert sources == case.sources()
    articles = json.loads(sources["合成题录.json"])
    truth = rows(sources["标注判据.csv"])
    papers = {row["paper_id"] for row in truth}
    assert {r["id"] for r in articles} == papers
    assert len(papers) == len(truth) == len(articles) == 12
    originals = sources["逐句原文.md"].split("\n## ")[1:]
    assert len(originals) == 12
    for article, record, original in zip(articles, truth, originals, strict=True):
        assert original.startswith(article["title"].removesuffix("（合成）") + "\n")
        sentences = dict(re.findall(r"^(S\d+) (.*)$", original, re.M))
        assert len(sentences) == 8
        assert sentences[record["observation"]] == article["abstract"]
        assert all(x in sentences for x in list(record.values())[1:] if x)

    def audit(name):
        selected = rows(sources[name])
        picked = {row["paper_id"]: set(list(row.values())[1:]) for row in selected}
        assert len(selected) == 12 and set(picked) == papers
        assert all(len(v) == 5 and v <= set(sentences) for v in picked.values())
        local, verified = set(), set()
        for record in truth:
            key = record["paper_id"]
            if set(list(record.values())[1:4]) <= picked[key]:
                local.add(key)
                if record["confirmation"] in picked[key]:
                    verified.add(key)
        return local, verified

    a, ac = audit("邻近五句.csv")
    b, bc = audit("回引五句.csv")
    assert (len(a), len(b)) == (9, 10)
    assert b - a == {"P09", "P10"} and a - b == {"P04"}
    assert {row["paper_id"] for row in truth if row["confirmation"]} == {"P02", "P05", "P08", "P11"}
    assert ac == {"P02", "P05"} and bc == {"P02", "P08"}
    assert "载荷不同" in originals[3] and "S8" not in rows(sources["回引五句.csv"])[8].values()
