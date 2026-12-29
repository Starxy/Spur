"""Create a new editable report or workbook. Standard library only."""

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree.ElementTree import Element, SubElement

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parts import OFFICE, SHEET, WORD, pack  # noqa: E402


def text(v, required=False):
    if not isinstance(v, str) or len(v) > 16000 or (required and not v.strip()):
        raise ValueError("文字为空、类型错误或内容过长。")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]", v):
        raise ValueError("文字包含不支持的控制字符。")
    return v


def filename(name):
    text(name, True)
    if not re.fullmatch(r"[\w\u4e00-\u9fff ·()（）-]{1,86}\.[a-zA-Z]+", name) or name != name.strip():
        raise ValueError("请使用不含目录的简短文件名。")
    if re.match(r"^(aux|con|nul|prn|com[0-9¹²³]|lpt[0-9¹²³]) *\.", name, re.I):
        raise ValueError("请更换保留文件名。")
    return name


def fields(obj, keys):
    if not isinstance(obj, dict) or set(obj) - set(keys):
        raise ValueError("请核对配置项的名称和格式。")


def rows(data, limit):
    if not isinstance(data, list) or not 1 <= len(data) <= 5000:
        raise ValueError("请提供 1 到 5000 行。")
    if not isinstance(data[0], list) or not 1 <= len(data[0]) <= limit:
        raise ValueError("请核对表头或列数。")
    headings = [text(h, True).strip().casefold() for h in data[0]]
    if len(set(headings)) != len(headings):
        raise ValueError("表头有重复。")
    for row in data:
        if not isinstance(row, list) or len(row) != len(headings):
            raise ValueError("各行列数须与表头一致。")
        for v in row:
            if v is not None and not isinstance(v, (bool, Decimal)):
                text(v)
    return len(headings)


def wp(parent, tag, **attrs):
    return SubElement(parent, "w:" + tag, {"w:" + k: str(v) for k, v in attrs.items()})


def paragraph(parent, value, style="Normal"):
    p = wp(parent, "p")
    wp(wp(p, "pPr"), "pStyle", val=style)
    run = wp(p, "r")
    for i, line in enumerate(text(value).split("\n")):
        if i:
            wp(run, "br")
        t = wp(run, "t")
        t.set("xml:space", "preserve")
        t.text = line


def report(data):
    fields(data, ("file", "title", "subtitle", "sections"))
    styles = Element("w:styles", {"xmlns:w": WORD})
    for name, label, size, color, bold, before, after in [
        ("Normal", "Normal", 22, "253545", False, 0, 120),
        ("Title", "Title", 42, "153745", True, 80, 130),
        ("Secondary", "Subtitle", 19, "526674", False, 0, 150),
        ("Heading1", "heading 1", 29, "12655C", True, 230, 115),
        ("TableHeader", "Table header", 20, "FFFFFF", True, 55, 55),
        ("TableText", "Table text", 20, "253545", False, 55, 55),
    ]:
        style = wp(styles, "style", type="paragraph", styleId=name)
        if name == "Normal":
            style.set("w:default", "1")
        wp(style, "name", val=label)
        p = wp(style, "pPr")
        if name in ("Heading1", "Title"):
            wp(p, "keepNext")
        wp(p, "spacing", before=before, after=after, line="330", lineRule="auto")
        if name == "Heading1":
            wp(p, "outlineLvl", val=0)
        r = wp(style, "rPr")
        wp(r, "rFonts", ascii="Calibri", hAnsi="Calibri", eastAsia="Microsoft YaHei")
        if bold:
            wp(r, "b")
        wp(r, "color", val=color)
        wp(r, "sz", val=size)
    doc = Element("w:document", {"xmlns:w": WORD})
    body = wp(doc, "body")
    paragraph(body, text(data["title"], True), "Title")
    if data.get("subtitle"):
        paragraph(body, data["subtitle"], "Secondary")
    if not isinstance(data["sections"], list) or not 1 <= len(data["sections"]) <= 100:
        raise ValueError("请提供 1 到 100 个段落组。")
    cell_count = 0
    for section in data["sections"]:
        fields(section, ("title", "paragraphs", "table"))
        if section.get("title"):
            paragraph(body, section["title"], "Heading1")
        lines = section.get("paragraphs", [])
        if not isinstance(lines, list) or (not lines and "table" not in section):
            raise ValueError("每节都需正文或表格。")
        for line in lines:
            paragraph(body, text(line, True))
        if "table" in section:
            table = section["table"]
            n = rows(table, 8)
            cell_count += len(table) * n
            if cell_count > 4500:
                raise ValueError("请将长表另存为工作簿。")
            t = wp(body, "tbl")
            props = wp(t, "tblPr")
            wp(props, "tblW", w=9200, type="dxa")
            grid = wp(t, "tblGrid")
            for _ in range(n):
                wp(grid, "gridCol", w=9200 // n)
            for i, row in enumerate(table):
                tr = wp(t, "tr")
                if not i:
                    wp(wp(tr, "trPr"), "tblHeader")
                for v in row:
                    tc = wp(tr, "tc")
                    cp = wp(tc, "tcPr")
                    wp(cp, "tcW", w=9200 // n, type="dxa")
                    wp(
                        cp,
                        "shd",
                        val="clear",
                        fill="12655C" if not i else "EAF4F2" if i % 2 else "F5F8F9",
                    )
                    paragraph(tc, "" if v is None else str(v), "TableText" if i else "TableHeader")
            paragraph(body, "")
    page = wp(body, "sectPr")
    wp(page, "pgSz", w=11906, h=16838)
    wp(page, "pgMar", top=1270, bottom=1270, left=1350, right=1350, header=650, footer=650, gutter=0)
    return pack(
        {
            "word/document.xml": ("wordprocessingml.document.main", doc),
            "word/styles.xml": ("wordprocessingml.styles", styles),
        },
        [("styles", "styles.xml")],
    )


def sheet_style():
    root = Element("styleSheet", xmlns=SHEET)
    fonts = SubElement(root, "fonts", count="2")
    for color in ("243C4B", "FFFFFF"):
        font = SubElement(fonts, "font")
        if color == "FFFFFF":
            SubElement(font, "b")
        SubElement(font, "sz", val="11")
        SubElement(font, "color", rgb="FF" + color)
        SubElement(font, "name", val="Microsoft YaHei")
    fills = SubElement(root, "fills", count="4")
    for kind in ("none", "gray125", "12655C", "EAF4F2"):
        pat = SubElement(
            SubElement(fills, "fill"), "patternFill", patternType="solid" if len(kind) == 6 else kind
        )
        if len(kind) == 6:
            SubElement(pat, "fgColor", rgb="FF" + kind)
    SubElement(SubElement(root, "borders", count="1"), "border")
    base = {"numFmtId": "0", "fontId": "0", "fillId": "0", "borderId": "0"}
    SubElement(SubElement(root, "cellStyleXfs", count="1"), "xf", base)
    formats = SubElement(root, "cellXfs", count="3")
    for style in (0, 2, 3):
        attrs = {**base, "xfId": "0", "fillId": str(style), "fontId": "1" if style == 2 else "0"}
        fmt = SubElement(formats, "xf", attrs, applyAlignment="1", applyFont="1", applyFill="1")
        SubElement(fmt, "alignment", vertical="center", wrapText="1")
    SubElement(
        SubElement(root, "cellStyles", count="1"), "cellStyle", name="Normal", xfId="0", builtinId="0"
    )
    return root


def col(index):
    return chr(64 + index) if index <= 26 else "A" + chr(64 + index - 26)


def width(value):
    return sum(2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1 for ch in str(value))


def sheet(tab):
    fields(tab, ("name", "widths", "rows"))
    table = tab["rows"]
    n = rows(table, 32)
    widths = tab.get("widths")
    if widths is None:
        widths = [max(13, min(48, max(map(width, c)) + 5)) for c in zip(*table, strict=True)]
    if (
        not isinstance(widths, list)
        or len(widths) != n
        or not all(type(w) in (int, Decimal) and 6 <= w <= 80 for w in widths)
    ):
        raise ValueError("列宽应为 6 到 80，每列均需指定。")
    doc = Element("worksheet", xmlns=SHEET)
    ref = f"A1:{col(n)}{len(table)}"
    SubElement(doc, "dimension", ref=ref)
    view = SubElement(SubElement(doc, "sheetViews"), "sheetView", workbookViewId="0", showGridLines="0")
    SubElement(view, "pane", ySplit="1", topLeftCell="A2", activePane="bottomLeft", state="frozen")
    cols = SubElement(doc, "cols")
    for i, w in enumerate(widths, 1):
        SubElement(cols, "col", min=str(i), max=str(i), width=str(w), customWidth="1")
    body = SubElement(doc, "sheetData")
    for i, row in enumerate(table, 1):
        tr = SubElement(body, "row", r=str(i))
        if i == 1:
            tr.set("ht", "27")
            tr.set("customHeight", "1")
        for j, v in enumerate(row, 1):
            c = SubElement(tr, "c", r=col(j) + str(i), s="1" if i == 1 else "0" if i % 2 else "2")
            if v is None:
                continue
            if isinstance(v, str):
                c.set("t", "inlineStr")
                SubElement(SubElement(c, "is"), "t", {"xml:space": "preserve"}).text = v
            elif isinstance(v, bool):
                c.set("t", "b")
                SubElement(c, "v").text = "1" if v else "0"
            else:
                if not v.is_finite() or len(v.as_tuple().digits) > 15 or not -307 <= v.adjusted() <= 307:
                    raise ValueError("请将过长的数字编号另存为文本。")
                SubElement(c, "v").text = str(v)
    SubElement(doc, "autoFilter", ref=ref)
    return doc


def workbook(data):
    fields(data, ("file", "sheets"))
    entries = data["sheets"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 12:
        raise ValueError("请提供 1 到 12 张工作表。")
    book = Element("workbook", {"xmlns": SHEET, "xmlns:r": OFFICE})
    tabs = SubElement(book, "sheets")
    parts = {
        "xl/workbook.xml": ("spreadsheetml.sheet.main", book),
        "xl/styles.xml": ("spreadsheetml.styles", sheet_style()),
    }
    seen = set()
    links = []
    cells = 0
    for i, tab in enumerate(entries, 1):
        name = text(tab["name"], True)
        if (
            name.casefold() in seen
            or len(name) > 31
            or re.search(r"[\\/?*\[\]:]", name)
            or name.strip("'") != name
        ):
            raise ValueError("工作表名称重复或不合法。")
        seen.add(name.casefold())
        cells += sum(len(r) for r in tab["rows"])
        if cells > 40000:
            raise ValueError("请将超过 40000 格的工作簿拆分。")
        part = f"worksheets/sheet{i}.xml"
        parts["xl/" + part] = ("spreadsheetml.worksheet", sheet(tab))
        links.append(("worksheet", part))
        SubElement(tabs, "sheet", {"r:id": f"rId{i}"}, name=name, sheetId=str(i))
    return pack(parts, [*links, ("styles", "styles.xml")])


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("配置里有重复的字段。")
    return dict(pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="delivery.json")
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    name = filename(args.config)
    if not name.lower().endswith(".json"):
        raise ValueError("配置必须是 JSON 文件。")
    out = Path("outputs")
    out.mkdir(exist_ok=True)
    config = out / name
    if not config.exists():
        (config,) = [p for p in Path("inputs").iterdir() if re.sub("^[a-f0-9]{32}_", "", p.name) == name]
    raw = config.read_bytes()
    if len(raw) > 2000000:
        raise ValueError("配置过大，请拆分。")
    data = json.loads(
        raw.decode("utf-8-sig"), parse_float=Decimal, parse_int=Decimal, object_pairs_hook=unique
    )
    target = out / filename(data["file"])
    builder = {".docx": report, ".xlsx": workbook}.get(target.suffix.lower())
    if not builder:
        raise ValueError("输出限 .docx、.xlsx。")
    blob = builder(data)
    if len(blob) > 8 * 1024 * 1024:
        raise ValueError("文档过大，请拆分。")
    if args.replace:
        with NamedTemporaryFile(dir=out, delete=False) as tmp:
            draft = Path(tmp.name)
            tmp.write(blob)
        try:
            os.replace(draft, target)
        finally:
            draft.unlink(missing_ok=True)
    else:
        with target.open("xb") as f:
            f.write(blob)
    print(
        json.dumps(
            {
                "file": target.name,
                "size": len(blob),
                "sha256": hashlib.sha256(blob).hexdigest(),
                "config_sha256": hashlib.sha256(raw).hexdigest(),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except (
        ArithmeticError,
        KeyError,
        AttributeError,
        ValueError,
        TypeError,
        OSError,
        RecursionError,
    ) as exc:
        raise SystemExit(f"未生成新文档。请核对文件名和配置。{exc}") from None
