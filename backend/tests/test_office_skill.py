import hashlib
import io
import json
import subprocess
import sys
import zipfile

import pytest

from spur.materials import document_text
from spur.starters import package

from .test_method_scripts import prepare


def run(paths, skill, *args):
    return subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-S",
            "-X",
            "utf8",
            str(skill / "scripts/build.py"),
            "--config",
            "example.json",
            *args,
        ],
        cwd=paths.root,
        timeout=10,
        encoding="utf-8",
        capture_output=True,
    )


@pytest.mark.parametrize("name", ["book", "report"])
def test_sample_is_reproducible_and_re_readable(paths, name):
    source = package("reporting").files[f"assets/{name}.json"]
    skill = prepare(paths, "reporting", {"example.json": source})
    creation = run(paths, skill)
    assert creation.returncode == 0, creation.stderr
    answer = json.loads(creation.stdout)
    target = paths.root / "outputs" / answer["file"]
    data = target.read_bytes()
    assert answer["sha256"] == hashlib.sha256(data).hexdigest()
    assert answer["config_sha256"] == hashlib.sha256(source).hexdigest()
    body = document_text(target.suffix, data)
    for term in ("001", "复核配对", "37", "002", "检查缺项", "12"):
        assert term in body
    assert run(paths, skill).returncode != 0
    assert run(paths, skill, "--replace").returncode == 0
    assert target.read_bytes() == data
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        assert {"[Content_Types].xml", "_rels/.rels"} <= set(z.namelist())


def test_formulas_stay_literal_and_boolean_is_not_a_number(paths):
    obj = {
        "file": "表.xlsx",
        "sheets": [
            {"name": "原始", "rows": [["文字", "状态", "缺失", "有效"], ["=2+3", True, None, 0]]}
        ],
    }
    skill = prepare(paths, "reporting", {"example.json": json.dumps(obj)})
    assert not run(paths, skill).returncode
    data = (paths.root / "outputs/表.xlsx").read_bytes()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read("xl/worksheets/sheet1.xml")
        assert b"<f>" not in xml and b"=2+3" in xml
        assert b'autoFilter ref="A1:D2"' in xml and b'state="frozen"' in xml
    assert document_text(".xlsx", data).endswith("A2\t=2+3\nB2\tTRUE\nD2\t0")


@pytest.mark.parametrize(
    "change",
    [
        {"file": "../other.docx"},
        {"file": "COM1.xlsx"},
        {"file": "out.exe"},
        {"sheets": [{"name": "Test", "rows": [["a", "A"]]}]},
        {"sheets": [{"name": "Test", "rows": [["a"], ["a", "b"]]}]},
        {"sheets": [{"name": "Test", "rows": [["a"], [1234567890123456]]}]},
    ],
)
def test_bad_targets_or_cells_never_produce_a_workbook(paths, change):
    obj = json.loads(package("reporting").files["assets/book.json"])
    skill = prepare(paths, "reporting", {"example.json": json.dumps({**obj, **change})})
    assert run(paths, skill).returncode != 0
    assert not list((paths.root / "outputs").iterdir())
