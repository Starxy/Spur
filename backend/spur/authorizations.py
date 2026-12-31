"""Apply only the intersection of personal, project and original commission grants."""

import json

from . import desktop_folders, resources
from .db import encode, now, rows


def direct(person):
    return {**resources.policy(person), "tools": resources.personal_tools(person["tools"])}


def withdrawn(old, new):
    return (
        bool(set(old["tools"]) - set(new["tools"]))
        or bool(set(old["skills"]) - set(new["skills"]))
        or resources.LEVELS.index(new["terminal"]) < resources.LEVELS.index(old["terminal"])
        or (old["environment"] == "python" and new["environment"] != "python")
    )


def restrict(granted, ceiling):
    """Preserve explicit subsets, including exact versions, and prune invalid dependencies."""
    terminal = min(granted["terminal"], ceiling["terminal"], key=resources.LEVELS.index)
    tools = set(granted["tools"]).intersection(ceiling["tools"])
    if terminal != "write" and "write_output" not in tools:
        tools = {t for t in tools if not t.startswith(desktop_folders.PREFIX)}
    python = granted["environment"] == ceiling["environment"] == "python" and (
        terminal == "write" or "run_python" in tools
    )
    return {
        **granted,
        "skills": sorted(set(granted["skills"]).intersection(ceiling["skills"])),
        "tools": sorted(tools),
        "terminal": terminal,
        "environment": "python" if python else "standard",
        "library": granted.get("library", []) if "search_material" in tools else [],
    }


def participants(original, current):
    """A later invitation within an old commission can never inherit a new grant."""
    people = {}
    for p in current:
        mid = p["member_id"]
        if mid not in original or p["disabled"]:
            continue
        before = original[mid]
        entry = restrict(before, p)
        entry["can_ask"] = before["can_ask"] and p["can_ask"]
        for key in ("materials", "library"):
            entry[key] = [item for item in entry[key] if item in p.get(key, ())]
        people[mid] = entry
    return people


def retain_independent(db, group, unchanged):
    """Move only open, self-contained direct assignments across a shared-history boundary.

    The immutable room revision and receipts retain the original authorization.
    Quoted discussions, team commissions, inherited reports and selected memories
    depend on the previous shared context and must stay behind.
    """
    if not unchanged:
        return
    roots = [
        row[0]
        for row in db.execute(
            """SELECT p.id FROM room_posts p LEFT JOIN goal_commissions g ON g.root_id=p.id
               WHERE p.room_id=? AND p.epoch=? AND p.id=p.root_id AND p.kind='assign_task'
               AND p.stopped_at IS NULL AND p.quote_turn IS NULL AND p.quote_post IS NULL
               AND g.source_report_id IS NULL AND json_extract(g.selection_json,'$.claim_review') IS NULL
               AND json_extract(p.recipients_json,'$[0]') IN (SELECT value FROM json_each(?))
               AND NOT EXISTS (SELECT 1 FROM selected_memories m WHERE m.root_id=p.id)
               AND NOT EXISTS (SELECT 1 FROM room_posts a WHERE a.root_id=p.id AND a.kind='submit_result')
               AND NOT EXISTS (SELECT 1 FROM room_posts a WHERE a.root_id=p.id
                               AND (a.quote_post IS NOT NULL OR a.quote_turn IS NOT NULL))""",
            (group["id"], group["epoch"], encode(sorted(unchanged))),
        )
    ]
    if roots:
        for table, column in (("room_channels", "scope"), ("room_posts", "root_id")):
            db.execute(
                f"""UPDATE {table} SET epoch=epoch+1 WHERE room_id=? AND epoch=?
                    AND {column} IN (SELECT value FROM json_each(?))""",
                (group["id"], group["epoch"], encode(roots)),
            )


def isolate_scopes(db, group, before, after, reason):
    """A private tool withdrawal invalidates the affected commission, not public discussion."""
    affected = set()
    for mid, old in before.items():
        new = after[mid]
        contact = old["can_ask"] and not new["can_ask"]
        if not contact and not withdrawn(old, new):
            continue
        for row in db.execute(
            """SELECT DISTINCT p.root_id,s.member_json,r.kind,c.scope
               FROM room_channels c JOIN chats h ON h.id=c.chat_id
               JOIN sessions s ON s.id=h.session_id JOIN room_posts p ON p.id=c.scope
               JOIN room_posts r ON r.id=p.root_id
               WHERE c.room_id=? AND c.epoch=? AND c.member_id=? AND c.scope<>''""",
            (group["id"], group["epoch"], mid),
        ):
            policy = resources.with_work(json.loads(row["member_json"]))
            # search_library is derived from search_material at delivery time.
            policy["tools"] = [t for t in policy["tools"] if t != "search_library"]
            if withdrawn(policy, new) or (
                contact and row["kind"] == "brief" and row["root_id"] == row["scope"]
            ):
                affected.add(row["root_id"])
    for root in sorted(affected):
        stop_scope(db, group, root, reason)


def stop_scope(db, group, root, reason):
    from . import rooms

    rooms.stop_work(db, group, reason, root=root)
    db.execute(
        """DELETE FROM grants WHERE chat_id IN (
                SELECT c.chat_id FROM room_channels c JOIN room_posts p ON p.id=c.scope
                WHERE p.root_id=?)""",
        (root,),
    )
    if not rooms.terminal(db, root):
        db.execute("UPDATE room_posts SET stopped_at=? WHERE id=?", (now(), root))


def apply_room(db, group, previous, proposed, reason, *, shared=False):
    from . import rooms, service

    before = {p["member_id"]: p for p in previous}
    after = {p["member_id"]: p for p in proposed}
    retained = before.keys() & after.keys()
    removed = {
        mid
        for mid in retained
        if any(set(before[mid][k]) - set(after[mid][k]) for k in ("materials", "library"))
    }
    if shared or removed or before.keys() != after.keys():
        independent = {mid for mid in retained - removed if not withdrawn(before[mid], after[mid])}
        retain_independent(db, group, independent)
        rooms.stop_work(db, group, reason)
        return True

    isolate_scopes(db, group, before, after, reason)
    # Existing discussions keep their own capabilities and previous access logs.
    for mid in retained:
        added = set(after[mid]["materials"]) - set(before[mid]["materials"])
        if not added:
            continue
        for item in rows(
            db,
            """SELECT c.* FROM chats c JOIN room_channels x ON c.id=x.chat_id
               WHERE x.room_id=? AND x.epoch=? AND x.member_id=? AND x.scope=''""",
            (group["id"], group["epoch"], mid),
        ):
            db.executemany("INSERT INTO grants VALUES (?,?)", [(item["id"], key) for key in added])
            service.advance(db, item, "已增加材料授权", isolate=False)
    return False


def check_transfers(db, group, reason):
    """An inherited report can also depend on a peer outside the new commission."""
    from . import continuation

    pending = rows(
        db,
        """SELECT g.source_report_id,p.id,json_extract(p.recipients_json,'$[0]') AS recipient
           FROM goal_commissions g JOIN room_posts p ON p.id=g.root_id
           WHERE p.room_id=? AND p.epoch=? AND p.stopped_at IS NULL
           AND g.source_report_id IS NOT NULL AND json_extract(g.selection_json,'$.inherited')
           AND NOT EXISTS (SELECT 1 FROM room_posts a WHERE a.root_id=p.id AND
               (a.kind='submit_report' OR (a.kind='submit_result' AND a.reply_to=p.id)))""",
        (group["id"], group["epoch"]),
    )
    for item in pending:
        source, _ = continuation.source(db, group["id"], item["source_report_id"])
        if continuation.restriction(db, source, item["recipient"], in_progress=True):
            stop_scope(db, group, item["id"], reason)
