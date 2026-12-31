"""Additional MCP operations, authorized against the same scope at discovery and use."""

import json
import re
from pathlib import Path

from . import (
    collaboration,
    desktop_folders,
    handoffs,
    notebook,
    research_tools,
    resources,
    room_files,
    room_folders,
    skill_packages,
)
from .db import Problem, event, one, transaction
from .materials import CHUNK, INPUT_FORMATS, MAX_TEXT, digest, original, safe_name, ticket_identity
from .workspace import directory, file_bytes, write_text

INPUTS = {
    "read_skill": (
        "读取技能正文和清单。可用 paths 一次读同版的 1 至 4 个附件，或用 path 和 offset 分段读一份。",
        {"id": "本轮技能清单中的 id。"},
    ),
    "search_material": (
        "查找原文，每页至多 10 处。以 nextOffset 续查，matchOffset 为原始字符位置，line 为提取文本行号。",
        {"id": "已授权材料编号。", "query": "查找的原文。"},
    ),
    "write_output": (
        "保存 UTF-8 文本到 outputs，覆盖本人同名草稿，最多 64000 个字符。",
        {"name": "单个文件名，如 run.py。", "text": "完整文件正文。"},
    ),
    "read_output": (
        "读取本人 outputs 下的文本、Office 或 PDF 文字。续读须传上次的 sha256 和 nextOffset 作为 offset。",
        {"name": "单个输出文件名，如 summary.json。"},
    ),
    "run_python": (
        "在本会话的 Windows 沙箱运行一个 Python 程序。工作目录是工作区根目录，结果存到 outputs，限 30 秒。",
        {
            "name": "outputs 中的文件名，或指定 skill_id 时的 scripts/xxx.py。",
            "request_id": "每次实验自定唯一编号，重试须复用。",
        },
    ),
    "replay_python": (
        "仅限本次复核。读完并核查全部指定文件后，在独立沙箱中重新运行收到的 .py，逐字节比较生成的文件和对应的送审文件。限 30 秒。",
        {
            "task_id": "收到的文件复核任务 id。",
            "artifact_id": "本次送审的 .py 脚本 id。",
            "request_id": "每次重新运行时自定唯一编号，重试须复用。",
        },
    ),
    "read_artifact": (
        "读取已发送给本人的结果附件或送审文件。看到 nextOffset 时继续读取。PDF、Office 仅能核对提取文字，"
        "请说明范围。如结论依赖图表、排版或公式复算且无法验证，应选 uncertain。",
        {"id": "从收到的 files 列表中取文件的完整 id。"},
    ),
}


def describe(db, tool, *, claim_review=False):
    if tool in room_files.TOOLS:
        return room_files.describe(tool)
    if tool.startswith(desktop_folders.PREFIX):
        return desktop_folders.describe(db, tool)
    if tool in notebook.TOOLS:
        return notebook.describe(tool)
    if tool in research_tools.TOOLS:
        return research_tools.describe(tool)
    if tool in collaboration.TOOLS:
        return collaboration.describe(tool, claim_review=claim_review)
    if tool not in INPUTS:
        raise Problem("未登记的工作台工具。")
    description, fields = INPUTS[tool]
    props = {
        key: {
            "type": "string",
            "description": text,
            "minLength": 1,
            "maxLength": 64000 if key == "text" else 128,
        }
        for key, text in fields.items()
    }
    if tool == "read_skill":
        props["path"] = {"type": "string", "description": "清单中的相对路径。", "maxLength": 160}
        props["offset"] = {"type": "integer", "minimum": 0, "description": "文件内的起始字符位置。"}
        props["paths"] = {
            "type": "array",
            "items": {"type": "string", "maxLength": 160},
            "minItems": 1,
            "maxItems": 4,
            "uniqueItems": True,
            "description": "同一技能清单中要一起读的相对路径，不与 path 或 offset 同用。",
        }
    if tool == "search_material":
        props["offset"] = {"type": "integer", "minimum": 0, "description": "从此字符位置继续检索。"}
        props["ignore_case"] = {"type": "boolean", "description": "忽略大小写，默认关闭。"}
        props["context"] = {
            "type": "integer",
            "minimum": 0,
            "maximum": 600,
            "description": "每个命中前后各附多少字符，默认 100。",
        }
    if tool == "run_python":
        props["name"]["maxLength"] = 160
        props["skill_id"] = {"type": "string", "description": "执行技能包原版脚本时填写授予的技能 id。"}
        props["argv"] = {
            "type": "array",
            "maxItems": 32,
            "items": {"type": "string", "maxLength": 512},
            "description": "仅用于技能脚本，按顺序传入命令行参数，不含 Python 和脚本路径。参数会写入回执。",
        }
    if tool == "read_output":
        props["offset"] = {"type": "integer", "minimum": 0}
        props["sha256"] = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
    if tool == "read_artifact":
        props["offset"] = {"type": "integer", "minimum": 0}
        props["task_id"] = {
            "type": "string",
            "description": "同一文件收到多次时，指定本人正在复核的任务 id。默认最近一次。",
        }
    return {
        "name": tool,
        "description": description,
        "annotations": {
            "readOnlyHint": tool not in ("write_output", "run_python", "replay_python"),
            "destructiveHint": tool in ("write_output", "run_python", "replay_python"),
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": list(fields),
            "properties": props,
        },
    }


def names(db, identity, who):
    person = json.loads(identity["member_json"])
    person["native_tools"] = bool(identity["native_tools"])
    person["manual_skill"] = resources.needs_skill_reader(db, person, identity["body"])
    team = {"tools": who.tools} if who else None
    folder = room_folders.for_turn(db, identity["id"]) if who else None
    return resources.turn_tools(person, team, folder, bool(json.loads(identity["materials_json"])))


def authorize(db, ticket, tool):
    from . import goals

    identity = ticket_identity(db, ticket)
    who = collaboration.actor(db, identity["id"])
    if identity["status"] == "preparing" or tool not in names(db, identity, who):
        raise Problem("本轮未授权这项工具或尚未发送。")
    if who and (
        tool in ("write_output", "run_python", "replay_python", "record_finding")
        or tool in room_files.WRITE
        or tool.startswith(desktop_folders.PREFIX)
    ):
        goals.ensure_current(db, identity["id"])
    return identity, who


def validate(tool, args):
    fields = INPUTS[tool][1]
    optional = {"offset", "task_id"} if tool == "read_artifact" else set()
    if tool == "search_material":
        optional = {"offset", "ignore_case", "context"}
        offset, context = args.get("offset", 0), args.get("context", 100)
        if (
            type(offset) is not int
            or offset < 0
            or type(context) is not int
            or not 0 <= context <= 600
            or type(args.get("ignore_case", False)) is not bool
        ):
            raise Problem("检索位置应为非负整数，上下文长度为 0 至 600，忽略大小写请用布尔值。")
    if tool == "read_output":
        optional = {"offset", "sha256"}
        offset, expected = args.get("offset", 0), args.get("sha256")
        if (
            type(offset) is not int
            or offset < 0
            or (
                ("sha256" in args or offset)
                and (not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected))
            )
        ):
            raise Problem("续读请提供上次返回的文件摘要与有效位置。")
    if tool == "run_python" and "skill_id" in args:
        optional = {"skill_id", "argv"}
        argv = args.get("argv", [])
        if (
            not isinstance(argv, list)
            or len(argv) > 32
            or any(
                not isinstance(item, str) or len(item) > 512 or any(c in item for c in "\0\r\n")
                for item in argv
            )
        ):
            raise Problem("技能脚本参数需为最多 32 个单行字符串，每项最多 512 字符。")
        if not isinstance(args["skill_id"], str) or len(args["skill_id"]) != 32:
            raise Problem("请指定本轮获准的技能 id。")
    if tool == "read_skill" and "paths" in args:
        optional = {"paths"}
        paths = args["paths"]
        if (
            not isinstance(paths, list)
            or not 1 <= len(paths) <= 4
            or not all(skill_packages.valid_name(path) for path in paths)
            or len(set(paths)) != len(paths)
        ):
            raise Problem("请从同版技能清单中选 1 至 4 个不同的文件。")
    elif tool == "read_skill":
        optional = {"path", "offset"}
        offset = args.get("offset", 0)
        if (
            ("path" in args or "offset" in args) and not skill_packages.valid_name(args.get("path"))
        ) or (type(offset) is not int or not 0 <= offset <= MAX_TEXT):
            raise Problem("请使用技能文件清单里的相对路径和有效起始位置。")
    if set(args) - optional != set(fields) or any(
        not isinstance(args[k], str)
        or not args[k].strip()
        or "\0" in args[k]
        or len(args[k])
        > (64000 if k == "text" else 160 if k == "name" and tool == "run_python" else 128)
        for k in fields
    ):
        raise Problem("工具参数无效，请核对字段和内容长度。")


def read_attachments(db, tid, key, item, files, args):
    paths = args["paths"] if "paths" in args else [args["path"]]
    # Keep a multi-file response bounded. Resume any part with path and offset.
    limit = min(CHUNK, 2 * CHUNK // len(paths))
    start = args.get("offset", 0)
    parts = []
    for path in paths:
        if path not in files:
            raise Problem("指定的文件不在本次技能版本内。")
        text = skill_packages.contents(path, files[path])
        if start > len(text):
            raise Problem("起始位置超出技能文件范围。")
        end = min(len(text), start + limit)
        checksum = digest(files[path])
        event(
            db,
            tid,
            "skill",
            "读取技能文件 " + path,
            f"{item['name']} v{item['version']} · offset {start}–{end} · SHA-256 {checksum}",
        )
        parts.append(
            {
                "id": key,
                "version": item["version"],
                "path": path,
                "text": text[start:end],
                "sha256": checksum,
                "offset": start,
                "nextOffset": end if end < len(text) else None,
            }
        )
    return {"parts": parts} if "paths" in args else parts[0]


def use(db, identity, who, tool, args, base):
    tid = identity["id"]
    key = args.get("id")
    if tool == "read_artifact":
        return handoffs.read_file(db, who, args)
    if tool == "read_skill":
        granted = json.loads(identity["member_json"]).get("skills", [])
        if key not in granted:
            raise Problem("这项技能不在本轮授权中。")
        attachments = args.get("paths", [args["path"]] if "path" in args else [])
        item, files = resources.skill_for_turn(db, key, tid, attachments=attachments, granted=granted)
        if "path" in args or "paths" in args:
            return read_attachments(db, tid, key, item, files, args)
        links = resources.related_skills(db, item, granted, tid)
        if links:
            item["related_skills"] = links
        event(
            db,
            tid,
            "skill",
            "读取技能 " + item["name"],
            f"v{item['version']} · SHA-256 {item['sha256']}",
        )
        return item
    if tool == "search_material":
        if key not in json.loads(identity["materials_json"]):
            raise Problem("只能检索本轮获准材料。")
        one(db, "SELECT 1 FROM grants WHERE chat_id=? AND material_id=?", (identity["chat_id"], key))
        item = original(db, key)
        text = item["extracted"]
        start, context = args.get("offset", 0), args.get("context", 100)
        if start > len(text):
            raise Problem("检索位置超出原文范围。")
        pattern = re.compile(re.escape(args["query"]), re.I if args.get("ignore_case") else 0)
        matches, more = [], None
        for hit in pattern.finditer(text, start):
            if len(matches) == 10:
                more = hit.start()
                break
            first = max(0, hit.start() - context)
            matches.append(
                {
                    "offset": first,
                    "matchOffset": hit.start(),
                    "line": text.count("\n", 0, hit.start()) + 1,
                    "text": text[first : hit.end() + context],
                }
            )
        event(
            db,
            tid,
            "read",
            "检索 " + item["name"],
            "已返回 "
            + str(len(matches))
            + " 处。"
            + " ".join(f"{m['offset'] + 1}–{m['offset'] + len(m['text'])}" for m in matches),
            key,
        )
        return {"name": item["name"], "sha256": item["sha256"], "matches": matches, "nextOffset": more}
    if tool == "read_output":
        name = args["name"]
        if not safe_name(name) or Path(name).suffix.lower() not in INPUT_FORMATS:
            raise Problem("仅可读取 outputs 内单个文本或文档文件。")
        data = file_bytes(directory(base, "work", identity["session_id"], "workspace"), name)
        checksum = digest(data)
        if args.get("sha256", checksum) != checksum:
            raise Problem("输出文件有变化，请从头重新读取。")
        start = args.get("offset", 0)
        text = skill_packages.contents(name, data)
        if start > len(text):
            raise Problem("位置超出输出文件范围。")
        end = min(len(text), start + CHUNK)
        event(db, tid, "read", "读取生成的文件 " + name, f"offset {start}–{end} · SHA-256 {checksum}")
        return {
            "name": name,
            "sha256": checksum,
            "text": text[start:end],
            "offset": start,
            "nextOffset": end if end < len(text) else None,
        }
    if tool == "write_output":
        folder = directory(base, "work", identity["session_id"], "workspace")
        data = args["text"].encode()
        write_text(folder, args["name"], data)
        checksum = digest(data)
        event(
            db, tid, "change", "保存输出草稿 " + args["name"], f"{len(data)} 字节 · SHA-256 {checksum}"
        )
        return {"name": args["name"], "sha256": checksum, "size": len(data)}
    raise Problem("未识别的工具。")


def invoke(path, ticket, tool, args):
    try:
        research = tool in research_tools.TOOLS
        reading = tool in room_files.READ
        with transaction(path, write=not (research or reading)) as db:
            identity, who = authorize(db, ticket, tool)
            if tool in room_files.TOOLS:
                room_files.validate(tool, args)
                record = room_folders.for_turn(db, identity["id"])
                if reading:
                    result = room_files.inspect(record, tool, args)
                else:
                    return room_files.write(db, record, identity["id"], tool, args)
            if tool.startswith(desktop_folders.PREFIX):
                return desktop_folders.export(db, path.parent, identity, tool, args)
            if tool in notebook.TOOLS:
                return notebook.invoke(db, identity, tool, args)
            if research:
                form, result = research_tools.evaluate(db, identity, tool, args)
            if tool in INPUTS:
                validate(tool, args)
                if tool not in ("run_python", "replay_python"):
                    return use(db, identity, who, tool, args, path.parent)
        if reading:
            with transaction(path) as db:
                identity, _ = authorize(db, ticket, tool)
                desktop_folders.current(record)
                label = room_files.READ_LABELS[tool]
                event(db, identity["id"], "file", label, args.get("path", "."))
                return result
        if research:
            # Scanning a long table must not block a pause or a revocation.
            # Recheck the ticket and grants after leaving the read snapshot.
            with transaction(path) as db:
                identity, _ = authorize(db, ticket, tool)
                return research_tools.record(db, identity, tool, form, result)
        if tool in ("run_python", "replay_python"):
            from .experiments import run

            return run(path, ticket, args, tool=tool)
        raise Problem("未登记的工作台工具。")
    except (Problem, OSError, UnicodeError) as exc:
        message = str(exc) if isinstance(exc, Problem) else "工具无法处理当前文件，请检查工作区。"
        with transaction(path) as db:
            identity = ticket_identity(db, ticket)
            event(db, identity["id"], "denied", "工具未执行或未完成", message)
        return {"error": message}
