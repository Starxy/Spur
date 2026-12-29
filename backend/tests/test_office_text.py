import io
import zipfile

import pytest

from spur import desktop_folders, materials, office_text, skill_packages
from spur.db import Problem, transaction
from spur.workspace import workspace

from .test_api import make_client
from .test_skill_packages import FILES
from .test_skill_versions import ask, install
from .test_teams import invoke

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


@pytest.mark.parametrize(
    "suffix,parts,expected",
    [
        (".docx", {"word/document.xml": DOC}, "〔正文第 1 段〕 一段原话\n〔表 1 第 1 行〕 一号\t004"),
        (".pptx", SLIDES, "〔幻灯片 1〕\n第一\n〔幻灯片 2〕\n第二"),
        (
            ".xlsx",
            BOOK,
            "〔工作表 样本〕\nA3\t原文\nB3\t001\nC3\t=A1+B1 〔缓存值 7〕\nD3\t=2+3 〔无缓存值〕\nE3\tFALSE",
        ),
    ],
)
def test_same_bytes_from_source_and_skill_and_personal_output(paths, suffix, parts, expected):
    data = archive(parts)
    name = "样例" + suffix
    assert desktop_folders.allowed(name)
    assert suffix not in desktop_folders.EXPORT_TYPES
    material = materials.upload(paths.database, name, data)
    assert skill_packages.contents(name, data) == expected
    path = "references/" + name
    skill = install(paths, {**FILES, path: data})
    job = ask(paths, skill, tools=["write_output", "read_output"])
    assert invoke(job, "read_skill", id=skill["id"], path=path)["text"] == expected
    (workspace(paths, job.session) / "outputs" / name).write_bytes(data)
    receipt = invoke(job, "read_output", name=name)
    assert receipt["text"] == expected and receipt["sha256"] == material["sha256"]
    job.finish("done", answer="核对完成")
    with transaction(paths.database, write=False) as db:
        key = db.execute("SELECT id FROM artifacts WHERE name=?", (name,)).fetchone()[0]
    with make_client(paths) as client:
        original = client.get("/api/materials/" + material["id"]).json()
        assert original == client.get(f"/api/artifacts/{key}/preview").json()
        assert original["text"] == expected
        assert client.get(f"/api/artifacts/{key}/file").content == data
        with transaction(paths.database) as db:
            db.execute("UPDATE artifacts SET data=? WHERE id=?", (b"changed", key))
        assert client.get(f"/api/artifacts/{key}/preview").status_code == 409


def test_invalid_or_unreadable_entries_do_not_become_materials(paths):
    for parts in [
        {"word/document.xml": "<invalid>"},
        {"word/document.xml": "<!DOCTYPE text>" + DOC},
        {"word/document.xml": "<a><body/></a>"},
        {"word/no.xml": DOC},
    ]:
        with pytest.raises(Problem):
            materials.upload(paths.database, "资料.docx", archive(parts))
    with pytest.raises(Problem):
        materials.upload(paths.database, "资料.xlsx", b"other")
    with pytest.raises(Problem, match="过长"):
        office_text.extract(".xlsx", archive(BOOK), 12)
    external = {
        **BOOK,
        "xl/_rels/workbook.xml.rels": '<rels><rel Id="r7" TargetMode="External" Target="other"/></rels>',
    }
    with pytest.raises(Problem):
        materials.upload(paths.database, "资料.xlsx", archive(external))
    with transaction(paths.database, write=False) as db:
        assert not db.execute("SELECT count(*) FROM materials").fetchone()[0]
