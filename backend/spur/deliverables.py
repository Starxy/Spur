"""Compare explicit expectations with formal file versions and signed reviews."""

import json
from pathlib import Path

from . import evidence, handoffs
from .db import encode, rows
from .materials import INPUT_FORMATS
from .resources import can_write


def review_issue(people, lead, files=(), author=None, *, native=False):
    """A lead may forward only a peer's submission to a different peer."""
    people = [p for p in people if not p["disabled"]]
    if not any(p["member_id"] == lead and "request_review" in p["tools"] for p in people):
        return "请先在课题中给负责人授权安排文件复核。"
    peers = [p for p in people if p["member_id"] != lead]
    reviewers = {p["member_id"] for p in peers if "read_artifact" in p["tools"]}
    writers = {p["member_id"] for p in peers if native or can_write(p)}
    if author:
        writers.intersection_update({author})
    if not reviewers:
        return "请先在课题中为复核人勾选“读取已提交的文件”。"
    if not writers:
        return "请在课题中给实验成员授权保存文件或使用可写终端。"
    if not any(reviewers - {writer} for writer in writers):
        return "作者和复核人必须是不同的同伴，请为另一位成员勾选“读取已提交的文件”。"
    if any(Path(name).suffix.lower() not in INPUT_FORMATS for name in files):
        return "独立复核支持 UTF-8 文件、PDF、DOCX、XLSX 和 PPTX 的文字。"
    return ""


def isolated(db, root):
    return bool(db.execute("SELECT 1 FROM isolated_reviews WHERE root_id=?", (root,)).fetchone())


def save(db, post, expected_files, require_review, isolated_review=False):
    if isolated_review:
        db.execute("INSERT INTO isolated_reviews VALUES (?)", (post,))
    if expected_files or require_review:
        db.execute(
            "INSERT INTO delivery_requirements VALUES (?,?,?)",
            (post, encode(expected_files), require_review),
        )


def requirements(db, post):
    row = db.execute("SELECT * FROM delivery_requirements WHERE post_id=?", (post,)).fetchone()
    return {
        "expected_files": json.loads(row["expected_files"]) if row else [],
        "require_review": bool(row and row["require_review"]),
        "isolated_review": isolated(db, post),
    }


def evaluate(posts, task):
    """Only submissions count. A review covers those exact artifact IDs, never a filename."""
    request = posts[task]
    brief = request["kind"] == "brief"
    files = {}
    reviews = {}
    expected = {}
    obligations = []
    submitted_by_task = {}
    replay_issues = []
    limits = []
    count = 0
    settled = {
        r["objection_id"]
        for p in posts.values()
        if p["kind"] == "submit_report"
        for r in p.get("evidence", {}).get("resolutions", [])
    }
    for post in posts.values():
        if post["id"] == task or (brief and post["kind"] == "assign_task"):
            for name in post.get("expected_files", []):
                expected.setdefault(name.casefold(), name)
                obligations.append((post["id"], name))
        if not brief and post.get("reply_to") != task:
            continue
        replay_issues.extend(post.get("replay_issues", []))
        if post["kind"] not in ("submit_result", "submit_report"):
            continue
        if post.get("evidence", {}).get("status") == "limited":
            limits.append(post["id"])
        for file in post["files"]:
            files[file["id"]] = file["name"]
            submitted_by_task.setdefault(post.get("reply_to"), set()).add(file["name"].casefold())
        if brief and post.get("review"):
            count += 1
            for file in posts[post["reply_to"]]["files"]:
                verdicts = reviews.setdefault(file["id"], set())
                if post["id"] not in settled:
                    verdicts.add(post["review"]["verdict"])
    actual = {name.casefold() for name in files.values()}
    # A researcher's overall requirement can be fulfilled by any formal return.
    # A task's own requirement can only be fulfilled by that task's reply.
    gaps = [
        {"task_id": ref, "name": name}
        for ref, name in obligations
        if name.casefold() not in (actual if ref == task else submitted_by_task.get(ref, set()))
    ]
    missing = list(dict.fromkeys(g["name"] for g in gaps))
    required = request.get("require_review", False)
    unreviewed = [
        name
        for key, name in files.items()
        if required and (not expected or name.casefold() in expected) and key not in reviews
    ]
    uncertain = [name for key, name in files.items() if "uncertain" in reviews.get(key, ())]
    changes = [name for key, name in files.items() if "changes" in reviews.get(key, ())]
    return {
        "expected_files": list(expected.values()),
        "require_review": required,
        "submitted": len(files),
        "review_count": count,
        "missing_files": missing,
        "missing_requirements": gaps,
        "replay_issues": replay_issues,
        "unreviewed_files": unreviewed,
        "uncertain_files": uncertain,
        "changes_requested": changes,
        **({"limited_posts": limits} if limits else {}),
        "incomplete": bool(
            missing
            or unreviewed
            or (required and not count)
            or uncertain
            or changes
            or replay_issues
            or limits
        ),
    }


def attach(db, posts):
    for row in db.execute(
        "SELECT root_id FROM isolated_reviews WHERE root_id IN (SELECT value FROM json_each(?))",
        (encode(list(posts)),),
    ):
        posts[row["root_id"]]["isolated_review"] = True
    for row in db.execute(
        "SELECT * FROM delivery_requirements WHERE post_id IN (SELECT value FROM json_each(?))",
        (encode(list(posts)),),
    ):
        posts[row["post_id"]].update(
            expected_files=json.loads(row["expected_files"]), require_review=bool(row["require_review"])
        )


def detail(db, posts):
    attach(db, posts)
    threads = {}
    for post in posts.values():
        thread = threads.setdefault(post["root_id"], {})
        thread[post["id"]] = post
        if post["kind"] in ("submit_report", "submit_result"):
            post["delivery_check"] = evaluate(thread, post["reply_to"] or post["root_id"])


def check(db, root, task, turn):
    # A running lead cannot peek at files in an undelivered return. For an
    # assignee, evaluate only their own task; never expose the root's brief.
    entries = rows(
        db,
        """
        SELECT p.id,p.kind,p.reply_to FROM room_posts p WHERE p.root_id=? AND
          (p.id=? OR p.reply_to=? OR (?=? AND p.kind IN ('assign_task','submit_result','submit_report')))
          AND (p.source_turn=? OR p.kind<>'submit_result' OR EXISTS(
              SELECT 1 FROM room_deliveries d JOIN turns t ON t.id=d.turn_id JOIN turns me ON me.id=?
              WHERE d.post_id=p.id AND t.session_id=me.session_id AND t.seq<=me.seq
                AND (t.sent_at IS NOT NULL OR t.id=me.id)))
        ORDER BY p.seq""",
        (root, task, task, task, root, turn, turn),
    )
    posts = {p["id"]: {**p, "files": [], "review": None} for p in entries}
    attach(db, posts)
    handoffs.detail(db, posts)
    evidence.detail(db, posts)
    return evaluate(posts, task)


def outstanding(db, *, room=None, current_only=False):
    """Use the same checks as the report, with no bodies, events or file contents."""
    records = rows(
        db,
        f"""
        SELECT p.id,p.root_id,p.room_id,p.kind,p.reply_to FROM room_posts a
        JOIN rooms r ON r.id=a.room_id AND r.stage!='archived'
        JOIN room_posts p ON p.root_id=a.root_id
        WHERE (a.kind='submit_report' OR (a.kind='submit_result' AND a.reply_to=a.root_id))
        {"AND p.room_id=:room" if room else ""}
        {"AND a.epoch=r.epoch" if current_only else ""}
        AND p.kind IN ('brief','assign_task','submit_result','submit_report')
        ORDER BY p.seq""",
        {"room": room},
    )
    if not records:
        return {}
    posts = {p["id"]: {**p, "files": [], "review": None} for p in records}
    handoffs.detail(db, posts)
    evidence.detail(db, posts)
    detail(db, posts)
    pending = {}
    for p in posts.values():
        if (
            p["kind"] == "submit_report"
            or (p["kind"] == "submit_result" and p["reply_to"] == p["root_id"])
        ) and p["delivery_check"]["incomplete"]:
            pending.setdefault(p["room_id"], set()).add(p["root_id"])
    return pending
