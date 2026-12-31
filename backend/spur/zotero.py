"""Researcher-initiated, read-only Zotero Web API v3 snapshots. No agent tool."""

import json
import os
import re
from time import monotonic
from typing import Annotated, Literal

import httpx2
from pydantic import Field

from . import materials
from .db import Problem, transaction
from .discovery import clean
from .models import Input

LIMIT = 15
KEY = r"^[A-Z0-9]{8}$"
ORIGIN = re.compile(r"^Zotero-([A-Z0-9]{8}-[a-f0-9]{8})-")
Component = Literal["citation", "fulltext", "annotations"]
SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Search(Input):
    query: str = Field(min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$")
    start: int = Field(default=0, ge=0, le=1000000)


class Version(Input):
    key: str = Field(pattern=KEY)
    version: int = Field(ge=0)


class Paper(Input):
    library: str = Field(pattern=r"^(users|groups)/[1-9][0-9]{0,15}$")
    paper: Version


class Selection(Paper):
    attachment: Version | None = None
    parts: list[Component] = Field(min_length=1, max_length=3)


class Import(Selection):
    checksums: dict[Component, SHA]


def get(route, params=None):
    # No URL, API key, path or redirect destination supplied by the renderer.
    secret = os.environ.get("ZOTERO_API_KEY", "").strip()
    if not secret:
        raise Problem("请在本机设置 ZOTERO_API_KEY，使用有读取权限的密钥，重启 Spur 后再试。", 422)
    start = monotonic()
    try:
        with httpx2.stream(
            "GET",
            "https://api.zotero.org/" + route,
            params=params,
            headers={"Zotero-API-Version": "3", "Zotero-API-Key": secret, "Accept": "application/json"},
            timeout=12,
            follow_redirects=False,
        ) as response:
            if response.status_code in (401, 403):
                raise Problem("Zotero 未授权读取，请核对本机密钥与文献库权限。", 403)
            if response.status_code == 404:
                raise Problem("未找到该版本或尚未同步全文。请在 Zotero 核对同步后重查。", 404)
            if response.status_code in (429, 503):
                raise Problem("Zotero 暂时限制访问，请稍后再查。", 429)
            if response.status_code != 200:
                raise Problem("Zotero 没有返回所选内容，请核对条目后重试。", 502)
            data = bytearray()
            for block in response.iter_bytes(32768):
                if monotonic() - start > 25 or len(data) + len(block) > materials.MAX_BYTES:
                    raise Problem("Zotero 内容过大或响应过慢，请缩小选择范围。", 413)
                data.extend(block)
            return json.loads(data), response.headers
    except (httpx2.HTTPError, OSError, ValueError, RecursionError) as exc:
        raise Problem("无法读取 Zotero，请核对网络和同步状态。", 502) from exc


def library():
    kind = os.environ.get("ZOTERO_LIBRARY_TYPE", "user").strip()
    key = os.environ.get("ZOTERO_LIBRARY_ID", "").strip()
    if kind == "user" and not key:
        info, _ = get("keys/current")
        key = str(info.get("userID", "")) if isinstance(info, dict) else ""
    if kind not in ("user", "group") or not re.fullmatch(r"[1-9][0-9]{0,15}", key):
        raise Problem("请核对 ZOTERO_LIBRARY_TYPE 和 ZOTERO_LIBRARY_ID，群组库须指定数字编号。", 422)
    return kind + "s/" + key


def record(item):
    if not (
        isinstance(item, dict)
        and isinstance(item.get("data"), dict)
        and type(item.get("version")) is int
        and re.fullmatch(KEY, str(item.get("key", "")))
    ):
        raise Problem("未能读取 Zotero 条目版本，请刷新后重试。", 502)
    return item["data"]


def summary(item):
    data = record(item)
    kind = data.get("itemType")
    return {
        "key": item["key"],
        "version": item["version"],
        "title": clean(data.get("title") or data.get("filename") or item["key"], 600),
        "date": clean(data.get("dateModified") if kind == "attachment" else data.get("date")),
        "author": clean((item.get("meta") or {}).get("creatorSummary")),
        "doi": clean(data.get("DOI")),
        "type": clean(data.get("contentType") or kind),
    }


def citation(paper, info):
    # Keep CSL title/author/year search usable. A library edit date is never a
    # publication year. Avoid copying private fields, tags or notes into a citation.
    data = paper["data"]
    authors = []
    for person in data.get("creators") or []:
        if not isinstance(person, dict) or person.get("creatorType") != "author":
            continue
        if name := clean(person.get("name")):
            authors.append({"literal": name})
        elif family := clean(person.get("lastName")):
            authors.append({"family": family, "given": clean(person.get("firstName"))})
    item = {
        "id": info["key"],
        "title": info["title"],
        "source_type": info["type"],
        "author": authors or ([{"literal": info["author"]}] if info["author"] else []),
        "DOI": info["doi"],
        "container-title": clean(data.get("publicationTitle")),
        "zotero_version": info["version"],
    }
    if date := info["date"]:
        item["issued"] = {"literal": date}
        if year := re.search(r"(?<!\d)([12]\d{3})(?!\d)", date):
            item["issued"]["date-parts"] = [[int(year[1])]]
    return item


def search(form: Search):
    base = library()
    items, headers = get(
        base + "/items/top",
        {
            "q": form.query,
            "qmode": "titleCreatorYear",
            "itemType": "-attachment || note || annotation",
            "limit": LIMIT,
            "start": form.start,
        },
    )
    if not isinstance(items, list):
        raise Problem("未能读取 Zotero 题录。", 502)
    papers = [
        summary(i)
        for i in items
        if record(i).get("itemType") not in ("attachment", "note", "annotation")
    ]
    end = form.start + len(items)
    total = headers.get("Total-Results", "")
    more = end < int(total) if total.isdecimal() else len(items) == LIMIT
    return {"library": base, "items": papers, "next_start": end if more and items else None}


def selected(base, ref, parent=None):
    item, _ = get(f"{base}/items/{ref.key}")
    data = record(item)
    if item["key"] != ref.key or item["version"] != ref.version or data.get("deleted"):
        raise Problem("Zotero 条目或附件已有变化。请重新检索并核对版本。")
    if parent:
        if data.get("itemType") != "attachment" or data.get("parentItem") != parent:
            raise Problem("附件不属于所选论文，请重新选择。")
    elif data.get("itemType") in ("attachment", "note", "annotation"):
        raise Problem("请选择论文主条目。")
    return item


def children(base, key, kind):
    result = []
    revision = None
    while True:
        page, headers = get(
            f"{base}/items/{key}/children", {"itemType": kind, "limit": 100, "start": len(result)}
        )
        stamp = headers.get("Last-Modified-Version")
        if revision is not None and revision != stamp:
            raise Problem("分页期间文献库发生变化，请重新预览。")
        revision = stamp
        if not isinstance(page, list) or any(
            record(i).get("itemType") != kind or i["data"].get("parentItem") != key for i in page
        ):
            raise Problem("Zotero 子条目与选择不符。", 502)
        result.extend(page)
        if len(result) > 1000 or len({i["key"] for i in result}) != len(result):
            raise Problem("子条目过多或分页重复，未导入不完整的材料。", 413)
        total = headers.get("Total-Results", "")
        if total.isdecimal() and int(total) <= len(result):
            break
        if len(page) < 100:
            if total.isdecimal():
                raise Problem("子条目未能完整读取，请稍后重试。", 502)
            break
    return sorted(result, key=lambda i: i["key"])


def verify(form):
    if library() != form.library:
        raise Problem("当前 Zotero 文献库发生变化，请重新检索。")
    return selected(form.library, form.paper)


def attachments(form: Paper):
    verify(form)
    return [summary(i) for i in children(form.library, form.paper.key, "attachment")]


def fulltext(base, attachment):
    result, headers = get(f"{base}/items/{attachment}/fulltext")
    if (
        not isinstance(result, dict)
        or not isinstance(result.get("content"), str)
        or not result["content"].strip()
    ):
        raise Problem("附件尚无可用的同步全文，请在 Zotero 核对索引。")
    coverage = "完整度未知"
    for attr, unit in (("Pages", "页"), ("Chars", "字符")):
        count, total = result.get("indexed" + attr), result.get("total" + attr)
        if type(count) is int and type(total) is int and total > 0:
            coverage = f"索引 {count}/{total} {unit}" + ("，仅部分内容" if count < total else "")
            break
    revision = headers.get("Last-Modified-Version", "未知")
    return f"同步索引版本 {revision} · {coverage}", result["content"]


def annotations(base, attachment):
    entries = children(base, attachment, "annotation")
    if not entries:
        raise Problem("这个附件没有已同步的原生批注。可取消批注后再预览。")
    lines = []
    for item in entries:
        data = record(item)
        page = clean(data.get("annotationPageLabel")) or "未知"
        text = data.get("annotationText") or "（无文字摘录）"
        comment = data.get("annotationComment") or "（无文字评论）"
        lines.append(f"{item['key']} v{item['version']} · 页 {page}\n摘录　{text}\n批注　{comment}")
    return f"{len(entries)} 条原生批注，仅含文字", "\n\n".join(lines)


def snapshots(form: Selection):
    if len(set(form.parts)) != len(form.parts) or (
        not form.attachment and set(form.parts) != {"citation"}
    ):
        raise Problem("请核对内容选择，全文和批注需要指定附件版本。", 422)
    paper = verify(form)
    info = summary(paper)
    key = info["key"]
    prefix = f"Zotero-{key}-{materials.digest(form.library.encode())[:8]}-"
    title = re.sub(r'[\\/:*?"<>|]', "-", info["title"])[:48].strip(" .")
    header = f"{info['title']}\n{info['author']} · {info['date']}\nDOI {info['doi'] or '未提供'}\nZotero {key} v{info['version']}"
    if "citation" in form.parts:
        yield (
            "citation",
            f"{prefix}题录-{title}.json",
            "题录",
            json.dumps(citation(paper, info), ensure_ascii=False, indent=2),
        )
    if set(form.parts) == {"citation"}:
        return
    attachment = summary(selected(form.library, form.attachment, key))
    header += f"\n附件 {attachment['key']} v{attachment['version']} · {attachment['title']}"
    for part, label, read in (("fulltext", "全文", fulltext), ("annotations", "批注", annotations)):
        if part in form.parts:
            note, body = read(form.library, attachment["key"])
            name = f"{prefix}{attachment['key']}-{label}-{title}.txt"
            yield part, name, note, f"{header}\n{note}\n\n{body}"
    # A changed attachment must not be attributed to the old metadata version.
    selected(form.library, form.attachment, key)
    selected(form.library, form.paper)


def collect(form):
    files = []
    for part, name, summary_text, text in snapshots(form):
        data = text.encode()
        if len(data) > materials.MAX_BYTES or len(text) > materials.MAX_TEXT or "\0" in text:
            raise Problem("所选材料过大或含无效字符，未导入。", 413)
        files.append(
            {
                "part": part,
                "name": name,
                "summary": summary_text,
                "sha256": materials.digest(data),
                "size": len(data),
                "excerpt": text[:600],
                "data": data,
            }
        )
    return files


def preview(form: Selection):
    return [{k: v for k, v in item.items() if k != "data"} for item in collect(form)]


def save(path, form: Import):
    files = collect(form)
    if {i["part"]: i["sha256"] for i in files} != form.checksums:
        raise Problem("预览后来源内容已变化，未导入。请重新核对。")
    with transaction(path) as db:
        return [materials.upload(db, item["name"], item["data"]) for item in files]
