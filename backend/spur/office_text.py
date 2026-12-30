"""Bounded text view of ordinary Open XML documents. Never launch Office or follow external links."""

import io
import posixpath
import re
import zipfile
import zlib
from xml.etree import ElementTree as ET
from xml.parsers import expat
from xml.sax.saxutils import escape

from .db import Problem

FORMATS = {".docx", ".pptx", ".xlsx"}
MAX_XML = 12 * 1024 * 1024
MAX_PARTS = 1600


class Parts:
    def __init__(self, archive):
        self.archive = archive
        info = archive.infolist()
        if len(info) > MAX_PARTS or sum(x.file_size for x in info) > 48 * 1024 * 1024:
            raise Problem("Office 包含的文件过多或解压后过大，请拆分。", 413)
        self.names = {x.filename for x in info}
        if any(x.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for x in info):
            raise Problem("请使用标准 ZIP 压缩的 Office 文件。", 422)
        if len(self.names) != len(info) or any(x.flag_bits & 1 for x in info):
            raise Problem("请使用未加密且无重名部件的 Office 文件。", 422)
        self.remaining = 250000

    def xml(self, name):
        entry = self.archive.getinfo(name)
        if entry.file_size > MAX_XML:
            raise Problem("单个 Office 数据表或正文过大，请拆分。", 413)
        raw = self.archive.read(entry).decode("utf-8-sig")
        if "\0" in raw or "<!DOCTYPE" in raw or "<!ENTITY" in raw:
            raise Problem("不支持带外部声明或特殊编码的 Office 文档。", 422)
        parser = ET.XMLPullParser(events=("start",))
        root = None
        for i in range(0, len(raw), 32768):
            parser.feed(raw[i : i + 32768])
            for _, element in parser.read_events():
                if root is None:
                    root = element
                self.remaining -= 1
                if self.remaining < 0:
                    raise Problem("Office 文字或单元格过多，请拆分。", 413)
        parser.close()
        if root is None:
            raise ValueError
        return root

    def ordered(self, folder, manifest, selector):
        """Use relationship order, not lexical file order (slide10 precedes slide2)."""
        links = {
            rel.attrib["Id"]: rel.attrib["Target"]
            for rel in self.xml(f"{folder}/_rels/{manifest}.rels")
            if rel.get("TargetMode", "Internal") == "Internal"
        }
        for item in self.xml(f"{folder}/{manifest}").findall(selector):
            rid = next(v for k, v in item.items() if k.endswith("}id"))
            path = posixpath.normpath(posixpath.join(folder, links[rid])).lstrip("/")
            if not path.startswith(folder + "/") or not path.endswith(".xml"):
                raise ValueError
            yield item, self.xml(path)


def paragraph(node):
    text = []
    for e in node.iter():
        kind = e.tag.rsplit("}", 1)[-1]
        if kind == "t":
            text.append(e.text or "")
        elif kind == "tab":
            text.append("\t")
        elif kind in ("br", "cr"):
            text.append("\n")
    return "".join(text).strip()


def word(parts):
    body = parts.xml("word/document.xml").find("{*}body")
    if body is None:
        raise ValueError
    i = j = 0
    for block in body:
        kind = block.tag.rsplit("}", 1)[-1]
        if kind == "p":
            i += 1
            if value := paragraph(block):
                yield f"〔正文第 {i} 段〕 {value}"
        elif kind == "tbl":
            j += 1
            for rownum, row in enumerate(block.findall("{*}tr"), 1):
                cells = [
                    " ".join(filter(None, map(paragraph, c.findall(".//{*}p"))))
                    for c in row.findall("{*}tc")
                ]
                if any(cells):
                    yield f"〔表 {j} 第 {rownum} 行〕 " + "\t".join(cells)


def slides(parts):
    for i, (_, slide) in enumerate(parts.ordered("ppt", "presentation.xml", "{*}sldIdLst/{*}sldId"), 1):
        lines = list(filter(None, map(paragraph, slide.findall(".//{*}p"))))
        if lines:
            yield f"〔幻灯片 {i}〕\n" + "\n".join(lines)


def cell_value(cell, strings):
    kind = cell.get("t")
    raw = cell.findtext("{*}v", "")
    if kind == "s" and raw:
        if not raw.isascii() or not raw.isdecimal():
            raise ValueError
        raw = strings[int(raw)]
    elif kind == "inlineStr":
        raw = "".join(t.text or "" for t in cell.findall(".//{*}t"))
    elif kind == "b" and raw in ("0", "1"):
        raw = "TRUE" if raw == "1" else "FALSE"
    formula = cell.find("{*}f")
    if formula is not None:
        expr = "=" + formula.text if formula.text else "共享公式"
        return f"{expr} 〔缓存值 {raw}〕" if raw else f"{expr} 〔无缓存值〕"
    return raw


def workbook(parts):
    strings = []
    if "xl/sharedStrings.xml" in parts.names:
        strings = [
            "".join(t.text or "" for t in item.findall(".//{*}t"))
            for item in parts.xml("xl/sharedStrings.xml").findall("{*}si")
        ]
    for tab, sheet in parts.ordered("xl", "workbook.xml", "{*}sheets/{*}sheet"):
        hidden = "（隐藏）" if tab.get("state", "visible") != "visible" else ""
        title = f"〔工作表 {tab.attrib['name']}{hidden}〕"
        for row in sheet.findall("{*}sheetData/{*}row"):
            for cell in row.findall("{*}c"):
                value = cell_value(cell, strings)
                if not value.strip():
                    continue
                if title:
                    yield title
                    title = ""
                yield cell.attrib["r"] + "\t" + value


def extract(ext, data, limit):
    content = []
    used = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            parts = Parts(archive)
            reader = {".docx": word, ".xlsx": workbook, ".pptx": slides}[ext]
            for text in reader(parts):
                used += len(text) + 1
                if used > limit:
                    raise Problem("Office 文字过长，请拆分后导入。", 413)
                content.append(text)
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        IndexError,
        StopIteration,
        zipfile.BadZipFile,
        ET.ParseError,
        zlib.error,
        OverflowError,
        EOFError,
        LookupError,
    ) as exc:
        raise Problem("无法提取这份二进制文档的文字，请使用普通、未加密的 Office 文件。", 422) from exc
    if not content:
        raise Problem("未提取到可读的 Office 正文。图片、扫描件请先转成文字。", 422)
    return "\n".join(content)


def paragraph_spans(raw):
    """Locate ordinary text runs without reserializing namespaces or layout XML."""
    if len(raw) > MAX_XML or b"\0" in raw or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise Problem("该 Office 部件不支持编辑。")
    raw.decode("utf-8-sig")
    parser = expat.ParserCreate("UTF-8", "}")
    paragraphs = []
    runs = []
    text = []
    start_index = None

    def opened(name, _attrs):
        nonlocal start_index
        kind = name.rsplit("}", 1)[-1]
        if kind in ("p", "tab", "br", "cr") and runs:
            paragraphs.append(runs.copy())
            runs.clear()
        if kind == "t":
            start_index = parser.CurrentByteIndex
            text.clear()

    def closed(name):
        nonlocal start_index
        kind = name.rsplit("}", 1)[-1]
        if kind == "p" and runs:
            paragraphs.append(runs.copy())
            runs.clear()
        if kind == "t" and start_index is not None:
            end = parser.CurrentByteIndex
            begin = raw.find(b">", start_index, end) + 1
            tag = raw[start_index:begin]
            if (
                text
                and tag
                and tag.count(b'"') % 2 == 0
                and tag.count(b"'") % 2 == 0
                and b"<" not in raw[begin:end]
            ):
                runs.append((begin, end, "".join(text)))
            start_index = None
            text.clear()

    def characters(value):
        if start_index is not None:
            text.append(value)

    parser.StartElementHandler = opened
    parser.EndElementHandler = closed
    parser.CharacterDataHandler = characters
    parser.Parse(raw, True)
    return paragraphs


def patch_runs(runs, old, new):
    text = "".join(value for _, _, value in runs)
    index = text.find(old)
    if index == -1:
        return []
    end = index + len(old)
    offset = 0
    changes = []
    for start, stop, value in runs:
        if offset < end and offset + len(value) > index:
            before = value[: max(0, index - offset)]
            after = value[max(0, end - offset) :]
            revised = before + (new if not changes else "") + after
            changes.append((start, stop, escape(revised).encode("utf-8")))
        offset += len(value)
    return changes


def replace_span(ext, data, old, new):
    """Replace one visible phrase, keeping all surrounding XML and other parts intact."""
    if any(c in old + new for c in "\r\n\t"):
        raise Problem("Word 和幻灯片请一次修改一段内的文字。")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as source:
            parts = Parts(source)
            if any(
                name.lower().startswith("_xmlsignatures/") or name.lower().endswith("vbaproject.bin")
                for name in parts.names
            ):
                raise Problem("带签名或宏的文档仅支持读取。")
            names = (
                ["word/document.xml"]
                if ext == ".docx"
                else [n for n in parts.names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
            )
            edits = []
            for name in names:
                raw = source.read(name)
                for runs in paragraph_spans(raw):
                    if changes := patch_runs(runs, old, new):
                        edits.append((name, raw, changes))
            if len(edits) != 1:
                raise Problem("未能定位唯一的正文片段，请缩短原文或另存修改建议。")
            target, raw, changes = edits[0]
            updated = io.BytesIO()
            offset = 0
            for first, last, value in changes:
                updated.write(raw[offset:first])
                updated.write(value)
                offset = last
            updated.write(raw[offset:])
            result = io.BytesIO()
            with zipfile.ZipFile(result, "w") as output:
                output.comment = source.comment
                for entry in source.infolist():
                    value = updated.getvalue() if entry.filename == target else source.read(entry)
                    output.writestr(entry, value)
            return result.getvalue()
    except (
        OSError,
        ValueError,
        KeyError,
        RuntimeError,
        zipfile.BadZipFile,
        expat.ExpatError,
        zlib.error,
        EOFError,
    ) as exc:
        raise Problem("未能安全修改 Office 文档，已保留原件。") from exc
