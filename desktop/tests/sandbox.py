"""Synthetic files, no model. --connected also tests MCP runs with the dedicated Spur login."""

import argparse
import json
import tempfile
from pathlib import Path

from spur import (
    codex,
    design_case,
    desktop_folders,
    jobs,
    native,
    python_env,
    research_case,
    resources,
    service,
    skill_home,
)
from spur.config import Paths
from spur.db import init, new_id
from spur.models import Access, Chat, Member, Message
from spur.wire import Connection, environment
from spur.workspace import prepare_files

METHODS = [
    ("analysis", "pair_audit", "pairing.json"),
    ("synthesis", "doi_audit", None),
    ("analysis", "paired_runs", "comparison.json"),
    ("design", "check_counts", None),
]


def approve(paths, key):
    slug = skill_home.starter(paths, key)["slug"]
    review = skill_home.review(paths, slug)
    return skill_home.review(paths, slug, checksum=review["sha256"], save=True)["id"]


def setup(base, connected):
    account = Paths.local().codex if connected else base / "account"
    paths = Paths(base / "store", account, base / "home", True)
    paths.prepare()
    if not connected:
        paths.codex.mkdir()
    init(paths.database)
    sources, results = base / "原件", base / "交付"
    sources.mkdir()
    results.mkdir()
    (sources / "终点覆盖.csv").write_bytes(design_case.COUNTS.encode())
    for name, data in research_case.sources().items():
        (sources / name).write_bytes(data if isinstance(data, bytes) else data.encode())
    (sources / "runs.csv").write_bytes(
        b"split,seed,method,score\ntest,01,reference,3\ntest,01,proposal,2\ntest,02,reference,2\ntest,02,proposal,2\n"
    )
    files = desktop_folders.inspect(paths, sources, "source")
    inputs = desktop_folders.confirm(paths, files, "复验", [item["name"] for item in files["files"]])
    target = desktop_folders.inspect(paths, results, "delivery")
    destination = desktop_folders.confirm(paths, target, "统计结果", [])["id"]
    skills = {key: approve(paths, key) for key in ("analysis", "synthesis", "design", "reporting")}
    member = service.save_member(
        paths.database,
        Member(
            name="Nora",
            role="复核",
            runtime="codex",
            model="synthetic",
            skills=list(skills.values()),
            terminal="write",
            environment="python",
            tools=["write_output", "read_output", "run_python", destination],
        ),
    )
    chat = service.create_chat(paths.database, Chat(member_id=member["id"]))
    service.set_access(paths.database, chat["id"], Access(revision=1, materials=inputs["materials"]))
    service.send(paths.database, chat["id"], Message(native_tools=False, revision=2, id=new_id(), body="按正式版本复验。"))
    job = jobs.claim(paths)
    folder, _ = prepare_files(paths, job.session, job.materials, True)
    resources.prepare_skills(job, folder)
    job.connected(new_id(), "synthetic", "synthetic", "start")
    job.sending()
    job.accepted(new_id())
    return job, folder, skills, results, destination


def use(client, tool, **args):
    response = client.call("tools/call", {"name": tool, "arguments": args})
    return json.loads(response["content"][0]["text"])


def office_documents(client, skill):
    for config, expected in (("report.json", "校样会纪要.docx"), ("book.json", "核对台账.xlsx")):
        data = use(client, "read_skill", id=skill, path="assets/" + config)
        original = "测试 稿 " + config
        use(client, "write_output", name=original, text=data["text"])
        args = {
            "name": "scripts/build.py",
            "skill_id": skill,
            "argv": ["--config", original],
            "request_id": new_id(),
        }
        receipt = use(client, "run_python", **args)
        assert receipt.get("exit_code") == 0, receipt
        assert receipt["argv"] == args["argv"] and not receipt["skipped"]
        assert use(client, "run_python", **args)["duplicate"]
        preview = use(client, "read_output", name=expected)
        assert receipt["outputs"] == [{"name": expected, "sha256": preview["sha256"]}]
        assert all(k in preview["text"] for k in ("001", "复核配对", "37", "002", "检查缺项", "12"))
        print("OK", expected, "sandboxed skill script, arguments, sibling import, receipt and read-back")


def audit(base, connected):
    job, folder, skills, results, destination = setup(base, connected)
    python = python_env.prepare(job.paths)
    args, env, _ = codex.command(job.paths, folder, "write", python)
    server = native.mcp(job)
    with (
        Connection(args, folder, timeout=90, env=env) as rpc,
        Connection(
            [server["command"], *server["args"]],
            folder,
            timeout=90,
            env={**environment(), **server["env"]},
        ) as client,
    ):
        # Only the local command runner is needed. No account read or model thread.
        info = rpc.call(
            "initialize",
            {
                "clientInfo": {"name": "spur_v2", "title": "Spur", "version": "0.8.0"},
                "capabilities": {"experimentalApi": True},
            },
        )
        assert Path(info["codexHome"]).resolve() == job.paths.codex
        rpc.notify("initialized")
        codex.check_windows(rpc, folder, True)
        python_env.probe(rpc, folder, python)
        client.call("initialize", {"protocolVersion": "2025-06-18"})
        client.notify("notifications/initialized")
        tools = client.call("tools/list", {})["tools"]
        assert {tool["name"] for tool in tools} == set(job.tools)
        assert str(base) not in str(tools)
        for key, name, asset in METHODS:
            skill = skills[key]
            if asset:
                data = use(client, "read_skill", id=skill, path="assets/" + asset)
                use(client, "write_output", name=asset, text=data["text"])
            entry = "scripts/" + name + ".py"
            script = folder / ".agents/skills" / resources.skill_name(skill) / entry
            assert (
                script.read_bytes() == use(client, "read_skill", id=skill, path=entry)["text"].encode()
            )
            run = rpc.call(
                "command/exec",
                {
                    "command": python_env.command(python, script),
                    "cwd": str(folder),
                    "timeoutMs": 30000,
                    "outputBytesCap": 4096,
                },
            )
            assert run["exitCode"] == 0, run.get("stderr")
            summary = json.loads(run["stdout"])
            filename = "counts-check.json" if name == "check_counts" else name.replace("_", "-") + ".json"
            output = (folder / "outputs" / filename).read_bytes()
            if name == "pair_audit":
                assert [summary[k] for k in ("union", "common", "one_to_one", "valid")] == [
                    123,
                    117,
                    116,
                    113,
                ]
            elif name == "doi_audit":
                assert [summary[k] for k in ("records", "unique_dois", "with_abstract")] == [3, 2, 1]
            elif name == "check_counts":
                assert summary == {"endpoints": 9, "invalid": 1, "incomplete": 1}
                rows = {row["endpoint"]: row for row in json.loads(output)["rows"]}
                assert rows["心血管"]["bounds"] == [4200, 7200]
                assert rows["肾脏"]["missing"] == ["events"]
                assert "eligible > both" in rows["呼吸"]["problems"]
                assert rows["血液"]["numbers"]["events"] == 0
            else:
                assert json.loads(output)["splits"]["test"]["valid"] == 2
            saved = use(client, destination, name=filename)
            assert (results / saved["path"]).read_bytes() == output
            assert use(client, destination, name=filename)["duplicate"]
            print("OK", key, name, summary)
        if connected:
            office_documents(client, skills["reporting"])
        desktop_folders.command(job.paths, {"action": "revoke", "key": destination})
        assert "撤回" in use(client, destination, name="check.txt")["error"]
        assert len(list(results.rglob("*.*"))) == len(METHODS)
    job.finish("done")
    print("OK: portable service, sandbox, MCP, scoped export and immediate revocation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--connected", action="store_true")
    options = parser.parse_args()
    build = Path(__file__).resolve().parents[1] / "build"
    build.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=build, prefix="复验 ") as temp:
        audit(Path(temp), options.connected)
