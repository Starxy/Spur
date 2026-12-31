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
    starters,
    welcome,
)
from spur.config import Paths
from spur.db import init, new_id
from spur.models import Access, Chat, Member, Message
from spur.wire import Connection, environment
from spur.workspace import prepare_files

MATRIX = "prediction_rival_matrix_template.csv"
METHODS = [
    ("hypotheses", "validate_prediction_matrix", ["outputs/" + MATRIX]),
    (
        "synthesize",
        "session_scaffold",
        [
            "--session-id",
            "test",
            "--title",
            "讨论",
            "--question",
            "有哪些解释？",
            "--participant",
            "P01",
            "--output",
            "outputs/session.json",
        ],
    ),
    ("synthesize", "validate_register", ["outputs/session.json"]),
]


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
    welcome.install(paths)
    skills = {s["starter"]: s["id"] for s in service.overview(paths.database)["skills"]}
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
    service.send(
        paths.database,
        chat["id"],
        Message(native_tools=False, revision=2, id=new_id(), body="按正式版本复验。"),
    )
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


def read_all(client, skill, path):
    offset, chunks = 0, []
    while offset is not None:
        part = use(client, "read_skill", id=skill, path=path, offset=offset)
        assert part["offset"] == offset
        chunks.append(part["text"])
        offset = part["nextOffset"]
    return "".join(chunks)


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
        listing = rpc.call("skills/list", {"cwds": [str(folder)], "forceReload": True})["data"][0]
        visible = {Path(s["path"]) for s in listing["skills"] if s["enabled"]}
        required = {resources.skill_path(folder, key) for key in resources.native_skills(job)}
        assert required <= visible, (required - visible, listing.get("errors"))
        assert len(required) == len(skills) - 1
        assert not resources.skill_path(folder, "nature-shared").exists()
        print(
            "OK: Codex discovered", len(required), "original SKILL.md files, shared references passive"
        )
        codex.check_windows(rpc, folder, True)
        python_env.probe(rpc, folder, python)
        client.call("initialize", {"protocolVersion": "2025-06-18"})
        client.notify("notifications/initialized")
        tools = client.call("tools/list", {})["tools"]
        assert {tool["name"] for tool in tools} == set(job.tools)
        assert str(base) not in str(tools)
        data = read_all(client, skills["hypotheses"], "assets/" + MATRIX)
        use(client, "write_output", name=MATRIX, text=data)
        (shared,) = use(client, "read_skill", id=skills["review"])["related_skills"]
        assert shared["references_only"] and shared["id"] == skills["shared"]
        reference = read_all(client, shared["id"], "core/consistency-sweep.md")
        assert reference.encode() == starters.package("shared").files["core/consistency-sweep.md"]
        assert "error" in use(client, "read_skill", id=shared["id"])
        for key, name, argv in METHODS:
            skill = skills[key]
            entry = "scripts/" + name + ".py"
            script = folder / ".agents/skills" / starters.STARTERS[key]["slug"] / entry
            assert script.read_bytes() == read_all(client, skill, entry).encode()
            run = rpc.call(
                "command/exec",
                {
                    "command": python_env.command(
                        python, script, skill_args=argv, brainstorm=key == "synthesize"
                    ),
                    "cwd": str(folder),
                    "timeoutMs": 30000,
                    "outputBytesCap": 4096,
                },
            )
            assert run["exitCode"] == 0, run.get("stderr")
            creates_file = name == "session_scaffold"
            session = folder / "outputs/session.json"
            raw = session.read_text("utf-8") if creates_file else run["stdout"]
            summary = json.loads(raw)
            if name == "validate_prediction_matrix":
                assert summary["prediction_count"] == 2 and summary["errors"] == []
            elif creates_file:
                assert summary["session"]["title"] == "讨论"
            else:
                assert summary["valid"] and summary["statistics"]["participants"] == 1
            if connected:
                params = {
                    "name": entry,
                    "skill_id": skill,
                    "request_id": new_id(),
                    "argv": [*argv, "--force"] if creates_file else argv,
                }
                receipt = use(client, "run_python", **params)
                assert receipt["exit_code"] == 0, receipt
                assert json.loads(session.read_bytes() if creates_file else receipt["stdout"]) == summary
                assert use(client, "run_python", **params)["duplicate"]
            filename = name + ".json"
            use(client, "write_output", name=filename, text=raw)
            output = (folder / "outputs" / filename).read_bytes()
            assert json.loads(output) == summary
            saved = use(client, destination, name=filename)
            assert (results / saved["path"]).read_bytes() == output
            assert use(client, destination, name=filename)["duplicate"]
            print("OK", key, name)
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
