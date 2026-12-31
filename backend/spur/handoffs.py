"""Immutable attachments, explicit forwarding and receipts for file reviews."""

import json
from pathlib import Path

from .db import Problem, encode, event, rows
from .materials import CHUNK, DOCUMENT_FORMATS, TEXT_FORMATS, digest, document_text
from .resources import can_write
from .workspace import file_bytes, snapshot

META = "a.id,a.turn_id,a.name,a.size,a.sha256"
VERDICTS = ("verified", "changes", "uncertain")
EXTRACTION = "仅核对提取的文字。工作簿可能含隐藏内容或缓存值。图表、版式与公式重算未验证。"


def attached(db, post):
    return rows(
        db,
        f"""SELECT {META} FROM post_files f JOIN artifacts a ON a.id=f.artifact_id
                    WHERE f.post_id=? ORDER BY f.rowid""",
        (post,),
    )


def verdict(db, post):
    value = db.execute(
        "SELECT verdict,fully_read FROM review_results WHERE post_id=?", (post,)
    ).fetchone()
    return dict(value) if value else None


def attach_context(db, post):
    info = {}
    files = attached(db, post["id"])
    if files:
        info["files"] = files
        info["review_required"] = post["kind"] == "assign_task"
        if any(is_document(f) for f in files):
            info["file_scope"] = EXTRACTION
    review = verdict(db, post["id"])
    if review:
        info["review"] = {
            **review,
            "files": attached(db, post["reply_to"]),
            "replays": replay_receipts(db, post["reply_to"]),
        }
        if any(is_document(f) for f in info["review"]["files"]):
            info["review"]["scope"] = EXTRACTION
    return info


def replay_receipts(db, task):
    # The lead may verify reproduction of the selected files, but must not
    # receive stdout, other files, or the reviewer's private inputs.
    receipts = []
    for item in db.execute(
        """SELECT r.artifact_id, x.sha256, x.result_json FROM experiment_replays r
        JOIN experiments x ON x.id=r.experiment_id WHERE r.task_id=? ORDER BY x.rowid""",
        (task,),
    ):
        data = json.loads(item["result_json"] or "{}")
        receipts.append(
            {
                "artifact_id": item["artifact_id"],
                "sha256": item["sha256"],
                "exit_code": data.get("exit_code"),
                "comparisons": [
                    {
                        "id": comparison["id"],
                        "same_bytes": comparison["actual"] == comparison["expected"],
                        "generated": comparison["actual"] is not None,
                    }
                    for comparison in data.get("comparisons", [])
                ],
            }
        )
    return receipts


def validate_list(value):
    if (
        not isinstance(value, list)
        or not 1 <= len(value) <= 12
        or not all(isinstance(s, str) and 0 < len(s) <= 400 for s in value)
        or len({s.casefold() for s in value}) != len(value)
    ):
        raise Problem("请选择 1 至 12 个不同的文件。")
    return value


def save_files(db, who, folder, names):
    if not can_write(who.people[who.member_id]):
        raise Problem("本次委托未获输出文件权限。")
    files = []
    size = 0
    for name in validate_list(names):
        data = file_bytes(folder, name)
        size += len(data)
        if not data or size > 32 * 1024 * 1024:
            raise Problem("提交的文件不能为空，合计最多 32 MiB。")
        files.append(snapshot(db, who.turn, name, digest(data), data))
    return files


def received(db, who, key, *, for_review=False, task=None):
    # A membership alone never grants a file. A delivery must have crossed the
    # send boundary in this commission and be no later than the caller's turn.
    item = db.execute(
        """SELECT a.*,p.id AS post_id,p.kind,p.sender_id FROM post_files f
        JOIN artifacts a ON a.id=f.artifact_id JOIN room_posts p ON p.id=f.post_id
        JOIN room_deliveries d ON d.post_id=p.id JOIN turns t ON t.id=d.turn_id
        WHERE p.root_id=? AND d.member_id=? AND f.artifact_id=?
          AND (? IS NULL OR p.id=?) AND t.session_id=(SELECT session_id FROM turns WHERE id=?)
          AND t.sent_at IS NOT NULL AND t.seq<=(SELECT seq FROM turns WHERE id=?)
          AND NOT EXISTS(SELECT 1 FROM task_failures x WHERE x.task_id=p.id)
          AND p.kind IN ('submit_result','assign_task') ORDER BY p.seq DESC LIMIT 1""",
        (who.root["id"], who.member_id, key, task, task, who.turn, who.turn),
    ).fetchone()
    if not item or (for_review and item["kind"] != "submit_result"):
        raise Problem("只能使用本次委托中实际交给你的文件。")
    if item["sha256"] != digest(item["data"]):
        raise Problem("已提交的文件校验失败，不能使用。")
    return item


def is_document(item):
    return Path(item["name"]).suffix.lower() in DOCUMENT_FORMATS


def as_text(item):
    if is_document(item):
        return document_text(Path(item["name"]).suffix.lower(), item["data"])
    if Path(item["name"]).suffix.lower() not in TEXT_FORMATS:
        raise Problem("请送审 UTF-8 文件或可提取文字的 Office、PDF 文件。")
    try:
        text = item["data"].decode("utf-8-sig")
    except UnicodeError as exc:
        raise Problem("文件不是有效的 UTF-8 文本。") from exc
    if not text.strip() or "\0" in text:
        raise Problem("请使用有效的非空文本复核。")
    return text


def forward(db, who, target, ids):
    if target == who.member_id or "read_artifact" not in who.people[target]["tools"]:
        raise Problem("请另选一位在本课题中有权读取已提交文件的成员复核。")
    for key in validate_list(ids):
        file = received(db, who, key, for_review=True)
        if file["sender_id"] == target:
            raise Problem("不能让作者复核自己的文件。")
        as_text(file)
    return ids


def read_file(db, who, args):
    from . import continuation

    key = args.get("id")
    offset = args.get("offset", 0)
    if (
        not who
        or set(args) - {"id", "offset", "task_id"}
        or ("task_id" in args and not isinstance(args["task_id"], str))
        or not isinstance(key, str)
        or type(offset) is not int
        or offset < 0
    ):
        raise Problem("请按已收到的文件编号和字符偏移读取。")
    prior = continuation.earlier_file(db, who, key) if "task_id" not in args else None
    item = prior or received(db, who, key, task=args.get("task_id"))
    text = as_text(item)
    if offset >= len(text):
        raise Problem("读取偏移已超过文件长度。")
    chunk = text[offset : offset + CHUNK]
    end = offset + len(chunk)
    db.execute(
        """INSERT INTO artifact_reads(turn_id,post_id,artifact_id,start,end,length)
        VALUES (?,?,?,?,?,?)""",
        (who.turn, item["post_id"], key, offset, end, len(text)),
    )
    event(
        db,
        who.turn,
        "artifact",
        ("读取上次提交的文件 " if prior else "读取已提交的文件 ")
        + item["name"]
        + ("（仅提取文字）" if is_document(item) else ""),
        f"第 {offset + 1}–{end} 个字符，共 {len(text)} 个字符 · SHA-256 {item['sha256']}",
    )
    return {
        "id": key,
        "sha256": item["sha256"],
        "name": item["name"],
        "text": chunk,
        **({"scope": EXTRACTION} if is_document(item) else {}),
        "offset": offset,
        "nextOffset": end if end < len(text) else None,
    }


def read_all(db, who, task, files):
    for key in files:
        end = length = 0
        for part in db.execute(
            """SELECT r.start,r.end,r.length FROM artifact_reads r
                JOIN turns t ON t.id=r.turn_id
                WHERE r.post_id=? AND r.artifact_id=? AND t.session_id=(SELECT session_id FROM turns WHERE id=?)
                ORDER BY r.start""",
            (task, key, who.turn),
        ):
            if part["start"] > end:
                return False
            length = part["length"]
            end = max(end, part["end"])
        if not length or end < length:
            return False
    return True


def replay_source(db, who, task, key):
    # Reading a result as its recipient never authorizes executing it. This
    # requires a live, directly assigned file review and a separate grant.
    from .rooms import answered

    if not who or answered(db, task):
        raise Problem("只有在本人尚未答复的文件复核任务中，才能重新运行送审脚本。")
    item = received(db, who, key, task=task)
    files = attached(db, task)
    if item["kind"] != "assign_task" or not item["name"].lower().endswith(".py"):
        raise Problem("只能重新运行本次送审的指定 Python 脚本。")
    if not read_all(db, who, task, [f["id"] for f in files]):
        raise Problem("重新运行前请用 read_artifact 读完并核查本次指定的所有文件。")
    as_text(item)
    return item, [f for f in files if f["id"] != key]


def review(db, who, task, decision):
    files = attached(db, task)
    if not files:
        if decision:
            raise Problem("只有正式文件复核任务可以给出复核结论。")
        return None
    if decision not in VERDICTS:
        raise Problem("文件复核请填写 verdict，选择 verified、changes 或 uncertain。")
    complete = read_all(db, who, task, [a["id"] for a in files])
    if not complete and decision != "uncertain":
        raise Problem("尚未完整读取复核文件。请用 read_artifact 按编号读完，或用 uncertain 说明限制。")
    return (decision, int(complete))


def link(db, post, files, review_result):
    db.executemany("INSERT INTO post_files VALUES (?,?)", [(post, key) for key in files])
    if review_result:
        db.execute("INSERT INTO review_results VALUES (?,?,?)", (post, *review_result))


def detail(db, posts):
    keys = encode(list(posts))
    for item in rows(
        db,
        f"""SELECT f.post_id,{META} FROM post_files f JOIN artifacts a ON a.id=f.artifact_id
            WHERE f.post_id IN (SELECT value FROM json_each(?)) ORDER BY f.rowid""",
        (keys,),
    ):
        posts[item.pop("post_id")]["files"].append(item)
    for item in rows(
        db,
        """SELECT * FROM review_results WHERE post_id IN (SELECT value FROM json_each(?))""",
        (keys,),
    ):
        posts[item.pop("post_id")]["review"] = item
    # Keep every attempt, including failed reviews that never produced a verdict.
    # A queued verdict stays hidden from a lead until its delivery is visible.
    for row in db.execute(
        """
        WITH visible AS (SELECT value FROM json_each(?))
        SELECT coalesce(p.id,f.task_id) AS id,e.task_id,x.id AS run,a.name,
            json_extract(x.result_json,'$.exit_code') AS code,
            json_extract(x.result_json,'$.skipped') AS skipped,
            json_extract(x.result_json,'$.comparisons') AS comparisons
        FROM experiment_replays e
        JOIN experiments x ON x.id=e.experiment_id JOIN artifacts a ON a.id=e.artifact_id
        LEFT JOIN room_posts p ON p.reply_to=e.task_id AND p.kind='submit_result'
        LEFT JOIN task_failures f ON f.task_id=e.task_id
        WHERE e.task_id IN visible AND (p.id IN visible OR f.task_id IS NOT NULL)
        ORDER BY x.rowid""",
        (keys,),
    ):
        issues = posts[row["id"]].setdefault("replay_issues", [])
        base = {"task_id": row["task_id"], "run_id": row["run"]}
        code = row["code"]
        if code != 0:
            issues.append(
                {**base, "name": row["name"], "reason": "unknown" if code is None else "failed"}
            )
        comparisons = json.loads(row["comparisons"] or "[]")
        if code == 0 and not comparisons and row["skipped"]:
            issues.append({**base, "name": row["name"], "reason": "unknown"})
        for item in comparisons:
            if item["actual"] != item["expected"]:
                issues.append(
                    {
                        **base,
                        "name": item["name"],
                        "reason": "different" if item["actual"] else "missing",
                    }
                )
