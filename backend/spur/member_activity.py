"""Researcher-only member pages. Never use these cross-project previews as model input."""

import json

from . import rooms
from .db import one, rows, transaction

PAGE_SIZE = 24

# Show only the original assignment or public question. Internal prompts, answers
# in progress and tool logs belong in their respective conversations.
TURNS = """
    SELECT t.id,t.status,t.updated_at AS at,r.id AS room_id,
           CASE WHEN r.id IS NULL THEN c.id END AS chat_id,
           coalesce(r.title,c.title) AS place,coalesce(root.kind,'chat') AS kind,
           root.id AS root_id,coalesce(w.question_id,topic.task_id) AS question_id,
           substr(coalesce(root.task_title,root.body,t.body),1,180) AS title,
           json_extract(s.member_json,'$.name') AS author,
           r.stage,p.epoch<>r.epoch AS previous
    FROM chats c JOIN turns t ON t.chat_id=c.id
    JOIN turn_sessions s ON s.turn_id=t.id
    LEFT JOIN room_deliveries d ON d.turn_id=t.id
    LEFT JOIN room_posts p ON p.id=d.post_id
    LEFT JOIN room_posts root ON root.id=p.root_id
    LEFT JOIN task_topics topic ON topic.id=root.topic_id
    LEFT JOIN question_work w ON w.root_id=root.id
    LEFT JOIN rooms r ON r.id=p.room_id
    WHERE c.member_id=:member
"""

LIVE = """
    AND (t.session_id=c.session_id OR t.status='stopping')
    AND (r.id IS NULL OR (p.epoch=r.epoch AND r.stage<>'archived'
         AND (root.stopped_at IS NULL OR t.status='stopping')))
    AND (t.status IN ('queued','preparing','sending','running','stopping','blocked','unknown')
         OR (t.status='failed' AND r.id IS NULL AND
             NOT EXISTS (SELECT 1 FROM turns later WHERE later.chat_id=t.chat_id AND later.seq>t.seq)))
    ORDER BY t.seq DESC
"""

# A request for a decision can outlive the originating turn. Only its author
# needs that decision, even if several members worked on the same commission.
DECISIONS = """
    SELECT p.id,p.root_id,p.room_id,r.title AS place,r.stage,p.created_at AS at,
           root.kind,w.question_id,substr(p.body,1,180) AS title,'decision' AS status
    FROM room_posts p JOIN rooms r ON r.id=p.room_id AND r.epoch=p.epoch
    JOIN room_posts root ON root.id=p.root_id AND root.stopped_at IS NULL
    LEFT JOIN question_work w ON w.root_id=p.root_id
    WHERE p.sender_id=:member AND p.kind='request_decision' AND r.stage<>'archived'
      AND NOT EXISTS (SELECT 1 FROM room_posts a WHERE a.reply_to=p.id AND a.kind='decision')
"""

PENDING = f"""
    WITH attention AS ({rooms.attention_roots()})
    SELECT p.id,p.root_id,p.room_id,r.title AS place,r.stage,p.created_at AS at,
           root.kind,w.question_id,substr(coalesce(root.task_title,p.body),1,180) AS title,
           coalesce(i.reason,'waiting') AS status
    FROM room_posts p JOIN rooms r ON r.id=p.room_id AND r.epoch=p.epoch
    JOIN room_posts root ON root.id=p.root_id AND root.stopped_at IS NULL
    LEFT JOIN question_work w ON w.root_id=p.root_id
    LEFT JOIN attention i ON i.root_id=p.root_id
    WHERE p.kind IN ('brief','assign_task') AND json_extract(p.recipients_json,'$[0]')=:member
      AND r.stage<>'archived'
      AND NOT EXISTS (SELECT 1 FROM room_posts a WHERE a.root_id=p.root_id AND
          (a.kind='submit_report' OR (a.kind='submit_result' AND a.reply_to IN (p.id,p.root_id))))
      AND NOT EXISTS (SELECT 1 FROM task_failures f WHERE f.task_id=p.id)
    ORDER BY p.seq DESC
"""

PLANS = """
    SELECT q.id,q.room_id,r.title AS place,r.stage,q.updated_at AS at,q.title,q.blocker,
           'task' AS kind,q.id AS question_id,
           CASE WHEN q.blocker<>'' THEN 'obstacle'
                WHEN EXISTS (SELECT 1 FROM room_posts a WHERE a.root_id=root.id AND
                   (a.kind='submit_report' OR (a.kind='submit_result' AND a.reply_to=root.id)))
                THEN 'review' ELSE 'planned' END AS status
    FROM project_questions q JOIN rooms r ON r.id=q.room_id
    JOIN room_members m ON m.room_id=q.room_id AND m.member_id=q.owner_id
    LEFT JOIN room_posts root ON root.id=(
        SELECT p.id FROM question_work w JOIN room_posts p ON p.id=w.root_id
        WHERE w.question_id=q.id AND p.epoch=r.epoch ORDER BY p.seq DESC LIMIT 1)
    WHERE q.owner_id=:member AND r.stage<>'archived' AND q.resolution=''
"""

# Reports require an actual formal submission. Direct-chat files are a
# separate result type. Never count unpublished commission drafts as files.
RESULTS = """
    SELECT p.id AS id,p.room_id,NULL AS chat_id,p.root_id,r.title AS place,p.kind,
           substr(p.body,1,180) AS title,p.created_at AS at,
           json_extract(s.member_json,'$.name') AS author,r.stage,p.epoch<>r.epoch AS previous,
           (SELECT json_group_array(a.name) FROM post_files f JOIN artifacts a ON a.id=f.artifact_id
            WHERE f.post_id=p.id) AS files
    FROM room_posts p JOIN rooms r ON r.id=p.room_id
    JOIN turn_sessions s ON s.turn_id=p.source_turn
    WHERE p.sender_id=:member AND p.kind IN ('submit_report','submit_result')
    UNION ALL
    SELECT t.id,NULL,c.id,NULL,c.title,'files',substr(t.body,1,180),t.updated_at,
           json_extract(s.member_json,'$.name'),NULL,NULL,json_group_array(a.name)
    FROM chats c JOIN turns t ON t.chat_id=c.id JOIN artifacts a ON a.turn_id=t.id
    JOIN turn_sessions s ON s.turn_id=t.id
    WHERE c.member_id=:member AND t.status='done'
      AND NOT EXISTS (SELECT 1 FROM room_channels ch WHERE ch.chat_id=c.id)
    GROUP BY t.id
    ORDER BY at DESC,id DESC LIMIT :limit OFFSET :offset
"""

# Selections are not proof of delivery. Resolve only the immutable edition on
# a sent receipt for this member, never a peer's copy or the latest note body.
MEMORY = """
    SELECT m.id,m.version,m.version<>latest.version AS changed,
           latest.retired,substr(m.body,1,180) AS title,json_extract(ref.value,'$.scope') AS scope,
           rc.sent_at AS at,p.room_id,r.title AS place,p.root_id,r.stage,
           p.epoch<>r.epoch AS previous,t.id AS turn_id,t.status
    FROM room_deliveries d JOIN turns t ON t.id=d.turn_id
    JOIN room_posts p ON p.id=d.post_id JOIN rooms r ON r.id=p.room_id
    JOIN context_receipts rc ON rc.turn_id=t.id AND rc.sent_at IS NOT NULL
    JOIN json_each(rc.scope_json,'$.memories') ref
    JOIN memories m ON m.id=json_extract(ref.value,'$.id') AND m.version=json_extract(ref.value,'$.version')
    JOIN memories latest ON latest.id=m.id AND latest.version=(SELECT max(version) FROM memories WHERE id=m.id)
    WHERE d.member_id=:member
    ORDER BY rc.id DESC,ref.key LIMIT :limit OFFSET :offset
"""


def current(db, params):
    live = rows(db, TURNS + LIVE, params)
    entries = rows(db, DECISIONS, params) + live
    handled = {item["root_id"] for item in entries}
    for entry in rows(db, PENDING, params):
        if entry["root_id"] not in handled:
            entries.append(entry)
            handled.add(entry["root_id"])
    assigned = {item["question_id"] for item in entries if item["kind"] != "message"}
    entries.extend(task for task in rows(db, PLANS, params) if task["id"] not in assigned)
    work, help_needed = [], []
    for entry in sorted(entries, key=lambda x: x["at"], reverse=True):
        if entry["status"] in ("decision", "blocked", "unknown", "failed", "missing", "obstacle"):
            help_needed.append(entry)
        else:
            work.append(entry)
    return {"current": work, "help": help_needed}


def snapshot(path, member, view="overview", page=1):
    size = 3 if view == "overview" else PAGE_SIZE
    params = {"member": member, "offset": (page - 1) * size, "limit": size + 1}
    with transaction(path, write=False) as db:
        person = one(db, "SELECT disabled FROM members WHERE id=?", (member,))
        result = {}
        if view == "overview":
            result = {"current": [], "help": []} if person["disabled"] else current(db, params)
        if view == "history":
            items = rows(db, TURNS + " ORDER BY t.seq DESC LIMIT :limit OFFSET :offset", params)
        elif view == "memory":
            items = rows(db, MEMORY, params)
        else:
            items = rows(db, RESULTS, params)
            for item in items:
                item["files"] = json.loads(item["files"])
        return {**result, "items": items[:size], "more": len(items) > size}
