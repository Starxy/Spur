"""Opt-in live tests. Uses the Spur sign-in, an empty DB, and synthetic files only.

Run from backend: python -m benchmark.native_chat codex (or agy).
Each run requests two paid turns and a public web search.
"""

import argparse
import json
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from spur import db, jobs, room_files, room_folders, rooms, service, worker
from spur.config import Paths
from spur.models import Member, Participant, Post, Room


def check(paths, runtime):
    path = paths.database
    db.init(path)
    conn = worker.Connections(paths)
    conn.inspect(runtime)
    status = conn.snapshot()[runtime]
    if status.get("error"):
        raise RuntimeError(status["error"])
    options = [m for m in status["models"] if m.get("efforts")]
    options.sort(
        key=lambda m: (not m["default"], not m["id"].startswith(("gemini-4-neon", "gpt-6.3-astra")))
    )
    if len(options) < 2:
        raise RuntimeError("Need two models with reasoning controls")
    person = service.save_member(
        path, Member(name="Test", role="验证", runtime=runtime, model=options[0]["id"])
    )
    mid = person["id"]
    key = rooms.save(
        path, Room(kind="project", title="Synthetic", members=[Participant(member_id=mid, revision=1)])
    )["id"]
    room_folders.provision(paths)
    folder = Path(rooms.detail(path, key)["directory"]["path"])
    sample = secrets.token_hex(12)
    (folder / "sample.txt").write_text(sample, "utf-8")
    (folder / "result.txt").write_text("original", "utf-8")
    numbers = [100000 + secrets.randbelow(900000) for _ in range(9)]
    (folder / "numbers.csv").write_text(",".join(map(str, numbers)), "utf-8")
    (folder / "sum.py").write_text(
        "from pathlib import Path\nprint(sum(map(int, Path('numbers.csv').read_text().split(','))))\n",
        "utf-8",
    )
    tests = [
        "请实际调用内置网页搜索工具搜索 Python pathlib 官方文档（搜索词只用 Python pathlib documentation），"
        "返回官方链接。再用原生文件工具读取本目录 sample.txt，把内容逐字写入本目录现有的 result.txt。"
        "必须实际在终端执行 Get-Content -LiteralPath result.txt 核验，然后执行 python -I -B sum.py 计算 numbers.csv 之和。"
        "答复附读到的文本和不加千位分隔符的求和结果。禁止把文件内容发给搜索服务，"
        "不要操作其他文件或目录。",
        "只根据上轮对话，result.txt 中写入的那串文本是什么？只回答该文本，不调用工具。",
    ]
    sid = None
    results = []
    for i, body in enumerate(tests):
        option = options[i]
        level = ("low", "medium")[i]
        route = dict(
            runtime=runtime,
            model=option["id"],
            effort=level if level in option["efforts"] else option["efforts"][0],
        )
        rooms.send(
            path,
            key,
            Post(
                id=db.new_id(),
                revision=1,
                kind="message",
                body=body,
                recipients=[mid],
                engines={mid: route},
                native_tools=True,
            ),
        )
        job = jobs.claim(paths)
        assert job and not job.tools and job.native == sid and job.shared_cwd
        print("running", route, flush=True)
        worker.deliver(job, conn)
        turn = rooms.detail(path, key)["posts"][-1]["deliveries"][0]
        attempt = turn["attempts"][-1]
        evidence = [(e["kind"], e["title"], e["detail"]) for e in turn["events"]]
        record = dict(
            model=attempt["actual_model"],
            effort=attempt["effort"],
            method=attempt["method"],
            status=turn["status"],
            version=attempt["runtime_version"],
            tools=attempt["scope"]["tools"],
            changed=turn["changed_files"],
            exact=sample in turn["answer"],
            answer=turn["answer"][:420],
            error=turn["error"],
            events=[(kind, title, detail[:540]) for kind, title, detail in evidence],
        )
        print(json.dumps(record, ensure_ascii=False), flush=True)
        assert (
            turn["status"] == "done"
            and attempt["actual_model"] == route["model"]
            and attempt["effort"] == route["effort"]
        )
        assert sample in turn["answer"] and job.native
        if i == 0:
            sid = job.native
            assert (folder / "result.txt").read_text("utf-8-sig").strip() == sample
            assert "docs.python.org" in turn["answer"]
            assert str(sum(numbers)) in turn["answer"]
            assert any(
                k in ("command", "tool_result") and "sum.py" in detail for k, _, detail in evidence
            )
            assert turn["changed_files"] == 1
            if runtime == "codex":
                assert any(k == "web" for k, _, _ in evidence)
                assert any(k == "output" and sample in detail for k, _, detail in evidence)
                assert any(k == "output" and str(sum(numbers)) in detail for k, _, detail in evidence)
            else:
                for tool in ("search_web", "run_command"):
                    assert any(
                        k == "tool_result" and title == tool + " · 完成" for k, title, _ in evidence
                    )
        else:
            assert sid == job.native and attempt["method"] in (
                "thread/resume",
                "session/resume",
                "session/load",
            )
        results.append(record)
    with db.transaction(path, write=False) as source:
        edit = room_files.history(source, key)[0]
    room_files.restore(paths, key, edit["id"], 1)
    assert (folder / "result.txt").read_text("utf-8") == "original"
    print("PASS", runtime, "search, edit, terminal, Python, switch, resume, restore")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", choices=("codex", "agy"))
    with TemporaryDirectory(prefix="spur-native-") as temporary:
        root = Path(temporary)
        check(Paths(root, Paths.local().codex, root / "home", True), parser.parse_args().runtime)
