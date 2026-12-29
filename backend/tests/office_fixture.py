"""Small synthetic document parts for reader and UI tests."""

import io
import zipfile

DOC = """<w:document xmlns:w="urn:word"><w:body>
<w:p><w:r><w:t>一段</w:t></w:r><w:r><w:t>原话</w:t></w:r></w:p>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>一号</w:t></w:r></w:p></w:tc>
<w:tc><w:p><w:r><w:t>004</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
</w:body></w:document>"""
BOOK = {
    "xl/workbook.xml": '<workbook xmlns:r="urn:r"><sheets><sheet name="样本" r:id="r7"/></sheets></workbook>',
    "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="r7" Target="/xl/worksheets/s2.xml"/></Relationships>',
    "xl/sharedStrings.xml": "<sst><si><r><t>原</t></r><r><t>文</t></r></si></sst>",
    "xl/worksheets/s2.xml": """<worksheet><sheetData><row>
    <c r="A3" t="s"><v>0</v></c><c r="B3" t="inlineStr"><is><t>001</t></is></c>
    <c r="C3"><f>A1+B1</f><v>7</v></c><c r="D3"><f>2+3</f></c><c r="E3" t="b"><v>0</v></c>
    </row></sheetData></worksheet>""",
}
SLIDES = {
    "ppt/presentation.xml": '<p xmlns:r="urn:r"><sldIdLst><sldId r:id="b"/><sldId r:id="a"/></sldIdLst></p>',
    "ppt/_rels/presentation.xml.rels": '<rels><rel Target="slides/slide1.xml" Id="a"/><rel Target="slides/slide2.xml" Id="b"/></rels>',
    "ppt/slides/slide1.xml": "<slide><p><t>第二</t></p></slide>",
    "ppt/slides/slide2.xml": "<slide><p><t>第一</t></p></slide>",
    "ppt/notesSlides/notesSlide1.xml": "<notes><p><t>备注</t></p></notes>",
}


def archive(parts):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data.encode("utf-8"))
    return buffer.getvalue()
