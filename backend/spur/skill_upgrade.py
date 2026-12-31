"""Retire only unmodified distributions. Preserve user versions and historical receipts."""

import json
import logging
import re
from pathlib import Path

from . import profiles, resources, rooms, service, skill_packages, starters
from .db import Problem, encode, now, rows

LOG = logging.getLogger(__name__)
REASON = "更新内置科研技能"

# Package digests include the original slug, every filename and every byte.
# The first five shipped before independent panels. The hypothesis package
# was also distributed in two versions, both of which may still be granted.
REPLACEMENTS = {
    "e793f5c342c8b110c05a4bba7eb3c4a521f8058896feed3f79be37a467b99e07": ("sources",),
    "3a9c1f8636e8e9877ab73a579eb0551564a9b15c58bf5209b371e157bb965bbd": ("review",),
    "7a6ada5fc947358dbf48810c15c802975876a836266198eab53cdcd961bf8a65": ("synthesize",),
    "354403857a78bbdbe8f4d41722fe7aa3d43497db97789ee43e9ebe9e8fa8b5a1": ("frame", "hypotheses"),
    "3f70214380b968cbe71c87961edbc632752b7e2514f88c4be5c05abad8a40ab3": ("literature", "reading"),
    "166b7ef08078ff0c4a80b042e35f31b478b076f726a72029a1df350c039f9a68": ("critique", "sources"),
    "46caa63aa0aa89955fb7e99501942a8277572b3c2b25128d44f9891e24a77660": ("frame", "review"),
    "5fdc6e6cbd44e2df258c86e5d38e29a850ad74887b708e5eecb10a5c0ef5ac34": ("hypotheses", "review"),
    "647d075ad2d9760d15f463c578364f9887d171538a36f58180a0bf4e85177514": ("hypotheses", "review"),
    "985715663be3ecabcd5eb8580c690635e9ab0bd7398bcd0f2151d70a95d1a880": ("synthesize",),
    "9ff7b422be831326006d31af5615a791f5b43aaa29361d027f920dc97beca844": (
        "sources",
        "literature",
        "reading",
        "review",
    ),
}


def replace_grants(settings, old, available):
    selected = settings["skills"]
    keep = set(selected) - old.keys()
    for sid in selected:
        if sid not in old:
            continue
        for key in REPLACEMENTS[old[sid][0]["sha256"]]:
            group = starters.group((key,), related=True)
            for item in group:
                needed = starters.group((item,))
                if all(k in available for k in needed):
                    updated = keep.union(available[k] for k in needed)
                    if len(updated) <= 24:
                        keep = updated
    settings["skills"] = sorted(keep)


def retire(db, paths, available):
    """Rebind current grants in the catalog transaction. Never edit frozen records."""
    old = {}
    for sid, sha in db.execute("SELECT id,sha256 FROM skills"):
        if sha in REPLACEMENTS:
            old[sid] = resources.skill_snapshot(db, sid)
    if not old:
        return []
    # Do not switch the methods underneath unfinished or retryable work.
    if db.execute(
        """SELECT 1 FROM turns t JOIN turn_sessions s ON s.turn_id=t.id
           JOIN json_each(s.member_json,'$.skills') j
           WHERE t.status NOT IN ('done','cancelled','closed','failed')
             AND j.value IN (SELECT value FROM json_each(?)) LIMIT 1""",
        (encode(list(old)),),
    ).fetchone():
        LOG.info("Deferring skill migration until outstanding work is resolved")
        return []

    people, projects = set(), set()
    for table in ("member_work", "room_work"):
        for row in rows(db, f"SELECT rowid,* FROM {table}"):
            settings = json.loads(row["settings_json"])
            if old.keys().isdisjoint(settings.get("skills", ())):
                continue
            mid = row["member_id"]
            if table == "member_work":
                people.add(mid)
                choices = available
            else:
                projects.add(row["room_id"])
                permitted = service.member(db, mid)["skills"]
                choices = {k: sid for k, sid in available.items() if sid in permitted}
            replace_grants(settings, old, choices)
            db.execute(
                f"UPDATE {table} SET settings_json=? WHERE rowid=?", (encode(settings), row["rowid"])
            )
    for mid in people:
        db.execute("UPDATE members SET revision=revision+1,updated_at=? WHERE id=?", (now(), mid))
        profiles.remember(db, service.member(db, mid))
        projects.update(
            r[0] for r in db.execute("SELECT room_id FROM room_members WHERE member_id=?", (mid,))
        )
    for rid in projects:
        db.execute("UPDATE rooms SET revision=revision+1,updated_at=? WHERE id=?", (now(), rid))
        rooms.snapshot(db, rid, REASON)

    copies = [(paths.skills / skill["slug"], files) for skill, files in old.values()]
    sessions = rows(
        db,
        """
        WITH installed AS (
            SELECT id,member_json FROM sessions
            UNION ALL
            SELECT s.id,s.member_json FROM turn_profiles p JOIN turn_sessions s ON s.turn_id=p.turn_id
            WHERE p.direct
        )
        SELECT s.id,c.id AS current_chat,json_group_array(DISTINCT j.value) AS skills
        FROM installed s LEFT JOIN chats c ON c.session_id=s.id
        JOIN json_each(s.member_json,'$.skills') j
        WHERE j.value IN (SELECT value FROM json_each(?)) GROUP BY s.id""",
        (encode(list(old)),),
    )
    for session in sessions:
        if session["current_chat"]:
            chat = dict(
                db.execute("SELECT * FROM chats WHERE id=?", (session["current_chat"],)).fetchone()
            )
            service.advance(db, chat, REASON, isolate=True)
        if not re.fullmatch("[a-f0-9]{32}", session["id"]):
            continue
        folder = paths.root / "work" / session["id"] / "workspace"
        for sid in json.loads(session["skills"]):
            name = resources.skill_name(sid)
            if skill_packages.standard_slug(name):
                copies.append(
                    (resources.skill_path(folder, name).parent, resources.native_files(name, *old[sid]))
                )

    for sid, (skill, _) in old.items():
        db.execute("DELETE FROM skill_package_files WHERE skill_id=?", (sid,))
        db.execute("DELETE FROM skills WHERE id=?", (sid,))
        db.execute(
            "DELETE FROM skill_sources WHERE family=? AND NOT EXISTS (SELECT 1 FROM skills WHERE family=?)",
            (skill["family"], skill["family"]),
        )
    return copies


def remove_copies(copies: list[tuple[Path, dict]]):
    """Only remove verified files. Never recursively delete an authoring directory."""
    for folder, expected in copies:
        try:
            if not folder.is_dir():
                continue
            current = skill_packages.load(folder)
            if current.ignored or current.files != expected:
                continue
            directories = {folder}
            for relative in expected:
                path = folder / relative
                path.unlink()
                directories.update(parent for parent in path.parents if parent.is_relative_to(folder))
            for directory in sorted(directories, key=lambda p: len(p.parts), reverse=True):
                directory.rmdir()
        except (OSError, Problem):
            LOG.warning("Kept an unavailable or changed skill copy: %s", folder.name)
