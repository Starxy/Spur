"""A researcher can re-use selected sources, never another native session."""

import json
from pathlib import Path

from . import deliverables, evidence, notebook, resources, science, supervision
from .db import Problem, encode, one, rows
from .materials import INPUT_FORMATS, digest


def checksum(value):
    return digest((value if isinstance(value, str) else encode(value)).encode())


def source(db, room_id, report_id):
    report = one(
        db,
        """SELECT * FROM room_posts WHERE room_id=? AND id=? AND sender_id IS NOT NULL
           AND (kind='submit_report' OR (kind='submit_result' AND reply_to=root_id))""",
        (room_id, report_id),
    )
    root = one(db, "SELECT * FROM room_posts WHERE id=?", (report["root_id"],))
    if science.review_selection(db, root["id"]):
        raise Problem("请从被复核的原报告继续，可另选独立复核意见。")
    if (
        root["kind"] not in ("brief", "assign_task")
        or root["stopped_at"]
        or json.loads(root["recipients_json"]) != [report["sender_id"]]
    ):
        raise Problem("请从研究者收到的正式报告或直接指派结果继续。")
    return root, report


def retained(before, person, in_progress):
    if not person or person["disabled"]:
        return False
    return (
        person["duty"] == before["duty"]
        and (in_progress or all(person[k] == before[k] for k in ("runtime", "model")))
        and (not before["can_ask"] or person["can_ask"])
        and all(set(before[k]) <= set(person[k]) for k in ("skills", "tools", "materials"))
        and set(before.get("library", [])) <= set(person.get("library", []))
        and resources.LEVELS.index(before["terminal"]) <= resources.LEVELS.index(person["terminal"])
        and (before["environment"] == "standard" or person["environment"] == "python")
    )


def restriction(db, root, recipient, *, in_progress=False):
    """Check every contributing epoch. Re-enrolling a member cannot undo a revocation.

    A report can quote a peer's calculation even when the author didn't see their
    inputs. Compare each participant's own grants; never list those inputs to the lead.
    """
    if json.loads(root["recipients_json"]) != [recipient]:
        return "接收人已更换。请另写可分享的问题，旧报告、判据和附件不会转交。"
    versions = rows(
        db,
        """SELECT revision,settings_json FROM room_versions
                            WHERE room_id=? ORDER BY revision""",
        (root["room_id"],),
    )
    settings = {}
    for entry in versions:
        v = json.loads(entry["settings_json"])
        v["members"] = {m["member_id"]: resources.with_work(m) for m in v["members"]}
        settings[entry["revision"]] = v
    # Also cover inherited conclusions. Stop at an explicit, content-free transfer.
    while True:
        original = settings[root["revision"]]
        participants = db.execute(
            """SELECT DISTINCT d.member_id,
                      json_extract(s.member_json,'$.instructions') IS m.instructions AS same_instructions
               FROM room_posts p JOIN room_deliveries d ON d.post_id=p.id
               JOIN turns t ON t.id=d.turn_id JOIN sessions s ON s.id=t.session_id
               JOIN members m ON m.id=d.member_id WHERE p.root_id=? AND t.sent_at IS NOT NULL""",
            (root["id"],),
        )
        parties = {recipient}
        for mid, same_instructions in participants:
            # A claim reviewer works without their personal instructions.
            if (
                not in_progress
                and not same_instructions
                and not science.review_selection(db, root["id"])
            ):
                return "参与成员的工作指令已变更。请另写可分享的问题，旧内容不会带入。"
            parties.add(mid)
        for rev, v in settings.items():
            if rev < root["revision"]:
                continue
            if (
                v["stage"] == "archived"
                or (root["kind"] == "brief" and v["lead_id"] != recipient)
                or not all(
                    retained(original["members"][mid], v["members"].get(mid), in_progress)
                    for mid in parties
                )
            ):
                return "原委托涉及的成员、职责或授权已有收回或变更。请另写可分享的问题，旧内容不会带入。"
        link = db.execute("SELECT * FROM goal_commissions WHERE root_id=?", (root["id"],)).fetchone()
        if (
            not link
            or not link["source_report_id"]
            or not json.loads(link["selection_json"]).get("inherited")
        ):
            return ""
        for review in science.selected_reviews(db, root["id"]):
            if reason := restriction(db, review, review["reviewer"], in_progress=in_progress):
                return reason
        root, _ = source(db, root["room_id"], link["source_report_id"])


def notes(db, root, recipient, *, in_progress=False):
    # Delivered messages, plus individually selectable, researcher-facing reviews.
    # No draft, failure notice, private peer conversation or chat.
    items = rows(
        db,
        """SELECT p.id,p.body,p.kind,p.created_at,r.verdict FROM room_posts p
           JOIN room_deliveries d ON d.post_id=p.id JOIN turns t ON t.id=d.turn_id
           JOIN room_channels c ON c.chat_id=t.chat_id
           LEFT JOIN review_results r ON r.post_id=p.id
           WHERE p.root_id=? AND d.member_id=? AND c.scope=p.root_id AND t.sent_at IS NOT NULL
           AND ((p.sender_id IS NULL AND p.kind IN ('decision','follow_up')
               AND NOT EXISTS (SELECT 1 FROM supervision_events s WHERE s.post_id=p.id)
               AND NOT EXISTS (SELECT 1 FROM task_failures f WHERE f.notice_id=p.id)
               AND NOT EXISTS (SELECT 1 FROM goal_revisions g WHERE g.post_id=p.id))
               OR r.post_id IS NOT NULL)
           ORDER BY p.seq""",
        (root["id"], recipient),
    )
    # A human may have placed the actual criterion in a cited public decision.
    # Follow that exact reference only, never the surrounding room discussion.
    if root["quote_post"]:
        cited = rows(
            db,
            """SELECT id,body,kind,created_at,NULL AS verdict FROM room_posts
               WHERE room_id=? AND epoch=? AND id=? AND id=root_id AND sender_id IS NULL
                 AND kind IN ('decision','note','message')""",
            (root["room_id"], root["epoch"], root["quote_post"]),
        )
        items = [*cited, *items]
    items.extend(notebook.handoff(db, root, recipient))
    for review in science.reviews(db, root):
        if restriction(db, review, review["reviewer"], in_progress=in_progress):
            continue
        items.append(
            {
                "id": review["result"],
                "kind": "claim_review",
                "created_at": review["submitted"],
                "verdict": None,
                "body": science.review_text(review),
            }
        )
    for item in items:
        item["sha256"] = checksum(item["body"])
    return items


def material_refs(db, root, recipient):
    """Highlight exact versions without changing who can read which originals."""
    return rows(
        db,
        """SELECT m.id,m.name,m.sha256,m.id NOT IN (
               SELECT j.value FROM room_deliveries d JOIN turns t ON t.id=d.turn_id
               JOIN access_log a ON a.chat_id=t.chat_id AND a.revision=t.revision,
                    json_each(a.materials_json) j
               WHERE d.post_id=? AND d.member_id=?
           ) AS added
           FROM room_members p, json_each(p.materials_json) j JOIN materials m ON m.id=j.value
           WHERE p.room_id=? AND p.member_id=? ORDER BY added DESC,m.name,m.id""",
        (root["id"], recipient, root["room_id"], recipient),
    )


def files(db, root, recipient):
    return rows(
        db,
        """SELECT a.id,a.name,a.sha256,a.size,p.id AS post_id FROM room_posts p
           JOIN post_files f ON f.post_id=p.id JOIN artifacts a ON a.id=f.artifact_id
           JOIN room_deliveries d ON d.post_id=p.id JOIN turns t ON t.id=d.turn_id
           JOIN room_channels c ON c.chat_id=t.chat_id
           WHERE p.root_id=? AND p.kind='submit_result' AND t.sent_at IS NOT NULL
             AND d.member_id=? AND c.scope=p.root_id ORDER BY p.seq,f.rowid""",
        (root["id"], recipient),
    )


def previous_report(db, report):
    check = deliverables.check(db, report["root_id"], report["root_id"], report["source_turn"])
    values = evidence.preview(db, report)
    published = evidence.public_summary(db, report["id"]) or {}
    research = science.preview(db, report)
    return {
        "id": report["id"],
        "body": report["body"],
        "author_id": report["sender_id"],
        "created_at": report["created_at"],
        "sha256": checksum(report["body"]),
        "delivery_check": check,
        **({"values": values} if values else {}),
        **({"science": research} if research else {}),
        **({"needs_recheck": published["needs_recheck"]} if published.get("needs_recheck") else {}),
        **({"limitations": published["limitations"]} if published.get("limitations") else {}),
    }


def preview(db, group, report_id, recipient, *, team):
    from . import goals, rooms

    rooms.active(group)
    people = {p["member_id"]: p for p in rooms.roster(db, group["id"])}
    if (
        recipient not in people
        or people[recipient]["disabled"]
        or (team and group["lead_id"] != recipient)
    ):
        raise Problem("请核对当前接收人和委托方式。")
    root, report = source(db, group["id"], report_id)
    head = goals.check_source(db, group, root)
    reason = restriction(db, root, recipient)
    person = people[recipient]
    prior = goals.current(db, root["id"])
    data = {
        "source_report_id": report_id,
        "source_root_id": root["id"],
        "revision": group["revision"],
        "goal_revision": head,
        "goal_follow_ups_used": supervision.budget(db, root["id"])["goal_used"],
        "recipient": recipient,
        "kind": "brief" if team else "assign_task",
        "restriction": reason,
        "goal": None,
        "report": None,
        "notes": [],
        "files": [],
        "material_refs": [],
        "materials": person["materials"],
    }
    if not reason:
        data.update(
            goal=goals.spec(prior, root),
            report=previous_report(db, report),
            notes=notes(db, root, recipient),
            material_refs=material_refs(db, root, recipient),
        )
        if team and "read_artifact" in person["tools"]:
            data["files"] = [
                f for f in files(db, root, recipient) if Path(f["name"]).suffix.lower() in INPUT_FORMATS
            ]
    data["preview_sha256"] = checksum(data)
    return data


def validate(db, group, form):
    selected = form.continuation
    offer = preview(db, group, selected.source_report_id, form.recipients[0], team=form.kind == "brief")
    if selected.preview_sha256 != offer["preview_sha256"]:
        raise Problem("目标、来源或权限已更改，请重新核对交接预览。")
    if selected.report and not offer["report"]:
        raise Problem("旧报告不能发给当前接收人。")
    for name in ("notes", "files", "material_refs"):
        keys = getattr(selected, name)
        if len(set(keys)) != len(keys) or set(keys) - {x["id"] for x in offer[name]}:
            raise Problem("请只选用预览中可分享的记录和文件版本。")
    return offer


def selection(form, offer):
    if not offer:
        return {}
    choice = form.continuation
    return {
        "inherited": not offer["restriction"],
        "report": choice.report,
        "notes": choice.notes,
        "files": choice.files,
        "material_refs": choice.material_refs,
    }


def context(db, link, recipient):
    selected = json.loads(link["selection_json"])
    if not selected.get("inherited"):
        return {}
    record = one(db, "SELECT room_id FROM room_posts WHERE id=?", (link["root_id"],))
    root, report = source(db, record["room_id"], link["source_report_id"])
    if reason := restriction(db, root, recipient, in_progress=True):
        raise Problem(reason)
    result = {"report_id": report["id"], "root_id": root["id"], "references": []}
    if selected["report"]:
        result["report"] = previous_report(db, report)
        result["references"].append({"id": report["id"], "sha256": result["report"]["sha256"]})
    for name, collect in (("notes", notes), ("files", files), ("material_refs", material_refs)):
        if selected.get(name):
            items = (
                notes(db, root, recipient, in_progress=True)
                if name == "notes"
                else collect(db, root, recipient)
            )
            result[name] = [v for v in items if v["id"] in selected[name]]
            if len(result[name]) != len(selected[name]):
                raise Problem("交接来源已变化，请重新核对授权和版本。")
            result["references"].extend({"id": v["id"], "sha256": v["sha256"]} for v in result[name])
    return {"previous_work": result}


def earlier_file(db, who, key):
    """Reading a selected earlier file never grants forwarding, review or execution."""
    if who.isolated or "assign_task" not in who.tools:
        return None
    link = db.execute("SELECT * FROM goal_commissions WHERE root_id=?", (who.root["id"],)).fetchone()
    if not link or key not in json.loads(link["selection_json"]).get("files", []):
        return None
    root, _ = source(db, who.group["id"], link["source_report_id"])
    if restriction(db, root, who.member_id, in_progress=True):
        return None
    item = next((f for f in files(db, root, who.member_id) if f["id"] == key), None)
    if not item:
        return None
    record = one(db, "SELECT * FROM artifacts WHERE id=?", (key,))
    if item["sha256"] != digest(record["data"]):
        raise Problem("已提交的文件校验失败，不能使用。")
    return {**record, "post_id": item["post_id"]}
