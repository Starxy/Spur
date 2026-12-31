"""Immutable identity and direct-chat defaults. Room grants never come from this catalog."""

import json

from . import authorizations, resources
from .db import encode, one

IDENTITY = ("name", "role", "instructions", "color", "revision")


def remember(db, person):
    identity = {k: person[k] for k in IDENTITY}
    identity["bio"] = person.get("bio", "")
    direct = authorizations.direct(person)
    db.execute(
        "INSERT OR IGNORE INTO member_profiles VALUES (?,?,?,?)",
        (person["id"], person["revision"], encode(identity), encode(direct)),
    )


def original(db, room_id, revision):
    data = one(
        db,
        "SELECT settings_json FROM room_versions WHERE room_id=? AND revision=?",
        (room_id, revision),
    )
    settings = json.loads(data["settings_json"])
    settings["members"] = {p["member_id"]: resources.with_work(p) for p in settings["members"]}
    return settings


def at_revision(db, person, entry):
    """An old database can predate snapshots. Its first edit archives the old profile."""
    previous = db.execute(
        """SELECT identity_json FROM member_profiles WHERE member_id=? AND revision>=?
           ORDER BY revision LIMIT 1""",
        (person["id"], entry["revision"]),
    ).fetchone()
    if previous:
        person.update(json.loads(previous[0]))
    for key in ("name", "role", "color", "runtime", "model", "revision"):
        person[key] = entry[key]


def freeze(db, turn_id, chat, person, *, direct):
    """Only store a reference if a reused session no longer has the same profile."""
    base = one(db, "SELECT member_json FROM sessions WHERE id=?", (chat["session_id"],))
    if json.loads(base["member_json"])["revision"] == person["revision"]:
        return
    # A v26 room can reference a pre-upgrade revision. Until the first edit
    # its original session still holds the same identity.
    db.execute(
        """INSERT INTO turn_profiles SELECT ?,member_id,revision,? FROM member_profiles
           WHERE member_id=? AND revision>=? ORDER BY revision LIMIT 1""",
        (turn_id, direct, chat["member_id"], person["revision"]),
    )
