import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pypdf import PdfWriter

from spur import bridge
from spur.db import Problem, new_id, transaction
from spur.jobs import claim
from spur.materials import read_material, upload
from spur.models import Access, Chat, Message
from spur.service import conversation, create_chat, send, set_access
from spur.workspace import prepare_files


def grant(paths, key, name="清单.csv", data=b"id\nQ48\n"):
    file = upload(paths.database, name, data)
    set_access(paths.database, key, Access(revision=1, materials=[file["id"]]))
    send(
        paths.database,
        key,
        Message(native_tools=False, id=new_id(), revision=2, body="只读获准的清单。"),
    )
    job = claim(paths)
    job.sending()
    return job, file


def test_live_bridge_and_expiry(paths, chat_id, person):
    job, file = grant(paths, chat_id)
    other_id = create_chat(paths.database, Chat(member_id=person["id"]))["id"]
    other, private = grant(paths, other_id, "独立.txt", b"second")

    def call(number, args):
        return {
            "jsonrpc": "2.0",
            "id": number,
            "method": "tools/call",
            "params": {"name": "read_material", "arguments": args},
        }

    messages = [
        {"jsonrpc": "2.0", "id": 0, "method": "tools/list"},
        call(1, {"id": file["id"]}),
        call(2, {"id": private["id"]}),
        call(3, {"id": file["id"], "chat_id": other_id}),
        call(4, {"id": "../record.txt"}),
    ]
    result = subprocess.run(
        [sys.executable, "-I", "-u", str(Path(bridge.__file__).resolve())],
        env={**os.environ, "SPUR_DB": str(paths.database), "SPUR_TICKET": job.ticket},
        cwd=paths.root,
        input="".join(json.dumps(m) + "\n" for m in messages).encode(),
        capture_output=True,
        check=True,
        timeout=15,
    )
    replies = [json.loads(row)["result"] for row in result.stdout.splitlines()]
    assert len(replies[0]["tools"]) == 1 and replies[0]["tools"][0]["annotations"]["readOnlyHint"]
    assert not replies[1]["isError"] and "Q48" in replies[1]["content"][0]["text"]
    assert all(reply["isError"] for reply in replies[2:])
    assert b"second" not in result.stdout
    with transaction(paths.database) as db:
        db.execute("UPDATE turns SET expires=0 WHERE id=?", (job.id,))
    with pytest.raises(Problem):
        read_material(job.path, job.ticket, {"id": file["id"]})
    other.finish("done", answer="收到")
    with pytest.raises(Problem):
        read_material(other.path, other.ticket, {"id": private["id"]})


def test_version_check_and_chunks(paths, chat_id):
    job, file = grant(paths, chat_id, data=("合" * 16005).encode())
    key = file["id"]
    assert read_material(job.path, job.ticket, {"id": key})["nextOffset"] == 16000
    assert read_material(job.path, job.ticket, {"id": key, "offset": 16000})["text"] == "合" * 5
    piece = read_material(job.path, job.ticket, {"id": key, "offset": 123, "length": 3})
    assert piece["text"] == "合合合" and piece["nextOffset"] == 126
    assert read_material(job.path, job.ticket, {"id": key, "length": 16005})["nextOffset"] == 16000
    for length in [0, -1, False, True, "1", 1.5, 10**9, None]:
        assert "error" in read_material(job.path, job.ticket, {"id": key, "length": length})
    assert "error" in read_material(job.path, job.ticket, {"id": key, "offset": -1})
    with transaction(job.path) as db:
        db.execute("UPDATE materials SET data=? WHERE id=?", (b"changed", key))
    assert "error" in read_material(job.path, job.ticket, {"id": key})
    with pytest.raises(Problem):
        prepare_files(paths, job.session, [key], True)


@pytest.mark.parametrize(
    "filename",
    [
        "/outside.txt",
        "..\\other.txt",
        "aux.txt",
        "A.txt:other.txt",
        "NUL.csv",
        "CON .txt",
        ".agents",
        "empty.",
        "hidden\u202etxt.pdf",
    ],
)
def test_invalid_filenames(paths, filename):
    with pytest.raises(Problem):
        upload(paths.database, filename, b"test")


def test_pdf_and_text_rejection(paths):
    pdf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(pdf)
    for name, content in [
        ("blank.pdf", pdf.getvalue()),
        ("file.txt", b"\x00hello"),
        ("invalid.txt", b"\xff\xff"),
        ("test.txt", b"  "),
        ("too-big.csv", b"x" * (8 * 1024 * 1024 + 1)),
    ]:
        with pytest.raises(Problem):
            upload(paths.database, name, content)


def test_outputs_exclude_links_and_input_changes(paths, chat_id):
    job, file = grant(paths, chat_id)
    folder, records = prepare_files(paths, job.session, [file["id"]], True)
    job.member["terminal"] = "write"
    path = folder / records[0]["path"]
    assert path.read_bytes() == b"id\nQ48\n"
    (folder / "outputs" / "结果.txt").write_bytes(b"real result")
    (folder / "outputs" / "ignored.exe").write_bytes(b"synthetic")
    os.link(path, folder / "outputs" / "linked.txt")
    job.finish("done", answer="已保存")
    result = conversation(job.path, chat_id)["turns"][0]
    assert [f["name"] for f in result["artifacts"]] == ["结果.txt"]
    with pytest.raises(Problem):
        prepare_files(paths, job.session, [file["id"]], True)


def synthetic_pdf():
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    target = io.BytesIO()
    writer = PdfWriter()
    page = writer.add_blank_page(width=250, height=250)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 11 Tf 15 140 Td (Synthetic record Q48) Tj ET")
    page[NameObject("/Contents")] = content
    writer.write(target)
    return target


def test_pdf_page_numbers_and_original_bytes(paths):
    target = synthetic_pdf()
    record = upload(paths.database, "example.pdf", target.getvalue())
    with transaction(paths.database, write=False) as db:
        material = db.execute(
            "SELECT data,extracted FROM materials WHERE id=?", (record["id"],)
        ).fetchone()
        assert material["data"] == target.getvalue()
        assert "〔第 1 页〕" in material["extracted"] and "Synthetic record Q48" in material["extracted"]
