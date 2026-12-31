import os

from spur import service
from spur.db import new_id, transaction
from spur.materials import CHUNK, digest
from spur.models import Chat, Member, Message
from spur.workspace import workspace

from .test_teams import invoke
from .test_work import start


def begin(paths, name, tools):
    person = service.save_member(
        paths.database, Member(name=name, role="写作", runtime="codex", model="model", tools=tools)
    )
    chat = service.create_chat(paths.database, Chat(member_id=person["id"]))
    service.send(
        paths.database, chat["id"], Message(native_tools=False, id=new_id(), revision=1, body="核对文稿")
    )
    return start(paths, person["id"])


def test_read_output_requires_capability_and_stable_session_bytes(paths):
    job = begin(paths, "作者", ["write_output", "read_output"])
    filename = "文稿.md"
    body = "甲" * CHUNK + "乙"
    saved = invoke(job, "write_output", name=filename, text=body)
    result = invoke(job, "read_output", name=filename)
    assert saved["sha256"] == result["sha256"] == digest(body.encode())
    assert len(result["text"]) == CHUNK and result["nextOffset"] == CHUNK
    assert "error" in invoke(job, "read_output", name=filename, offset=CHUNK)
    args = dict(name=filename, offset=CHUNK, sha256=result["sha256"])
    last = invoke(job, "read_output", **args)
    assert last["text"] == "乙" and last["nextOffset"] is None
    invoke(job, "write_output", name=filename, text=body.replace("乙", "丙"))
    assert "变化" in invoke(job, "read_output", **args)["error"]
    assert "error" in invoke(job, "read_output", name=filename, offset=True, sha256=result["sha256"])
    for bad in ("../文稿.md", "/文稿.md", "other/文稿.md", "a.png", "data.txt:foo"):
        assert "error" in invoke(job, "read_output", name=bad)
    file = workspace(paths, job.session) / "outputs" / filename
    os.link(file, file.with_name("copy.md"))
    assert "error" in invoke(job, "read_output", name=filename)
    with transaction(paths.database, write=False) as db:
        assert (
            db.execute(
                "SELECT count(*) FROM events WHERE title=? AND turn_id=?",
                ("读取生成的文件 " + filename, job.id),
            ).fetchone()[0]
            == 2
        )
    other = begin(paths, "读者", ["read_output"])
    assert "error" in invoke(other, "read_output", name=filename)
    writer = begin(paths, "只写", ["write_output"])
    assert "read_output" not in writer.tools and "error" in invoke(writer, "read_output", name=filename)
