"""Preview the actual SQL edit in a rolled-back transaction, with a stale-preview guard."""

from . import authorizations, rooms, service
from .db import Problem, encode, rows, transaction
from .materials import digest
from .models import EditMember


def outstanding(db, targets, member):
    args = {"rooms": encode(targets), "member": member}
    active = rows(
        db,
        """SELECT t.id,t.status,c.id AS chat_id,p.room_id,p.root_id,root.kind,m.name,
                  coalesce(r.title,c.title) AS place,substr(coalesce(root.task_title,t.body),1,160) AS title
           FROM turns t JOIN chats c ON c.id=t.chat_id AND c.session_id=t.session_id
           JOIN members m ON m.id=c.member_id
           LEFT JOIN room_deliveries d ON d.turn_id=t.id LEFT JOIN room_posts p ON p.id=d.post_id
           LEFT JOIN rooms r ON r.id=p.room_id LEFT JOIN room_posts root ON root.id=p.root_id
           WHERE t.status IN ('queued','preparing','sending','running','blocked','unknown') AND
             ((d.turn_id IS NULL AND c.member_id=:member) OR
              (p.room_id IN (SELECT value FROM json_each(:rooms)) AND p.epoch=r.epoch
               AND root.stopped_at IS NULL)) ORDER BY t.seq""",
        args,
    )
    # A waiting decision or unfinished handoff can have no live turn at all.
    waiting = rows(
        db,
        """SELECT p.id,p.id AS root_id,p.room_id,p.kind,r.title AS place,m.name,
                  substr(coalesce(p.task_title,p.body),1,160) AS title,
                  CASE WHEN EXISTS (SELECT 1 FROM room_posts q WHERE q.root_id=p.id
                     AND q.kind='request_decision' AND NOT EXISTS (
                     SELECT 1 FROM room_posts a WHERE a.reply_to=q.id AND a.kind='decision'))
                     THEN 'decision' ELSE 'pending' END AS status
           FROM room_posts p JOIN rooms r ON r.id=p.room_id AND p.epoch=r.epoch
           JOIN members m ON m.id=json_extract(p.recipients_json,'$[0]')
           WHERE p.room_id IN (SELECT value FROM json_each(:rooms)) AND p.id=p.root_id
             AND p.kind IN ('assign_task','brief') AND p.stopped_at IS NULL
             AND NOT EXISTS (SELECT 1 FROM room_posts a WHERE a.root_id=p.id AND
                (a.kind='submit_report' OR (a.kind='submit_result' AND a.reply_to=p.id)))
           ORDER BY p.seq""",
        args,
    )
    running = {row["root_id"] for row in active}
    return {row["id"]: row for row in [*active, *(x for x in waiting if x["id"] not in running)]}


def snapshot(db, targets, member):
    groups = {}
    for key in targets:
        group = rooms.room(db, key)
        group["people"] = {p["member_id"]: p for p in rooms.roster(db, key)}
        groups[key] = group
    chats = rows(
        db,
        """SELECT c.id,c.title,c.session_id,c.revision,
                  (SELECT count(*) FROM grants WHERE chat_id=c.id) AS materials
           FROM chats c WHERE c.member_id=? AND NOT EXISTS
             (SELECT 1 FROM room_channels WHERE chat_id=c.id) ORDER BY c.id""",
        (member,),
    )
    return groups, {c["id"]: c for c in chats}, outstanding(db, targets, member)


def compare(db, before, after, *, expanded):
    groups, chats, work = before
    current, updated, remaining = after
    result = {"rooms": [], "chats": [], "tasks": [], "work": []}
    for key, room in groups.items():
        new = current[key]
        changes = []
        for mid, prev in room["people"].items():
            person = new["people"].get(mid, {})
            lost = {
                k: sorted(set(prev.get(k, ())) - set(person.get(k, ())))
                for k in ("skills", "tools", "materials", "library")
            }
            if not person:
                result["tasks"].extend(
                    rows(
                        db,
                        """SELECT id,title,room_id,owner_id,version FROM project_questions
                       WHERE room_id=? AND owner_id=? AND resolution='' ORDER BY rowid""",
                        (key, mid),
                    )
                )
            if (
                not person
                or any(lost.values())
                or (prev["can_ask"] and not person["can_ask"])
                or any(person[k] != prev[k] for k in ("environment", "terminal"))
            ):
                changes.append(
                    {
                        "id": mid,
                        "name": prev["name"],
                        "removed": not person,
                        **lost,
                        "contact": prev["can_ask"] and not person.get("can_ask"),
                        "environment": person.get("environment")
                        if person.get("environment") != prev["environment"]
                        else None,
                        "terminal": person.get("terminal")
                        if person.get("terminal") != prev["terminal"]
                        else None,
                    }
                )
        shared = new["epoch"] != room["epoch"]
        lead = room["lead_id"] if new["lead_id"] != room["lead_id"] else None
        if shared or changes or lead:
            result["rooms"].append(
                {
                    "id": key,
                    "title": room["title"],
                    "kind": room["kind"],
                    "stage": room["stage"],
                    "revision": room["revision"],
                    "lead": lead,
                    "members": changes,
                    "shared": shared,
                }
            )
    for key, chat in chats.items():
        restart = chat["session_id"] != updated[key]["session_id"]
        if restart or expanded:
            result["chats"].append(
                {
                    "id": key,
                    "title": chat["title"],
                    "revision": chat["revision"],
                    "materials": chat["materials"],
                    "restart": restart,
                    "cleared": not updated[key]["materials"],
                }
            )
    result["work"] = [item for key, item in work.items() if key not in remaining]
    return result


def apply(path, key, form, *, preview=False, token=None):
    """Planning and applying share every validation, including cross-room dependencies."""
    personal = isinstance(form, EditMember)
    save = service.save_member if personal else rooms.save
    if not preview and token is None:
        return save(path, form, key)
    with transaction(path) as db:
        targets = [key]
        member = key if personal else None
        if personal:
            targets = [
                r[0]
                for r in db.execute(
                    "SELECT room_id FROM room_members WHERE member_id=? ORDER BY room_id", (key,)
                )
            ]
        expanded = personal and authorizations.withdrawn(
            authorizations.direct(form.model_dump()), authorizations.direct(service.member(db, key))
        )
        before = snapshot(db, targets, member)
        saved = save(db, form, key)
        impact = compare(db, before, snapshot(db, targets, member), expanded=expanded)
        version = digest(encode([key, form.model_dump(), impact]).encode())
        if preview:
            db.rollback()
            return {**impact, "token": version}
        if token != version:
            raise Problem("受影响的工作已变化。请返回设置，重新核对影响范围。")
        return saved
