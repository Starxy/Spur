"""Read-only, personal project inbox. Shared room previews never use this text."""

from . import deliverables, rooms
from .db import encode, rows, transaction

# Only the author's name and avatar at the time of the submission. Loading the
# whole room here would fetch private threads, authorizations and tool logs.
POST_PREVIEW = """
    SELECT p.id,p.room_id,p.epoch,p.root_id,p.kind,substr(p.body,1,180) AS text,p.created_at,
           json_extract(s.member_json,'$.name') AS author,json_extract(s.member_json,'$.color') AS color
    FROM room_posts p JOIN rooms r ON r.id=p.room_id AND r.epoch=p.epoch
    JOIN turns t ON t.id=p.source_turn JOIN sessions s ON s.id=t.session_id
    WHERE r.kind='project' AND r.stage!='archived'
"""
RETURNED = "(p.kind='submit_report' OR (p.kind='submit_result' AND p.reply_to=p.root_id))"


def snapshot(path, room=None, limit=5):
    with transaction(path, write=False) as db:
        pending = deliverables.outstanding(db, room=room, current_only=True)
        outstanding = {root for roots in pending.values() for root in roots}
        args = {"room": room, "limit": limit + 1, "review": encode(sorted(outstanding))}
        # A direct equality lets SQLite use the room_feed index when filtered.
        preview = POST_PREVIEW + (" AND p.room_id=:room" if room else "")
        decisions = rows(
            db,
            preview
            + """
            AND r.stage='active' AND p.kind='request_decision'
            AND EXISTS (SELECT 1 FROM room_posts root WHERE root.id=p.root_id AND root.stopped_at IS NULL)
            AND NOT EXISTS (SELECT 1 FROM room_posts a WHERE a.reply_to=p.id AND a.kind='decision')
            ORDER BY p.seq DESC""",
            args,
        )
        review = (
            rows(
                db,
                preview
                + f"""
            AND r.stage='active' AND {RETURNED}
            AND p.root_id IN (SELECT value FROM json_each(:review)) ORDER BY p.seq DESC""",
                args,
            )
            if outstanding
            else []
        )
        issues = rows(
            db,
            f"""
            WITH attention AS ({rooms.attention_roots(scoped=bool(room))})
            SELECT p.id,p.room_id,p.epoch,p.kind,p.created_at,q.title AS text,a.reason
            FROM attention a JOIN rooms r ON r.id=a.room_id
            JOIN room_posts p ON p.id=a.root_id
            LEFT JOIN question_work w ON w.root_id=p.id
            LEFT JOIN project_questions q ON q.id=w.question_id
            WHERE r.kind='project' AND r.stage='active'
            AND p.id NOT IN (SELECT value FROM json_each(:review))
            ORDER BY p.seq DESC""",
            args,
        )
        # A live commission gets its own receipt/decision above. A return can
        # invite a judgment, but only the researcher resolves a question.
        questions = rows(
            db,
            f"""
            SELECT q.id,q.room_id,r.epoch,q.title AS text,q.blocker,m.name AS owner,
                   EXISTS(SELECT 1 FROM question_work w WHERE w.question_id=q.id) AS has_work,
                   EXISTS(SELECT 1 FROM task_topics tt JOIN room_posts msg ON msg.topic_id=tt.id
                          WHERE tt.task_id=q.id AND msg.epoch=r.epoch) AS discussed,
                   result.id AS report_id,q.updated_at AS created_at
            FROM project_questions q JOIN rooms r ON r.id=q.room_id
            LEFT JOIN room_members rm ON rm.room_id=q.room_id AND rm.member_id=q.owner_id
            LEFT JOIN members m ON m.id=rm.member_id AND m.disabled=0
            LEFT JOIN room_posts root ON root.id=(
                SELECT p.id FROM question_work w JOIN room_posts p ON p.id=w.root_id
                WHERE w.question_id=q.id AND p.epoch=r.epoch AND p.room_id=r.id
                ORDER BY p.seq DESC LIMIT 1)
            LEFT JOIN room_posts result ON result.root_id=root.id AND
                (result.kind='submit_report' OR (result.kind='submit_result' AND result.reply_to=root.id))
            WHERE r.kind='project' AND r.stage='active' AND q.resolution=''
              {"AND q.room_id=:room" if room else ""}
              AND (root.id IS NULL OR root.stopped_at IS NOT NULL OR result.id IS NOT NULL)
              AND (result.id IS NULL OR root.id NOT IN (SELECT value FROM json_each(:review)))
            ORDER BY result.seq DESC,q.updated_at DESC,q.rowid""",
            args,
        )
        reports = rows(db, preview + f" AND {RETURNED} ORDER BY p.seq DESC LIMIT :limit", args)
        for report in reports:
            report["incomplete"] = report["root_id"] in outstanding
        return {
            "decisions": decisions,
            "review": review,
            "issues": issues,
            "questions": questions,
            "reports": reports[:limit],
            "more": len(reports) > limit,
        }
