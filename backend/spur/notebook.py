"""A member's working observations. Never publish them as reports or decisions."""

import json
from typing import Literal

from pydantic import Field

from . import research_tools
from .db import Problem, encode, event, new_id, now, one, rows
from .materials import digest, original
from .models import Id, Input

LABELS = {"finding": "发现", "counterexample": "反例", "negative": "未奏效", "gap": "待补证据"}
PAGE = 8


class Finding(Input):
    request_id: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00]+$",
        description="自己生成的 1 至 128 字符的操作编号，仅同内容重试时复用。",
    )
    kind: Literal["finding", "counterexample", "negative", "gap"] = Field(
        description="取 finding、counterexample、negative 或 gap。"
    )
    body: str = Field(
        min_length=1,
        max_length=600,
        pattern=r"^[^\x00]+$",
        description="你对证据的解读或缺口，1 至 600 字。",
    )
    limits: str = Field(
        default="", max_length=400, pattern=r"^[^\x00]*$", description="尚不能推出什么，最多 400 字。"
    )
    next_step: str = Field(
        default="",
        max_length=300,
        pattern=r"^[^\x00]*$",
        description="建议，最多 300 字，不会触发执行。",
    )
    receipt: Id | None = Field(
        default=None, description="复制本会话检索或对表返回的 32 位 receipt，其他来源请省略。"
    )
    hit: int | None = Field(
        default=None,
        ge=1,
        le=8,
        description="仅检索回执使用。填本页 results 的序号（整数 1 至 8），不能传数组。",
    )
    experiment_id: Id | None = Field(
        default=None, description="本会话 Python 实验返回的 32 位 id，其他来源请省略。"
    )
    material_id: Id | None = Field(
        default=None, description="原件的 32 位 id，与 quote 配对。其他来源请省略。"
    )
    quote: str = Field(
        default="",
        max_length=480,
        pattern=r"^[^\x00]*$",
        description="原件中的唯一、连续原文，最多 480 字。",
    )


class Recall(Input):
    query: str = Field(
        default="",
        max_length=100,
        pattern=r"^[^\x00]*$",
        description="按记录内容检索，省略时按最新排列。",
    )
    offset: int = Field(default=0, ge=0, le=100000, description="从 0 起的整数，翻页用 next_offset。")


TOOLS = {
    "record_finding": (
        "在本人研究记录中保存发现、反例、未奏效的路线或缺口。除 gap 外选择一种来源：检索或对表 receipt、"
        "experiment_id，或 material_id 加 quote。不发消息，不能代替正式提交结果。",
        Finding,
    ),
    "recall_findings": ("查本人在本次会话内记录的发现和缺口，不会带入其他人的记录。", Recall),
}


def describe(name):
    description, model = TOOLS[name]
    return {
        "name": name,
        "description": description,
        "annotations": {
            "readOnlyHint": name == "recall_findings",
            "destructiveHint": False,
            "openWorldHint": False,
        },
        "inputSchema": model.model_json_schema(),
    }


def source(db, identity, form):
    count = sum(bool(value) for value in [form.receipt, form.material_id, form.experiment_id])
    if count > 1 or (not count and form.kind != "gap"):
        raise Problem("请为每条记录选择一个来源。仅待补证据可暂不注明来源。")
    if bool(form.material_id) != bool(form.quote) or form.hit and not form.receipt:
        raise Problem("原件与摘录必须成对填写，hit 仅限检索回执。")
    if form.material_id:
        research_tools.authorized(db, identity, [form.material_id])
        item = original(db, form.material_id)
        start = item["extracted"].find(form.quote)
        if start < 0 or item["extracted"].find(form.quote, start + 1) >= 0:
            raise Problem("摘录不能唯一定位。请从 read_material 复制一处连续原文，并包含必要的上下文。")
        return {
            "type": "material",
            "id": form.material_id,
            "name": item["name"],
            "sha256": item["sha256"],
            "start": start,
            "excerpt": form.quote,
        }
    if form.experiment_id:
        run = one(
            db,
            """SELECT id,turn_id,script,sha256,result_json FROM experiments
                        WHERE id=? AND session_id=? AND result_json IS NOT NULL""",
            (form.experiment_id, identity["session_id"]),
        )
        result = json.loads(run.pop("result_json"))
        return {
            "type": "experiment",
            **run,
            "exit_code": result.get("exit_code"),
            "error": result.get("error"),
        }
    if form.receipt:
        one(
            db,
            """SELECT 1 FROM research_runs r JOIN turns t ON r.turn_id=t.id
                   WHERE r.id=? AND t.session_id=?""",
            (form.receipt, identity["session_id"]),
        )
        run = research_tools.detail(db, form.receipt)
        result = run["result"]
        research_tools.authorized(db, identity, [s["id"] for s in result["scope"]])
        ref = {"type": "research", **{k: run[k] for k in ("id", "turn_id", "summary", "sha256", "tool")}}
        if form.hit:
            if form.hit > len(result.get("results", [])):
                raise Problem("hit 请选择本页 results 中真实存在的条目，从 1 开始。")
            if result["results"][form.hit - 1].get("field") in ("catalog", "name"):
                raise Problem("目录或文件名不能作为正文依据，请先查阅原件。")
            ref["hit"] = form.hit
        return ref
    return None


def unpack(row):
    result = dict(row)
    result["source"] = json.loads(result.pop("source_json"))
    return result


INFO = "id,turn_id,kind,body,limits,next_step,source_json,created_at"


def record(db, identity, form):
    sid = identity["session_id"]
    checksum = digest(encode(form.model_dump()).encode())
    previous = db.execute(
        "SELECT id,request_sha256 FROM findings WHERE session_id=? AND request_id=?",
        (sid, form.request_id),
    ).fetchone()
    if previous:
        if previous["request_sha256"] != checksum:
            raise Problem("此操作编号已保存过不同的研究记录，请核对原记录。")
        return {"id": previous["id"], "duplicate": True}
    ref = source(db, identity, form)
    key = new_id()
    db.execute(
        """INSERT INTO findings VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (
            key,
            identity["id"],
            sid,
            form.request_id,
            checksum,
            form.kind,
            form.body,
            form.limits,
            form.next_step,
            encode(ref),
            now(),
        ),
    )
    event(db, identity["id"], "finding", "记下" + LABELS[form.kind], form.body)
    return {"id": key, "status": "recorded"}


def invoke(db, identity, tool, args):
    form = research_tools.parse(tool, TOOLS[tool][1], args)
    if tool == "record_finding":
        return record(db, identity, form)
    matches = rows(
        db,
        f"""SELECT {INFO} FROM findings WHERE session_id=?
          AND (instr(body,?) OR instr(limits,?) OR instr(next_step,?))
          ORDER BY rowid DESC LIMIT ? OFFSET ?""",
        (identity["session_id"], form.query, form.query, form.query, PAGE + 1, form.offset),
    )
    event(db, identity["id"], "finding", "查阅本会话的研究记录", f"返回 {min(len(matches), PAGE)} 条")
    return {
        "findings": [unpack(r) for r in matches[:PAGE]],
        "next_offset": form.offset + PAGE if len(matches) > PAGE else None,
    }


def handoff(db, root, recipient):
    # The researcher may explicitly bring the original owner's notes back to
    # that owner. Never include a helper's notebook or another review session.
    for row in db.execute(
        f"""SELECT {INFO} FROM findings WHERE turn_id IN (
        SELECT t.id FROM turns t JOIN room_channels c ON c.chat_id=t.chat_id
        WHERE c.scope=? AND c.member_id=? AND t.sent_at IS NOT NULL)
        ORDER BY rowid DESC LIMIT 16""",
        (root["id"], recipient),
    ):
        entry = unpack(row)
        lines = [f"成员的{LABELS[entry['kind']]}：{entry['body']}"]
        if entry["limits"]:
            lines.append("范围与限制　" + entry["limits"])
        if entry["next_step"]:
            lines.append("当时的建议　" + entry["next_step"])
        if ref := entry["source"]:
            name = ref.get("name") or ref.get("script") or ref.get("summary")
            lines.append(f"当时的依据　{name} · {ref['sha256']}")
        yield {
            "id": entry["id"],
            "kind": "finding",
            "created_at": entry["created_at"],
            "body": "\n".join(lines),
            "verdict": None,
        }
