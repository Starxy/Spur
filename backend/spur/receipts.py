"""One auditable configuration per attempt, including retries before delivery."""

import json

from .db import encode, now, rows
from .materials import digest

TOKEN_FIELDS = {
    "totalTokens",
    "inputTokens",
    "outputTokens",
    "cachedInputTokens",
    "cacheWriteInputTokens",
    "reasoningOutputTokens",
    "cachedReadTokens",
    "cachedWriteTokens",
    "thoughtTokens",
}


def begin(db, job, row):
    data = job.team["data"] if job.team else {}
    project = db.execute(
        """SELECT p.root_id,p.epoch,p.quote_turn,p.quote_post,p.reply_to FROM room_deliveries d
           JOIN room_posts p ON p.id=d.post_id WHERE d.turn_id=?""",
        (job.id,),
    ).fetchone()
    goal = data.get("research_goal", {})
    prior = data.get("previous_work", {})
    scope = {
        "runtime": job.member["runtime"],
        "native_tools": job.native_tools,
        "requested_model": job.member["model"],
        "requested_effort": job.requested_effort,
        "terminal": job.member["terminal"],
        "environment": job.member["environment"],
        "tools": job.tools,
        "skills": rows(
            db,
            "SELECT id,version,sha256 FROM skills WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id",
            (encode(job.member["skills"]),),
        ),
        "materials": rows(
            db,
            "SELECT id,sha256 FROM materials WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id",
            (row["materials_json"],),
        ),
        "quote_turn": row["quote_id"],
        **(dict(project) if project else {}),
        "goal_id": goal.get("id"),
        "goal_revision": goal.get("revision"),
        "source_report_id": prior.get("report_id"),
        "references": prior.get("references", []),
    }
    if job.directory:
        scope["directory"] = job.directory
        scope["shared_cwd"] = job.shared_cwd
    if job.servers:
        scope["servers"] = [
            {"id": s["id"], "label": s["label"], "tools": [t["name"] for t in s["tools"]]}
            for s in job.servers
        ]
    if library := set(job.member.get("library", ())):
        scope["library"] = [m for m in scope["materials"] if m["id"] in library]
        scope["materials"] = [m for m in scope["materials"] if m["id"] not in library]
    if data.get("also_received"):
        scope["discussion_replies"] = [data["id"], *(r["id"] for r in data["also_received"])]
    if role := data.get("panel_role"):
        scope["panel_role"] = role
        scope["opinions"] = [
            {"turn_id": r["id"], "sha256": digest(r["body"].encode()) if r["body"] else None}
            for r in data.get("opinions", [])
        ]
    if study := data.get("study"):
        scope["study"] = {
            key: study[key]
            for key in ("role", "step", "basis", "message_id", "rounds", "limits")
            if key in study
        }
        if "signals" in study:
            scope["study"]["signals"] = [s["kind"] for s in study["signals"]]
            scope["study"]["opinions"] = [r["reply_id"] for r in study["opinions"]]
    if data.get("selected_memories"):
        scope["memories"] = [
            {"id": m["id"], "version": m["version"], "scope": m["scope"]}
            for m in data["selected_memories"]
        ]
    return db.execute(
        "INSERT INTO context_receipts(turn_id,claimed_at,scope_json) VALUES (?,?,?)",
        (job.id, now(), encode(scope)),
    ).lastrowid


def connected(db, job, model, effort, method):
    db.execute(
        """UPDATE context_receipts SET runtime_version=?,actual_model=?,effort=?,method=?
           WHERE id=? AND ended_at IS NULL""",
        (job.version, model, effort, method, job.attempt),
    )


def sent(db, job, at, role, prompt, tools):
    db.execute(
        """UPDATE context_receipts SET sent_at=?,role_sha256=?,prompt_sha256=?,
           scope_json=json_set(scope_json,'$.tools',json(?)) WHERE id=? AND ended_at IS NULL""",
        (
            at,
            digest(role.encode()) if role else None,
            digest(prompt.encode()) if prompt else None,
            encode(job.tools if tools is None else tools),
            job.attempt,
        ),
    )


def finish(db, job, outcome):
    usage = (
        {k: v for k, v in job.usage.items() if k in TOKEN_FIELDS and type(v) is int and 0 <= v < 2**63}
        if isinstance(job.usage, dict)
        else {}
    )
    db.execute(
        """UPDATE context_receipts SET outcome=?,ended_at=?,usage_json=?
           WHERE id=? AND ended_at IS NULL""",
        (outcome, now(), encode(usage) if usage else None, job.attempt),
    )


def attach(db, turns, keys):
    for t in turns.values():
        t["attempts"] = []
    for item in rows(
        db,
        """SELECT * FROM context_receipts WHERE turn_id IN (SELECT value FROM json_each(?))
           ORDER BY id""",
        (keys,),
    ):
        item["scope"] = json.loads(item.pop("scope_json"))
        item["usage"] = json.loads(item.pop("usage_json") or "null")
        turns[item.pop("turn_id")]["attempts"].append(item)
