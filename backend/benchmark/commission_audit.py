"""Compare completed commissions on one desktop. Read-only; print counts, never prompts or IDs."""

import argparse
import csv
import hashlib
import io
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from pathlib import Path


def receipts(db, selected):
    """Each actual delivery counts once, including a delivery with several replies."""
    turns = db.execute(
        """SELECT t.id,t.session_id,t.status,d.member_id,r.scope_json,r.actual_model,r.effort,
                r.usage_json,r.sent_at
           FROM room_deliveries d JOIN turns t ON t.id=d.turn_id
           LEFT JOIN context_receipts r ON r.turn_id=t.id AND r.sent_at IS NOT NULL
           WHERE d.post_id IN (SELECT value FROM json_each(?))
           ORDER BY t.seq,r.id""",
        (selected,),
    ).fetchall()
    if not turns or any(t["status"] != "done" or not t["sent_at"] for t in turns):
        raise ValueError("存在未完成或无发送回执的投递。请在本轮完成后核对。")
    scopes = {}
    last_usage = {}
    agy_usage = []
    codex_last = {}
    signatures = set()
    for t in turns:
        if t["id"] in scopes:
            raise ValueError("有投递出现多次发送回执，需单独核查。")
        scope = json.loads(t["scope_json"])
        grants = frozenset(
            (group, m["id"], m["sha256"])
            for group in ("materials", "library")
            for m in scope.get(group, [])
        )
        scopes[t["id"]] = grants
        signatures.add((t["member_id"], scope["runtime"], t["actual_model"], t["effort"], grants))
        usage = json.loads(t["usage_json"] or "{}")
        last_usage[t["session_id"]] = usage.get("totalTokens")
        if scope["runtime"] == "agy":
            agy_usage.append(usage.get("totalTokens"))
        elif scope["runtime"] == "codex":
            codex_last[t["session_id"]] = usage.get("totalTokens")
    if any(model is None for _, _, model, _, _ in signatures):
        raise ValueError("回执缺实际型号，无法比较。")
    # Codex reports thread totals. ACP sends usage with each prompt response.
    # Keep both readings visible, without turning cache hits into a price.
    tokens = {
        "last_total_tokens_per_session_summed": sum(last_usage.values())
        if None not in last_usage.values()
        else None,
        "codex_last_totals": sum(codex_last.values()) if None not in codex_last.values() else None,
        "agy_prompt_receipts": agy_usage,
    }
    return scopes, signatures, set(last_usage), tokens


def original(db, doc, grants):
    """Verify the immutable version and position, even if the prose names another line."""
    if (doc["id"], doc["sha256"]) not in {(key, sha) for _, key, sha in grants}:
        raise ValueError("检索版本超出该轮投递范围。")
    row = db.execute("SELECT name,extracted,data FROM materials WHERE id=?", (doc["id"],)).fetchone()
    if not row or row["name"] != doc["name"] or hashlib.sha256(row["data"]).hexdigest() != doc["sha256"]:
        raise ValueError("原件版本不一致。")
    text = row["extracted"]
    if "excerpt" in doc and not text.startswith(doc["excerpt"], doc["start"]):
        raise ValueError("片段不能在所标位置复现。")
    if "match_start" in doc and text.count("\n", 0, doc["match_start"]) + 1 != doc["line"]:
        raise ValueError("检索命中的行号无法复现。")
    return row


def lookups(db, scopes):
    tools = Counter()
    hits = Counter()
    turns = json.dumps(list(scopes))
    for run in db.execute(
        """SELECT turn_id,tool,payload_json,sha256 FROM research_runs
           WHERE turn_id IN (SELECT value FROM json_each(?))""",
        (turns,),
    ):
        raw = run["payload_json"]
        if hashlib.sha256(raw.encode()).hexdigest() != run["sha256"]:
            raise ValueError("检索或对表记录摘要不匹配。")
        tools[run["tool"]] += 1
        result = json.loads(raw)["result"]
        grants = scopes[run["turn_id"]]
        allowed = {(key, sha) for _, key, sha in grants}
        if any((m["id"], m["sha256"]) not in allowed for m in result["scope"]):
            raise ValueError("查询范围超出该轮投递授权。")
        if run["tool"] == "search_library":
            for hit in result["results"]:
                original(db, hit, grants)
                hits[hit["field"]] += 1
    quotes = 0
    for note in db.execute(
        """SELECT turn_id,source_json FROM findings WHERE turn_id IN (SELECT value FROM json_each(?))
           AND json_extract(source_json,'$.type')='material'""",
        (turns,),
    ):
        original(db, json.loads(note["source_json"]), scopes[note["turn_id"]])
        quotes += 1
    return dict(sorted(tools.items())), dict(sorted(hits.items())), quotes


def check_drafts(db, posts, scopes):
    """Trace stored links. This does not certify the facts expressed by their authors."""
    links = Counter()
    for p in posts:
        if not p["mode"]:
            continue
        if hashlib.sha256(p["body"].encode()).hexdigest() != p["post_sha256"]:
            raise ValueError("记忆草稿与原文不一致。")
        for link in json.loads(p["sources_json"]):
            key, turn, kind = link["id"], link["turn_id"], link["kind"]
            if turn not in scopes:
                raise ValueError("草稿链接指向其他委托。")
            if kind == "post":
                record = db.execute(
                    """SELECT p.body FROM room_posts p LEFT JOIN discussion_batches b ON b.reply_id=p.id
                       JOIN room_deliveries d ON d.post_id=coalesce(b.first_reply_id,p.id)
                       JOIN turns t ON d.turn_id=t.id JOIN turns own ON own.session_id=t.session_id
                       WHERE own.id=? AND t.seq<=own.seq AND p.id=? AND p.source_turn=?
                       AND p.kind IN ('submit_result','reply_message')""",
                    (p["source_turn"], key, turn),
                ).fetchone()
                expected = hashlib.sha256(record[0].encode()).hexdigest() if record else None
            else:
                record = db.execute(
                    """WITH records(id,turn_id,kind,sha) AS (
                           SELECT id,turn_id,'research',sha256 FROM research_runs WHERE id=?
                           UNION ALL SELECT id,turn_id,'finding',request_sha256 FROM findings WHERE id=?
                           UNION ALL SELECT id,turn_id,'experiment',sha256 FROM experiments
                             WHERE id=? AND result_json IS NOT NULL
                       )
                       SELECT r.sha FROM records r JOIN turns t ON t.id=r.turn_id
                       JOIN turns own ON own.session_id=t.session_id
                       WHERE own.id=? AND t.seq<=own.seq AND r.turn_id=? AND r.kind=?""",
                    (key, key, key, p["source_turn"], turn, kind),
                ).fetchone()
                expected = record[0] if record else None
            if not expected or expected != link["sha256"]:
                raise ValueError("草稿来源的会话或版本无法核实。")
            links[link["relation"]] += 1
    return dict(sorted(links.items()))


def check_cells(db, posts, scopes):
    """Independently replay direct CSV and TSV cell references, including cited returns."""
    seen = {}
    verified = 0
    for post in posts:
        facts = json.loads(post["details_json"] or "{}").get("facts", [])
        for f in facts:
            src = f["source"]
            if src["kind"] != "material" or f["op"] != "cell" or len(f["rows"]) != 1:
                continue
            if "via" in f:
                fields = ("source", "column", "rows", "file_lines", "value", "unit", "op", "label")
                if not any(all(q.get(k) == f.get(k) for k in fields) for q in seen.get(f["via"], [])):
                    raise ValueError("转引数字与此前提交的数值不符。")
            elif "inherited_from" not in f:
                doc = original(db, src, scopes[post["source_turn"]])
                sep = "\t" if src["name"].lower().endswith(".tsv") else ","
                reader = csv.reader(
                    io.StringIO(doc["data"].decode("utf-8-sig"), newline=""), delimiter=sep, strict=True
                )
                header = next(reader)
                last = reader.line_num
                for i, record in enumerate(reader, 1):
                    if i == f["rows"][0]:
                        value = Decimal(record[header.index(f["column"])])
                        with localcontext() as ctx:
                            ctx.prec = 144
                            rounded = value.quantize(
                                Decimal(1).scaleb(-f["digits"]), rounding=ROUND_HALF_EVEN
                            )
                        if rounded != Decimal(f["value"]) or f.get("file_lines") != [
                            last + 1,
                            reader.line_num,
                        ]:
                            raise ValueError("表值、数据行或文件行无法复现。")
                        break
                    last = reader.line_num
                else:
                    raise ValueError("找不到绑定的原表数据行。")
            else:
                continue
            verified += 1
            seen.setdefault(post["id"], []).append(f)
    return verified


def measure(db, roots):
    chosen = db.execute(
        """SELECT id,room_id,epoch FROM room_posts WHERE seq IN (SELECT value FROM json_each(?))
           AND id=root_id AND kind IN ('brief','assign_task')""",
        (json.dumps(roots),),
    ).fetchall()
    if len(chosen) != len(roots) or not chosen or len({(r["room_id"], r["epoch"]) for r in chosen}) != 1:
        raise ValueError("请选择同一课题同一授权版本下的委托起始序号，每份一次。")
    ids = json.dumps([r["id"] for r in chosen])
    posts = db.execute(
        """SELECT p.id,p.kind,p.created_at,p.sender_id,p.body,p.source_turn,d.post_sha256,d.mode,
                  d.sources_json,e.details_json,o.stance,r.actions_json,v.discussion_id,s.post_id AS reminder
           FROM room_posts p LEFT JOIN memory_drafts d ON d.post_id=p.id
           LEFT JOIN report_evidence e ON e.post_id=p.id LEFT JOIN plan_opinions o ON o.reply_id=p.id
           LEFT JOIN plan_reports r ON r.report_id=p.id LEFT JOIN plan_reviews v ON v.discussion_id=p.id
           LEFT JOIN supervision_events s ON s.post_id=p.id
           WHERE p.root_id IN (SELECT value FROM json_each(?)) ORDER BY p.seq""",
        (ids,),
    ).fetchall()
    reports = [p for p in posts if p["kind"] == "submit_report"]
    if len(reports) != 1 or reports[0]["id"] != posts[-1]["id"]:
        raise ValueError("本组委托应以唯一的正式报告结束。")
    selected = json.dumps([p["id"] for p in posts])
    scopes, signatures, sessions, tokens = receipts(db, selected)
    tools, hits, quotes = lookups(db, scopes)
    manual = [p for p in posts if p["sender_id"] is None and not p["reminder"]]
    memories = db.execute(
        """SELECT m.source_post FROM selected_memories s JOIN memories m USING(id,version)
           WHERE s.root_id IN (SELECT value FROM json_each(?))""",
        (ids,),
    ).fetchall()
    returned = {p["id"] for p in posts if p["kind"] == "submit_result"}
    drafts = [p for p in posts if p["mode"]]
    links = check_drafts(db, posts, scopes)
    actions = json.loads(reports[0]["actions_json"] or "[]")
    if Counter(a["reply_id"] for a in actions) != Counter(p["id"] for p in posts if p["stance"]):
        raise ValueError("收到的复核意见与处理记录不一一对应。")
    elapsed = datetime.fromisoformat(posts[-1]["created_at"]) - datetime.fromisoformat(
        posts[0]["created_at"]
    )
    metrics = {
        "researcher_posts": len(manual),
        "researcher_body_chars": sum(len(p["body"]) for p in manual),
        "memory_selections": len(memories),
        "notes_from_results": sum(m["source_post"] in returned for m in memories),
        "agent_assignments": sum(
            p["kind"] == "assign_task" and p["sender_id"] is not None for p in posts
        ),
        "returns": len(returned),
        "peer_replies": sum(p["kind"] == "reply_message" for p in posts),
        "review_rounds": sum(bool(p["discussion_id"]) for p in posts),
        "review_actions": dict(Counter(a["action"] for a in actions)),
        "automatic_drafts": dict(Counter(p["mode"] for p in drafts)),
        "draft_links_by_relation": links,
        "drafts_with_citations": sum(
            any(s["relation"] == "cited" for s in json.loads(p["sources_json"])) for p in drafts
        ),
        "bound_report_values": len(json.loads(reports[0]["details_json"] or "{}").get("facts", [])),
        "lookups": tools,
        "library_hits_by_field": hits,
        "verified_material_quotes": quotes,
        "verified_material_cells": check_cells(db, posts, scopes),
        "posts": len(posts),
        "reminders": sum(bool(p["reminder"]) for p in posts),
        "deliveries": len(scopes),
        "sessions": len(sessions),
        "seconds_to_report": round(elapsed.total_seconds(), 1),
        **tokens,
    }
    return metrics, signatures, sessions, chosen[0]["room_id"]


def compare(path, before, after):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        old, first, one, project = measure(db, before)
        new, second, two, other = measure(db, after)
        if project != other or one & two:
            raise ValueError("请选择同一课题中会话相互独立的两次试验。")
        return {
            "same_members_models_efforts_and_materials": first == second,
            "before": old,
            "after": new,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    for flag in ("--before", "--after"):
        parser.add_argument(flag, type=int, nargs="+", required=True, metavar="SEQ")
    args = parser.parse_args()
    print(json.dumps(compare(args.database, args.before, args.after), ensure_ascii=False, indent=2))
