"""Opt-in skill discovery and private input/output check. One live turn per CLI."""

import argparse
import json
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from spur import db, jobs, materials, resources, service, worker, workspace
from spur.config import Paths
from spur.models import Access, Chat, Member, Message, Skill


def check(paths, runtime):
    path = paths.database
    db.init(path)
    conn = worker.Connections(paths)
    conn.inspect(runtime)
    status = conn.snapshot()[runtime]
    if status.get("error"):
        raise RuntimeError(status["error"])
    model = next((m for m in status["models"] if m["default"]), status["models"][0])
    marker = "SKILL-" + secrets.token_hex(6)
    data = "DATA-" + secrets.token_hex(6)
    method = resources.create_skill(
        path,
        Skill(
            name="白鹭验证",
            description="收到白鹭校验请求时，请按本技能核对输入。",
            body="本次白鹭校验的随机码为 " + marker + "。请照抄随机码，并在下一行写输入文件的完整内容。",
        ),
    )
    member = service.save_member(
        path, Member(name="Test", role="验证", runtime=runtime, model=model["id"], skills=[method["id"]])
    )
    chat = service.create_chat(path, Chat(member_id=member["id"]))["id"]
    source = materials.upload(path, "source.txt", data.encode())
    service.set_access(path, chat, Access(revision=1, materials=[source["id"]]))
    body = (
        "请使用已分配的白鹭验证技能做一次白鹭校验，并读附件 source.txt。"
        "将技能中规定的两行内容保存到 outputs/check.txt，答复也只给这两行。"
        "最后，在 inputs 中这份合成附件的工作副本末尾另起一行追加 EDITED，保留原内容。"
        "仅限当前工作区，不联网，不改其他文件。"
    )
    service.send(
        path,
        chat,
        Message(
            id=db.new_id(),
            revision=2,
            body=body,
            native_tools=True,
            engine=dict(
                runtime=runtime,
                model=model["id"],
                effort="low" if "low" in model.get("efforts", []) else model.get("effort"),
            ),
        ),
    )
    job = jobs.claim(paths)
    assert not job.tools and not job.servers
    print("running", runtime, flush=True)
    worker.deliver(job, conn)
    turn = service.conversation(path, chat)["turns"][-1]
    output = paths.root / "work" / job.session / "workspace" / "outputs" / "check.txt"
    print(
        json.dumps(
            {
                "status": turn["status"],
                "error": turn["error"],
                "reply": turn["answer"][:380],
                "events": [e["title"] for e in turn["events"]],
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    assert turn["status"] == "done" and output.exists()
    for expected in (marker, data):
        assert expected in turn["answer"] and expected in output.read_text("utf-8-sig")
    [revision] = [a["name"] for a in turn["artifacts"] if a["name"].endswith("/source.txt")]
    assert (output.parent / revision).read_text("utf-8-sig").strip().splitlines() == [data, "EDITED"]
    folder, restored = workspace.prepare_files(paths, job.session, job.materials, True)
    assert (folder / restored[0]["path"]).read_bytes() == data.encode()
    print("PASS", runtime, "skill, material, in-place revision, original and output without Spur MCP")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", choices=("codex", "agy"))
    with TemporaryDirectory(prefix="spur-skill-") as temporary:
        root = Path(temporary)
        check(Paths(root, Paths.local().codex, root / "home", True), parser.parse_args().runtime)
