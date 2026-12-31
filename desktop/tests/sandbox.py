"""Synthetic files, no model. --connected also tests MCP runs with the dedicated Spur login."""

import argparse
import json
import tempfile
from pathlib import Path

from spur import (
    codex,
    desktop_folders,
    jobs,
    native,
    python_env,
    resources,
    service,
    skill_home,
)
from spur.config import Paths
from spur.db import init, new_id
from spur.models import Access, Chat, Member, Message
from spur.wire import Connection, environment
from spur.workspace import prepare_files

METHODS = [("hypotheses", "compare", "predictions.json"), ("sources", "overlap", "lineage.json")]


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
    (sources / "说明.md").write_text("只核对测试表，不代替评议。", encoding="utf-8")
    files = desktop_folders.inspect(paths, sources, "source")
    inputs = desktop_folders.confirm(paths, files, "复验", [item["name"] for item in files["files"]])
    target = desktop_folders.inspect(paths, results, "delivery")
    destination = desktop_folders.confirm(paths, target, "统计结果", [])["id"]
    skills = {key: approve(paths, key) for key, *_ in METHODS}
    member = service.save_member(
        paths.database,
        Member(
            name="林溪",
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
            if name == "compare":
                assert len(summary) == 1 and len(summary[0]["different"]) == len(summary[0]["same"]) == 1
            else:
                assert summary["unresolved"] == ["综述丙"]
                assert summary["shared"][0]["records"] == ["论文甲", "索引乙"]
            if connected:
                params = {"name": entry, "skill_id": skill, "request_id": new_id()}
                receipt = use(client, "run_python", **params)
                assert receipt["exit_code"] == 0 and json.loads(receipt["stdout"]) == summary, receipt
                assert use(client, "run_python", **params)["duplicate"]
            filename = name + ".json"
            use(client, "write_output", name=filename, text=run["stdout"])
            output = (folder / "outputs" / filename).read_bytes()
            assert json.loads(output) == summary
            saved = use(client, destination, name=filename)
            assert (results / saved["path"]).read_bytes() == output
            assert use(client, destination, name=filename)["duplicate"]
            print("OK", key, name, summary)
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
