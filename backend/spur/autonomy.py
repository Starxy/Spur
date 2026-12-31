"""One question, agent-chosen assignments and traceable challenges to a proposed plan.

All decisions here use real handoffs in the current commission. No synthetic
answers or member-private notebooks enter another member's prompt.
"""

import json
from collections import defaultdict
from decimal import Decimal
from typing import Literal

from pydantic import Field, ValidationError

from . import discussions, evidence, goals
from .db import Problem, encode, rows
from .models import Id, Input

MAX_ROUNDS = 2
STANCES = ("support", "revise", "uncertain")


class Response(Input):
    reply_id: Id
    action: Literal["change", "keep", "open"]
    reason: str = Field(min_length=1, max_length=900, pattern=r"^[^\x00]+$")


def enabled(db, root):
    return bool(db.execute("SELECT 1 FROM autonomous_commissions WHERE root_id=?", (root,)).fetchone())


def is_review(db, post):
    return bool(
        db.execute(
            """SELECT 1 FROM discussion_questions q JOIN plan_reviews r USING(discussion_id)
           WHERE q.question_id=?""",
            (post,),
        ).fetchone()
    )


def assessments(db, root):
    return rows(
        db,
        """SELECT r.discussion_id,r.revision,r.basis_json,r.signals_json,
        p.id AS reply_id,a.stance
        FROM plan_reviews r JOIN room_posts first ON first.id=r.discussion_id
        JOIN discussion_questions q USING(discussion_id)
        LEFT JOIN room_posts p ON p.reply_to=q.question_id AND p.kind='reply_message'
        LEFT JOIN plan_opinions a ON a.reply_id=p.id WHERE first.root_id=? ORDER BY first.seq,p.seq""",
        (root,),
    )


def signals(db, returns, opinions):
    """Reasons to ask for a challenge, never a verdict on the science."""
    gaps, limits, objections = [], [], []
    values = defaultdict(dict)
    investigators = {}
    for p in returns:
        key = p["id"]
        public = evidence.public_summary(db, key) or {}
        for item in public.get("facts", ()):
            # Repeating a known value during review does not create a new
            # disagreement. Keep the first delivered source for each reading.
            values[item["label"]].setdefault((Decimal(item["value"]), item["unit"]), key)
        if key in opinions:
            continue
        if public.get("limitations") or public.get("needs_recheck"):
            limits.append(key)
        file_review = db.execute("SELECT verdict FROM review_results WHERE post_id=?", (key,)).fetchone()
        if file_review:
            if file_review["verdict"] != "verified":
                objections.append(key)
        elif p["kind"] == "submit_result":
            investigators[p["sender_id"]] = key
            # A bound sentence is traceable even if there is no number. A
            # private takeaway or a tool run alone cannot close this gap.
            if (
                not public.get("facts")
                and not public.get("claims")
                and not db.execute(
                    """SELECT 1 FROM memory_drafts d, json_each(d.sources_json) s WHERE d.post_id=?
                   AND instr(?,json_extract(s.value,'$.id'))>0""",
                    (key, p["body"]),
                ).fetchone()
            ):
                gaps.append(key)
    result = [
        {"kind": "conflict", "label": label, "via": list(group.values())}
        for label, group in values.items()
        if len(group) > 1
    ]
    for kind, ids in (("objection", objections), ("limit", limits), ("untraced", gaps)):
        if ids:
            result.append({"kind": kind, "via": ids})
    if len(investigators) > 1:
        result.append({"kind": "combine", "via": list(investigators.values())})
    return result


def status(db, who, work):
    root = who.root["id"]
    if not goals.is_owner(who):
        ref = who.post["reply_to"] if who.post["kind"] == "follow_up" else who.post["id"]
        if is_review(db, ref):
            return {"role": "reviewer", "message_id": ref}
        return {"role": "investigator"}
    available = work["available_for_new_work"]
    handoffs = work.get("handoffs", [])
    received = evidence.delivered(db, who)
    seen = {p["id"] for p in received}
    rounds = assessments(db, root)
    opinions = {r["reply_id"]: r["stance"] for r in rounds if r["reply_id"] in seen}
    basis = [p["id"] for p in received if p["id"] not in opinions]
    delegation = rows(
        db,
        """SELECT a.id AS reply_id FROM room_posts p
        JOIN turns t ON t.id=p.source_turn JOIN turns me ON me.session_id=t.session_id AND me.id=?
        LEFT JOIN room_posts a ON a.reply_to=p.id AND a.kind='submit_result'
        WHERE p.root_id=? AND p.kind='assign_task' AND p.sender_id=?
          AND NOT EXISTS(SELECT 1 FROM post_files x WHERE x.post_id=p.id)
        ORDER BY p.seq""",
        (who.turn, root, who.member_id),
    )
    results = [r["reply_id"] for r in delegation if r["reply_id"] in seen]
    revision = goals.current(db, root)["revision"]
    triggers = signals(db, received, opinions)
    reviewed = [r for r in rounds if r["reply_id"] in opinions]
    if reviewed and reviewed[-1]["revision"] != revision:
        triggers.append({"kind": "updated", "via": basis})
    conflicts = [s for s in triggers if s["kind"] == "conflict"]
    covered = any(
        r["revision"] == revision
        and set(basis) <= set(json.loads(r["basis_json"]))
        and all(s in json.loads(r["signals_json"]) for s in conflicts)
        for r in reviewed
    )
    count = len({r["discussion_id"] for r in rounds})
    peers = len(who.people) - 1
    ask = who.people[who.member_id]["can_ask"]
    review_size = min(
        peers, 4 if "convene" in who.people[who.member_id]["tools"] else 1, max(0, available // 2)
    )
    if not ask or count >= MAX_ROUNDS:
        review_size = 0
    limits = []
    if work["pending"] or any(h["status"] == "returning" for h in handoffs):
        step = "waiting"
    elif not delegation:
        # A question can be answered from the lead's own evidence. A missing
        # return is a limitation only after someone was actually assigned.
        step = "choose" if peers and available >= 2 else "report"
    elif not results:
        step = "limited"
        limits.append("no_results")
    elif triggers and not covered:
        if review_size:
            step = "discuss"
        else:
            step = "limited"
            limits.append(
                "no_permission" if not ask else "round_limit" if count >= MAX_ROUNDS else "budget"
            )
    else:
        step = "report"
    if work["failures"] or any(h["status"] == "check_receipt" for h in handoffs):
        limits.append("missing_return")
    return {
        "role": "lead",
        "step": step,
        "revision": revision,
        "peers": peers,
        "basis": basis,
        "results": results,
        "signals": triggers,
        "max_reviewers": review_size if results and step != "waiting" else 0,
        "rounds": count,
        "round_limit": MAX_ROUNDS,
        "opinions": [{"reply_id": key, "stance": value} for key, value in opinions.items()],
        "limits": limits,
    }


def discuss(db, who, args, addresses, send, state):
    key = db.execute(
        """SELECT p.id,r.request_sha256 FROM room_posts p LEFT JOIN plan_reviews r ON r.discussion_id=p.id
        WHERE p.root_id=? AND p.sender_id=? AND p.request_id=?""",
        (who.root["id"], who.member_id, args["request_id"]),
    ).fetchone()
    checksum = evidence.signature(args)
    if key:
        if key["request_sha256"] != checksum:
            raise Problem("此操作编号已用于不同的请求或方案复核。")
        return discussions.convene(db, who, args, addresses, send)
    if state["step"] == "waiting":
        raise Problem("仍有任务或答复正在发送。请结束本轮，等收到全部结果和答复后再请其他成员复核方案。")
    if not state["results"]:
        raise Problem("请先用 assign_task 分配任务，等实际收到调查结果后再发起方案复核。")
    if len(args["member_ids"]) > state["max_reviewers"]:
        raise Problem(
            "本次咨询权限不足，或已达到复核轮数或发送次数上限。请查 list_tasks.study.max_reviewers。"
        )
    result = discussions.convene(db, who, args, addresses, send)
    db.execute(
        "INSERT INTO plan_reviews VALUES (?,?,?,?,?,?)",
        (
            result["id"],
            state["revision"],
            checksum,
            args["reason"],
            encode(state["basis"]),
            encode(state["signals"]),
        ),
    )
    return result


def check_reply(db, message, args):
    if not is_review(db, message):
        if args.get("stance"):
            raise Problem("仅答复方案复核时填写 stance。")
        return
    if args.get("stance") not in STANCES:
        raise Problem(
            "请在 reply_message 中给出 stance：support、revise 或 uncertain，并在正文说明理由和边界。"
        )


def report(state, args):
    step = state["step"]
    if step == "waiting":
        raise Problem("仍有任务或答复正在发送，请结束本轮并等待送达。")
    if step == "discuss":
        raise Problem(
            "有待复核的证据或多方结果。请查 list_tasks.study.signals，用 discuss_plan 请其他成员质疑方案，再汇报。"
        )
    try:
        actions = [Response.model_validate(a).model_dump() for a in args.get("review_actions", [])]
    except ValidationError as error:
        raise Problem(
            "请逐条填写 review_actions，提供 reply_id、action（change、keep 或 open）和 reason。"
        ) from error
    expected = {v["reply_id"] for v in state["opinions"]}
    if len(actions) != len(expected) or {v["reply_id"] for v in actions} != expected:
        raise Problem(
            "review_actions 需逐项说明如何处理 list_tasks.study.opinions 中实际收到的每份意见，每份一次。"
        )
    limits = list(state["limits"])
    if any(v["action"] == "open" for v in actions):
        limits.append("open")
    choices = {
        c.get("label")
        for c in args.get("citations", [])
        if isinstance(c, dict) and isinstance(c.get("label"), str)
    }
    if any(s["kind"] == "conflict" and s["label"] not in choices for s in state["signals"]):
        limits.append("conflict")
    if limits and not args.get("limitations"):
        raise Problem(
            "有请求尚未收到答复、复核尚未完成、意见未处理，或数值有分歧且尚未确定采用哪一项。请在 limitations 中说明限制，不要把这些内容当作已核实的结果。"
        )
    return actions, state["signals"], limits


def detail(db, room_id, posts):
    for (root,) in db.execute(
        """SELECT c.root_id FROM autonomous_commissions c JOIN room_posts p ON p.id=c.root_id
           WHERE p.room_id=?""",
        (room_id,),
    ):
        posts[root]["autonomous"] = True
    for row in rows(
        db,
        """SELECT r.* FROM plan_reviews r JOIN room_posts p ON p.id=r.discussion_id
           WHERE p.room_id=?""",
        (room_id,),
    ):
        posts[row["discussion_id"]]["plan_review"] = {
            "reason": row["reason"],
            "revision": row["revision"],
            "basis": json.loads(row["basis_json"]),
            "signals": json.loads(row["signals_json"]),
        }
    for post, stance in db.execute(
        """SELECT a.reply_id,a.stance FROM plan_opinions a JOIN room_posts p ON p.id=a.reply_id
           WHERE p.room_id=?""",
        (room_id,),
    ):
        posts[post]["stance"] = stance
    for row in rows(
        db,
        """SELECT r.* FROM plan_reports r JOIN room_posts p ON p.id=r.report_id
           WHERE p.room_id=?""",
        (room_id,),
    ):
        posts[row["report_id"]]["plan_report"] = {
            k: json.loads(row[k + "_json"]) for k in ("actions", "signals", "limits")
        }


def guidance(study):
    if study["role"] == "reviewer":
        return (
            "负责人请你复核候选研究方案。先找最能改变决定的反例、口径冲突或不可检验的假设，"
            "在本人获准的原件范围内独立核查。说明哪些地方应修改、哪些可以保留和改变判断的条件。"
            "用 reply_message，message_id 取 study.message_id，stance 必填 support、revise 或 uncertain。"
            "这次是方案复核，不能代替文件复核。"
        )
    if study["role"] == "investigator":
        return (
            "围绕收到的具体问题独立核查。只用本人获准的资料，给出判断和能定位的依据，"
            "说明足以改变结论的反例或缺口。涉及关键计算且工具允许时复算，必要时通过 files 提交脚本和结果文件。"
            "关键结论写入正文，检索回执或实验编号可供追溯。原委派用 submit_result，咨询用 reply_message。"
        )
    return (
        "研究方向由研究者决定。按这次问题选择做法，能自行解决就直接核实并用 submit_report 交付。"
        "不要求先分配任务。只在需要其他专长、独立证据或研究者明确要求时，"
        "用 list_members 找合适的成员，按需并行 assign_task，约定可核对的依据。"
        "研究者必须决定的取舍才请示。\n"
        "list_tasks.study 反映实际交接。choose 可直接作答或协作。"
        "waiting 时结束本轮等答复，未收到答复时查 can_remind 和 can_close。"
        "discuss 时针对 signals 的冲突、反例、证据缺口或多方合并问题，用 discuss_plan 请其他成员复核。"
        "member_ids 选 1 至 max_reviewers 人，reason 写疑点，body 给可分享的方案和要核对的问题。"
        "普通咨询不能替代方案复核。\n"
        "提交时直接给所求结果和必要依据，不套固定章节。"
        "有 study.opinions 时用 review_actions 逐一回应，每项含 reply_id、action（change 修改、keep 保留或 open 未决）和 reason。"
        "若有 study.limits、未解决的冲突或 open，在 limitations 说清具体影响。"
    )
