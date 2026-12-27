"""Read-only Europe PMC search. A bounded query is the only request content."""

import http.client
import json
import re
from hashlib import sha256
from html import unescape
from urllib.parse import urlencode
from xml.etree import ElementTree


def plain(value, limit):
    text = unescape(re.sub("<[^>]{1,200}>", "", str(value or "")[:limit * 3]))
    return " ".join(text.replace("\0", "").split())[:limit]


def fetch(path, accept, limit):
    connection = http.client.HTTPSConnection("www.ebi.ac.uk", timeout=10)
    try:
        connection.request("GET", "/europepmc/webservices/rest/" + path, headers={"Accept": accept})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"检索服务返回 HTTP {response.status}，请稍后再查。")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("文献记录超过本次读取上限，请换一篇核对。")
        return data
    except (OSError, http.client.HTTPException):
        raise ValueError("Europe PMC 暂时无法连接，不能据此判断没有相关论文。") from None
    finally:
        connection.close()


def search(terms):
    path = "search?" + urlencode({"query": terms, "resultType": "core", "format": "json", "pageSize": 6})
    try:
        data = json.loads(fetch(path, "application/json", 1_048_576))
        hits = int(data["hitCount"])
        papers = data["resultList"]["result"]
        rows = [{"open": p.get("isOpenAccess") == "Y", **{k: plain(p.get(k), limit) for k, limit in (
            ("title", 280), ("id", 80), ("source", 24), ("doi", 160), ("pubYear", 8),
            ("authorString", 160), ("abstractText", 750), ("pmcid", 20),
        )}} for p in papers[:6]]
        json.dumps(rows, ensure_ascii=False).encode()
        return {"facts": {"database": "Europe PMC", "matches": hits, "scope": "题录与摘要节选，未核对全文"},
                "rows": rows, "omitted": max(0, hits - len(rows))}
    except (KeyError, TypeError, AttributeError, UnicodeError, RecursionError, OverflowError, json.JSONDecodeError):
        raise ValueError("Europe PMC 未返回可读取的文献记录，不能据此判断没有相关论文。") from None


def open_records(seen):
    return {row["pmcid"]: ref for ref, obs in seen.items()
            if obs.get("originalQuery", obs["query"])["tool"] == "literature"
            for row in obs["rows"] if row.get("open") and re.fullmatch(r"PMC\d{1,12}", row.get("pmcid", ""))}


def article(query, seen):
    pmcid = query["pmcid"]
    basis = open_records(seen).get(pmcid)
    if not basis:
        raise ValueError("只能阅读已查到且标明开放获取的论文。")
    data = fetch(pmcid + "/fullTextXML", "application/xml", 2_097_152)
    try:
        raw = data.decode("utf-8")
        if "<!DOCTYPE" in raw or "<!ENTITY" in raw or "\0" in raw:
            raise ValueError("文档格式不受支持。")
        doc = ElementTree.fromstring(raw)
    except (UnicodeError, ElementTree.ParseError):
        raise ValueError("未取得可读取的正文，请核对论文版本。") from None
    paragraphs = doc.findall("./body//p")
    if not paragraphs:
        raise ValueError("这条记录没有可读取的正文段落。")
    needle = query["term"].casefold()
    matches, rows = 0, []
    for index, paragraph in enumerate(paragraphs, 1):
        if index < query["start"]:
            continue
        text = " ".join("".join(paragraph.itertext()).split())
        pos = text.casefold().find(needle)
        if not text or pos < 0:
            continue
        matches += 1
        if len(rows) < 8:
            start = max(0, pos - 160)
            row = {"pmcid": pmcid, "paragraph": index, "text": text[start:start + 650]}
            if row["text"] != text:
                row["truncated"] = True
            rows.append(row)
    return {"facts": {"database": "Europe PMC", "matches": matches, "scope": "开放正文片段，段号按本版正文顺序。",
                      "paragraphs": len(paragraphs), "sha256": sha256(data).hexdigest(), "basis": basis},
            "rows": rows, "omitted": matches - len(rows)}
