"""Literal search over exactly one delivery's grants. The index contains no snippets."""

from typing import Literal

from pydantic import Field

from .db import Problem, encode, rows
from .literature import PAGE, PAGE_SIZE, Term
from .materials import digest, original
from .models import Id, Input


class Search(Input):
    terms: list[Term] = Field(
        default_factory=list,
        max_length=6,
        description="1 至 6 个原词或短语，不分大小写。省略或传 [] 只翻阅授权目录。",
    )
    match: Literal["any", "all"] = Field(
        default="any", description="任一词或所有词出现在同一版本的文件名或提取文本中。"
    )
    ids: list[Id] = Field(
        default_factory=list, max_length=12, description="只查指定版本，省略时查本轮附件和资料集。"
    )
    offset: int = Field(default=0, ge=0, le=268, description="按版本翻页，使用返回的 next_offset。")


def expression(words, match):
    # A detail=none index stores document membership, not positions. Require
    # a few necessary trigrams per word, then verify the whole literal below.
    tests = []
    for word in words:
        n = len(word) - 3
        if n < 0:
            if match == "any":
                return None
            continue
        grams = dict.fromkeys(word[i : i + 3] for i in (0, n // 2, n))
        tests.append("(" + " AND ".join('"' + g.replace('"', '""') + '"' for g in grams) + ")")
    return (" AND " if match == "all" else " OR ").join(tests) or None


def char_offset(text, folded, index):
    if len(folded) == len(text):
        return index
    # Some Unicode case folds expand to several code points. The reader
    # expects offsets into the unmodified extraction, including CR/LF.
    for position, char in enumerate(text):
        index -= len(char.casefold())
        if index < 0:
            return position
    return len(text)


def locate(item, terms, match):
    if not terms:
        return {"field": "catalog", "matched": []}
    text = item["extracted"]
    name = item["name"].casefold()
    folded = text.casefold()
    positions = {term: folded.find(word) for word, term in terms.items()}
    matched = [term for word, term in terms.items() if positions[term] >= 0 or word in name]
    if not matched or match == "all" and len(matched) < len(terms):
        return None
    index = min((i for i in positions.values() if i >= 0), default=None)
    if index is None:
        return {"field": "name", "matched": matched}
    pos = char_offset(text, folded, index)
    start = max(0, pos - 90)
    location = {
        "field": "text",
        "matched": matched,
        "start": start,
        "match_start": pos,
        "excerpt": text[start : start + 360],
        "line": text.count("\n", 0, pos) + 1,
    }
    if item["name"].lower().endswith(".pdf"):
        for page in PAGE.finditer(text, 0, pos + 1):
            location["page"] = int(page[1])
    return location


def search(db, form, ids):
    terms = {}
    for term in form.terms:
        terms.setdefault(term.casefold(), term)
    scope = rows(
        db,
        """SELECT m.id,m.name,m.sha256,i.seq,i.text_sha256
        FROM materials m LEFT JOIN indexed_materials i ON i.material_id=m.id
        WHERE m.id IN (SELECT value FROM json_each(?)) ORDER BY m.name,m.created_at DESC,m.id""",
        (encode(ids),),
    )
    if len(scope) != len(ids):
        raise Problem("授权材料已有变化，请重新核对。")
    candidates = None
    if query := expression(terms, form.match):
        # No global ranking, snippet or LIMIT before the authorization join.
        candidates = {
            r[0]
            for r in db.execute(
                """SELECT i.seq FROM indexed_materials i JOIN material_search ft ON ft.rowid=i.seq
            WHERE i.material_id IN (SELECT value FROM json_each(?)) AND material_search MATCH ?""",
                (encode(ids), query),
            )
        }
    hits = []
    for entry in scope:
        seq = entry.pop("seq")
        checksum = entry.pop("text_sha256")
        if seq is not None and candidates is not None and seq not in candidates:
            continue
        item = original(db, entry["id"]) if terms else entry
        if terms and checksum and digest(item["extracted"].encode()) != checksum:
            raise Problem("提取文本校验失败，请核对原件。")
        match = locate(item, terms, form.match)
        if match:
            hits.append({**entry, **match})
    hits.sort(key=lambda h: (-len(h["matched"]), h["field"] == "name"))
    end = form.offset + PAGE_SIZE
    return {
        "scope": scope,
        "scope_count": len(scope),
        "total_hits": len(hits),
        "results": hits[form.offset : end],
        "next_offset": end if end < len(hits) else None,
        "limits": "仅本轮获准版本。每版最多显示第一处正文命中，其他词可能在文件名或别处。请查阅原件核对上下文。"
        if terms
        else "仅列出授权目录，未读取正文。",
    }
