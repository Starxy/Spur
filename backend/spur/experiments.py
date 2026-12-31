"""One explicit Python run. Command execution uses the verified Codex sandbox, never a host shell."""

import json
import os
import time
from pathlib import Path

from . import codex, handoffs, python_env, resources, starters
from .config import Paths
from .db import Problem, encode, event, new_id, now, one, transaction
from .materials import digest, safe_name
from .wire import Connection
from .work_tools import authorize
from .workspace import directory, file_bytes, outputs, stage_inputs, workspace


def execute(paths, folder, script, tick, *, skill_args=None, brainstorm=False):
    exe = python_env.prepare(paths)
    args, env, _ = codex.command(paths, folder, "write", exe)
    with Connection(args, folder, env=env, timeout=50, on_tick=tick) as rpc:
        codex.initialize(rpc, paths)
        tick(rpc)
        result = rpc.call(
            "command/exec",
            {
                "command": python_env.command(exe, script, skill_args=skill_args, brainstorm=brainstorm),
                "cwd": str(folder),
                "timeoutMs": 30000,
                "outputBytesCap": 16000,
            },
        )
    return {
        "exit_code": result["exitCode"],
        "stdout": result.get("stdout", "")[:12000],
        "stderr": result.get("stderr", "")[:4000],
    }


def output_versions(folder):
    files, omitted = outputs(folder)
    return {name: sha for name, (sha, _) in files.items()}, omitted


def compare(expected, generated):
    return [
        {
            "id": item["id"],
            "name": item["name"],
            "expected": item["sha256"],
            "actual": generated.get(item["name"]),
        }
        for item in expected
    ]


def comparisons_text(checks):
    lines = []
    for item in checks:
        result = "未生成或未收录"
        if item["actual"]:
            result = "字节一致" if item["actual"] == item["expected"] else "内容有差异"
        lines.append(f"{item['name']} · {result}")
    return "\n".join(lines)


def previous_run(db, session, request, checksum, name, task, artifact):
    old = db.execute(
        """SELECT x.sha256,x.script,x.result_json,r.task_id,r.artifact_id
        FROM experiments x LEFT JOIN experiment_replays r ON r.experiment_id=x.id
        WHERE x.session_id=? AND x.request_id=?""",
        (session, request),
    ).fetchone()
    if not old:
        return
    if (old["sha256"], old["script"], old["task_id"], old["artifact_id"]) != (
        checksum,
        name,
        task,
        artifact,
    ):
        raise Problem("此实验操作编号已用于其他程序版本或复核任务。")
    if not old["result_json"]:
        raise Problem("原实验仍在运行或结果未确认，没有再次执行。")
    return {**json.loads(old["result_json"]), "duplicate": True}


def run(path, ticket, args, *, tool="run_python"):
    home = os.environ.get("SPUR_EXEC_HOME")
    if not home or not Path(home).is_absolute():
        raise Problem("没有连接专用实验环境。")
    paths = Paths(path.parent, Path(home))
    replay = tool == "replay_python"
    skill_id = args.get("skill_id")
    argv = args.get("argv", [])
    task, artifact, request = args.get("task_id"), args.get("artifact_id"), args["request_id"]
    key = new_id()
    with transaction(path) as db:
        identity, who = authorize(db, ticket, tool)
        tid, sid = identity["id"], identity["session_id"]
        if replay:
            source, expected = handoffs.replay_source(db, who, task, artifact)
            name, data = source["name"], source["data"]
            origin = "送审脚本 " + artifact
        else:
            name = args["name"]
            member = json.loads(identity["member_json"])
            if member.get("environment") != "python":
                raise Problem("未授权 Python 环境。")
            folder = workspace(paths, sid)
            if skill_id is not None:
                if skill_id not in member.get("skills", []):
                    raise Problem("这项技能不在本轮授权中。")
                skill, files = resources.skill_for_turn(db, skill_id, tid)
                if not name.startswith("scripts/") or not name.endswith(".py") or name not in files:
                    raise Problem("只能执行本版技能 scripts 中列出的 .py 文件。")
                data = files[name]
                origin = f"技能 {skill['name']} v{skill['version']} · {name}"
                name = f"{skill_id}/{name}"
                if argv:
                    name += " · argv=" + digest(encode(argv).encode())
            else:
                if not safe_name(name) or Path(name).suffix.lower() != ".py":
                    raise Problem("只接受 outputs 下的单个 .py 文件名。")
                data = file_bytes(folder, name)
                origin = "outputs/" + name
        checksum = digest(data)
        old = previous_run(db, sid, request, checksum, name, task, artifact)
        if old:
            return old
        if db.execute("SELECT count(*) FROM experiments WHERE turn_id=?", (tid,)).fetchone()[0] >= 12:
            raise Problem("本轮 Python 工具已执行 12 次，请提交现有结果。")
        if replay:
            # Never mount the author's folder, the expected answers or previous
            # attempts. Stage only this reviewer's own, still authorized inputs.
            folder = directory(paths.root, "work", sid, "replays", key)
            library = set(json.loads(identity["member_json"]).get("library", ()))
            inputs = [m for m in json.loads(identity["materials_json"]) if m not in library]
            for mid in inputs:
                one(
                    db,
                    "SELECT 1 FROM grants WHERE chat_id=? AND material_id=?",
                    (identity["chat_id"], mid),
                )
            stage_inputs(db, folder, inputs, True)
        if skill_id:
            # Reconstruct from the authorized snapshot, never the working
            # copy. Keep the package layout intact for __file__ and siblings.
            frozen = directory(folder, "experiments", key)
            for relative, content in files.items():
                target = frozen / relative
                directory(frozen, *target.parent.relative_to(frozen).parts)
                with target.open("xb") as stream:
                    stream.write(content)
            script = frozen / args["name"]
            invocation = f"技能脚本 · {script.relative_to(folder).as_posix()}\n参数 {encode(argv)}\n技能包 SHA-256 {skill['sha256']}"
        else:
            script = directory(folder, "experiments") / (key + ".py")
            with script.open("xb") as stream:
                stream.write(data)
            invocation = f"python -I -B -S -X utf8 experiments/{script.name}"
        db.execute(
            "INSERT INTO experiments VALUES (?,?,?,?,?,?,?,NULL)",
            (key, sid, tid, request, name, checksum, now()),
        )
        if replay:
            db.execute("INSERT INTO experiment_replays VALUES (?,?,?)", (key, task, artifact))
        event(
            db,
            tid,
            "command",
            "运行" + origin
            if skill_id
            else ("重新运行送审脚本 · " if replay else "运行 Python · ") + name,
            f"{invocation}\n来源 {origin} · SHA-256 {checksum}\nWindows 沙箱 · 30 秒",
        )

    def check(_rpc):
        with transaction(path, write=False) as db:
            authorize(db, ticket, tool)

    started = time.monotonic()
    try:
        before, _ = output_versions(folder)
        check(None)
        options = {"skill_args": argv} if skill_id else {}
        if skill_id and starters.BY_CHECKSUM.get(skill["sha256"]) == "synthesize":
            options["brainstorm"] = True
        receipt = execute(paths, folder, script, check, **options)
        title = (
            "送审脚本运行结果" if replay else "Python 运行结果"
        ) + f" · 退出码 {receipt['exit_code']}"
        detail = (receipt["stderr"] + "\n" + receipt["stdout"]).strip()
        try:
            after, omitted = output_versions(folder)
            receipt["outputs"] = [
                {"name": n, "sha256": sha} for n, sha in after.items() if before.get(n) != sha
            ]
            receipt["skipped"] = bool(omitted)
            if replay:
                checks = compare(expected, after)
                receipt["comparisons"] = checks
                detail = (comparisons_text(checks) + "\n" + detail).strip()
            if omitted:
                detail = "部分输出超出收录范围。\n" + detail
        except (OSError, Problem):
            detail = "无法核对输出目录。\n" + detail
            receipt["skipped"] = True
    except (OSError, Problem, TimeoutError, KeyError) as exc:
        detail = str(exc) if isinstance(exc, Problem) else "执行超时或连接异常，请核对已有文件。"
        receipt = {"error": detail}
        title = "未收到完整的 Python 运行结果，未重复执行"
    result = {
        "id": key,
        "name": name,
        **(
            {"skill_id": skill_id, "path": args["name"], "argv": argv, "package_sha256": skill["sha256"]}
            if skill_id
            else {}
        ),
        "sha256": checksum,
        "duration_ms": round((time.monotonic() - started) * 1000),
        **receipt,
    }
    with transaction(path) as db:
        result["finished_at"] = now()
        db.execute("UPDATE experiments SET result_json=? WHERE id=?", (encode(result), key))
        event(db, tid, "output", title, detail)
    check(None)
    return result
