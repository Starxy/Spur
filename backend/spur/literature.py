"""Search the granted editions only. A bibliography hit never stands in for an article."""

import json
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from .db import Problem
from .models import Id, Input

PAGE = re.compile(r"(?m)^〔第 (\d{1,3}) 页〕\n")
PAGE_SIZE = 8
MAX_RECORDS = 5000
Term = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")]


class Search(Input):
    terms: list[Term] = Field(
        min_length=1,
        max_length=6,
        description="用数组传 1 至 6 个原词或短语，每项 1 至 80 个字符，忽略大小写。更多词请分批查。",
    )
    match: Literal["any", "all"] = Field(
        default="any", description="同一条 CSL/RIS 题录、同一 PDF 页或同一份纯文本内命中任一词或全部词。"
    )
    ids: list[Id] = Field(
        default_factory=list,
        max_length=12,
        description="限定至多 12 个版本。省略时查随附材料，资料集版本须指定 id。",
    )
    offset: int = Field(default=0, ge=0, le=100000, description="下一批用返回的 next_offset。")


def string(value):
    return value if isinstance(value, str) else ""


def doi(value):
    raw = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value.strip(), flags=re.I)
    return raw.lower() if re.fullmatch(r"10\.[0-9]{4,9}/\S{1,200}", raw) else ""


def csl_items(text):
    """Keep offsets in the uploaded text, including escapes and formatting."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise Problem("不是完整的 JSON。") from exc
    decoder = json.JSONDecoder()
    whitespace = re.compile(r"\s*")
    start = whitespace.match(text).end()
    if isinstance(data, dict):
        if "items" not in data:
            yield start, len(text.rstrip()), data
            return
        data = data["items"]
        # An export wrapper may itself contain arrays or lookalike strings.
        # Scan its top-level properties with the JSON decoder, not a substring search.
        pos = whitespace.match(text, start + 1).end()
        while text[pos] != "}":
            key, end = decoder.raw_decode(text, pos)
            pos = whitespace.match(text, whitespace.match(text, end).end() + 1).end()
            if key == "items":
                start = pos
            _, end = decoder.raw_decode(text, pos)
            pos = whitespace.match(text, end).end()
            if text[pos] == ",":
                pos = whitespace.match(text, pos + 1).end()
    if not isinstance(data, list) or not data or len(data) > MAX_RECORDS:
        raise Problem("需要 1 至 5000 条 CSL JSON 题录。")
    pos = start + 1
    for item in data:
        start = whitespace.match(text, pos).end()
        _, end = decoder.raw_decode(text, start)
        yield start, end, item
        pos = whitespace.match(text, end).end() + 1


def csl_records(text):
    for start, end, item in csl_items(text):
        if not isinstance(item, dict) or not string(item.get("title")).strip():
            raise Problem("存在没有标题的记录，未按题录检索。")
        people = item.get("author")
        authors = []
        if isinstance(people, list):
            for person in people:
                if isinstance(person, dict):
                    authors.append(
                        string(person.get("literal"))
                        or " ".join(string(person.get(k)) for k in ("given", "family")).strip()
                    )
        issued = item.get("issued")
        parts = issued.get("date-parts") if isinstance(issued, dict) else None
        date = (
            parts[0][0]
            if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]
            else ""
        )
        yield (
            start,
            end,
            {
                "title": item["title"],
                "author": ", ".join(authors),
                "year": str(date) if type(date) in (int, str) else "",
                "doi": string(item.get("DOI") or item.get("doi")),
                "abstract": string(item.get("abstract") or item.get("abstractNote")),
                "journal": string(item.get("container-title")),
            },
        )


def ris_records(text):
    fields = {
        "TI": "title",
        "T1": "title",
        "AU": "author",
        "A1": "author",
        "AB": "abstract",
        "N2": "abstract",
        "PY": "year",
        "Y1": "year",
        "DO": "doi",
        "JO": "journal",
        "T2": "journal",
    }
    record = None
    count = 0
    previous = None
    start = end = 0
    for raw in text.splitlines(keepends=True):
        pos = end
        end += len(raw)
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        match = re.match(r"^([A-Z0-9]{2})  -\s?(.*)$", line)
        if not match:
            if record is not None and previous:
                # Some exports start the value on the line after an empty tag.
                record.setdefault(previous, []).append(line.strip())
            continue
        tag, value = match.groups()
        previous = fields.get(tag)
        if tag == "TY" and record is None:
            start = pos
            record = {}
        elif record is None or tag == "TY":
            raise Problem("请检查 RIS 的 TY 和 ER 记录边界。")
        elif tag == "ER":
            count += 1
            if count > MAX_RECORDS or not record.get("title"):
                raise Problem("需要带标题的 RIS 题录，最多 5000 条。")
            yield start, pos + len(line), {key: " ".join(values) for key, values in record.items()}
            record = None
        elif previous and value.strip():
            record.setdefault(previous, []).append(value.strip())
    if record is not None or not count:
        raise Problem("没有完整的 RIS 题录，请核对文件末尾的 ER 标记。")


def records(item):
    suffix = Path(item["name"]).suffix.lower()
    text = item["extracted"]
    if suffix in (".ris", ".json"):
        reader = ris_records if suffix == ".ris" else csl_records
        # Validate the entire export before announcing any coverage.
        try:
            bibliography = list(reader(text))
            for index, (start, end, fields) in enumerate(bibliography, 1):
                for value in fields.values():
                    if "\0" in value:
                        raise Problem("题录含无效字符，请检查导出文件。")
                    value.encode()
                yield (
                    {
                        "record": index,
                        "record_start": start,
                        "record_end": end,
                        "kind": "bibliography",
                    },
                    fields,
                )
        except UnicodeError as exc:
            raise Problem("题录含无效字符，请检查导出文件。") from exc
    elif suffix == ".pdf":
        markers = list(PAGE.finditer(text))
        for i, marker in enumerate(markers):
            end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
            yield (
                {"page": int(marker[1]), "start": marker.end(), "kind": "text"},
                {"text": text[marker.end() : end]},
            )
    elif suffix in (".md", ".txt", ".tex", ".bib"):
        yield {"start": 0, "kind": "text"}, {"text": text}
    else:
        raise Problem("不是可检索的文献或文本格式。")


def hit(where, fields, terms):
    matches = []
    by_field = {}
    positions = {}
    for term, pattern in terms:
        for key, value in fields.items():
            if found := pattern.search(value):
                if term not in matches:
                    matches.append(term)
                positions[key] = min(found.start(), positions.get(key, found.start()))
                by_field.setdefault(key, []).append(term)
    if not matches:
        return
    field, position = min(positions.items(), key=lambda pair: (pair[0] != "title", pair[1]))
    start = max(position - 90, 0)
    result = {
        **where,
        "matched": matches,
        "field": field,
        "excerpt": fields[field][start : start + 320],
    }
    if "start" in where:
        result["start"] += start
        result["line"] = fields[field].count("\n", 0, position) + 1
    else:
        result["has_abstract"] = bool(fields.get("abstract", "").strip())
        result["matched_fields"] = by_field
        # When title and abstract terms are split, keep both visible. A title
        # match alone gives no reason to treat it as evidence of the outcome.
        if "abstract" in by_field and field != "abstract":
            abstract = fields["abstract"]
            start = max(positions["abstract"] - 90, 0)
            result["abstract_excerpt"] = abstract[start : start + 320]
        result.update(
            {key: fields[key][:240] for key in ("title", "author", "journal", "year") if fields.get(key)}
        )
        if value := doi(fields.get("doi", "")):
            result["doi"] = value
    return result


def search(form, sources):
    terms = [(word, re.compile(re.escape(word), re.I)) for word in dict.fromkeys(form.terms)]
    hits = []
    scope = []
    for item in sources:
        info = {key: item[key] for key in ("id", "name", "sha256")}
        scope.append(info)
        collected = []
        count = 0
        try:
            for where, fields in records(item):
                count += 1
                result = hit(where, fields, terms)
                if not result or form.match == "all" and len(result["matched"]) != len(terms):
                    continue
                collected.append({"id": item["id"], **result})
        except Problem as exc:
            info["skipped"] = str(exc)
            continue
        info.update(searched=count, matched=len(collected))
        hits.extend(collected)

    hits.sort(key=lambda v: (-len(v["matched"]), v["field"] != "title"))
    page = hits[form.offset : form.offset + PAGE_SIZE]
    # Keep copies visible. A shared identifier can hide discrepant abstracts.
    copies = {}
    for item in hits:
        if identifier := item.get("doi"):
            copies[identifier] = copies.get(identifier, 0) + 1
    for item in page:
        if "doi" in item:
            item["same_doi_hits"] = copies[item["doi"]]
    records_found = [item for item in hits if "record" in item]
    return {
        "scope": scope,
        "total_hits": len(hits),
        "distinct_dois": len(copies),
        "bibliography_hits": {
            "total": len(records_found),
            "with_abstract": sum(h["has_abstract"] for h in records_found),
            "without_doi": sum("doi" not in h for h in records_found),
        },
        "results": page,
        "next_offset": form.offset + PAGE_SIZE if form.offset + PAGE_SIZE < len(hits) else None,
        "limits": "仅搜索所列本机版本。命中按 CSL/RIS 题录、文本文件或 PDF 页计。"
        "同 DOI 保留各版，不同 DOI 不能证明研究相互独立。题录、摘要不能代替全文。"
        + (
            "BibTeX 按整份文件匹配，命中词可能来自不同条目。"
            if any(s["name"].lower().endswith(".bib") for s in scope)
            else ""
        ),
    }
