"""Manual public bibliography lookups. No workspace, model, free URL or API key."""

import json
import re
from time import monotonic
from typing import Literal

import httpx2
from pydantic import Field

from .db import Problem, now
from .literature import doi
from .models import Input

LIMIT = 15
MAX_BYTES = 2 * 1024 * 1024
PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
CROSSREF = "https://api.crossref.org/works"


class Lookup(Input):
    source: Literal["Europe PMC", "Crossref"]
    query: str = Field(min_length=2, max_length=400, pattern=r"^[^\x00-\x1f\x7f]+$")


def fetch(url, params):
    start = monotonic()
    try:
        with httpx2.stream(
            "GET",
            url,
            params=params,
            timeout=10,
            follow_redirects=False,
            headers={"Accept": "application/json", "User-Agent": "Spur-Research-Desktop"},
        ) as response:
            if response.status_code == 429:
                raise Problem("题录库访问频繁，请稍后再查。", 429)
            if response.status_code in (400, 422):
                raise Problem("题录库没有接受这个检索式，请检查字段和括号。", 422)
            response.raise_for_status()
            data = bytearray()
            for block in response.iter_bytes(32768):
                if monotonic() - start > 15 or len(data) + len(block) > MAX_BYTES:
                    raise Problem("题录过多或响应过慢，请缩小范围。", 502)
                data.extend(block)
        return json.loads(data)
    except (httpx2.HTTPError, OSError) as exc:
        raise Problem("暂时无法连接题录库。请重试，或导入 CSL JSON / RIS 文件。", 502) from exc


def clean(value, limit=500):
    if isinstance(value, list):
        value = value[0] if value else ""
    if not isinstance(value, str):
        return ""
    value = re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", " ", value)
    return " ".join(value.encode("utf-8", "replace").decode().split())[:limit]


def byline(authors):
    names = []
    if isinstance(authors, list):
        for person in authors[:20]:
            if isinstance(person, dict):
                name = clean(person.get("name")) or " ".join(
                    filter(None, (clean(person.get("given")), clean(person.get("family"))))
                )
                if name:
                    names.append(name)
        if len(authors) > 20:
            names.append("…")
    return clean(", ".join(names), 1000)


def record(row, pmc):
    title = clean(row.get("title"), 1600)
    identifier = doi(clean(row.get("doi" if pmc else "DOI")))
    if pmc:
        db, key = clean(row.get("source")), clean(row.get("id"))
        ref = f"{db}:{key}" if db and key else identifier
        authors = clean(row.get("authorString"), 1000)
        journal, year = clean(row.get("journalTitle")), clean(row.get("pubYear"))
        kind = clean(row.get("pubType"))
    else:
        ref = identifier
        authors = byline(row.get("author"))
        journal, kind = clean(row.get("container-title")), clean(row.get("type"))
        parts = row.get("issued", {}).get("date-parts")
        year = str(parts[0][0]) if parts and parts[0] else ""
    if not title or not ref:
        return None
    item = {"id": ref, "title": title, "source_type": kind}
    if identifier:
        item["DOI"] = identifier
    if journal:
        item["container-title"] = journal
    if authors:
        item["author"] = [{"literal": authors}]
    if re.fullmatch(r"[12][0-9]{3}", year):
        item["issued"] = {"date-parts": [[int(year)]]}
    return item


def preview(form: Lookup):
    pmc = form.source == "Europe PMC"
    try:
        if pmc:
            params = dict(query=form.query, resultType="lite", format="json", pageSize=LIMIT)
            data = fetch(PMC, params)
            count, rows = data["hitCount"], data["resultList"]["result"]
        else:
            params = {
                "query.bibliographic": form.query,
                "rows": LIMIT,
                "select": "DOI,title,author,issued,container-title,type",
            }
            data = fetch(CROSSREF, params)["message"]
            count, rows = data["total-results"], data["items"]
        if not isinstance(rows, list) or type(count) is not int or count < len(rows):
            raise ValueError
        items = []
        seen = set()
        for rank, row in enumerate(rows[:LIMIT], 1):
            item = record(row, pmc)
            if item and (key := item.get("DOI") or item["id"]) not in seen:
                seen.add(key)
                items.append({**item, "source_rank": rank})
        if count and not items:
            raise ValueError
    except (ValueError, KeyError, IndexError, RecursionError, TypeError, AttributeError) as exc:
        raise Problem("未能读到有效题录，请更改检索式或换一个题录库。", 502) from exc
    return {
        "search": {
            "source": form.source,
            "query": form.query,
            "retrieved_at": now(),
            "total": count,
            "returned": min(len(rows), LIMIT),
            "limit": LIMIT,
        },
        "items": items,
    }
