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
            # Count only identifiers actually published in the body. A private
            # takeaway or a tool run alone cannot close an evidence gap.
            if (
                not public.get("facts")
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
    elif not delegation and peers and available >= 2:
        step = "assign"
    elif not results:
        step = "limited"
        limits.append("no_results" if peers else "no_peer")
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
            raise Problem("该操作号已用于不同的请求或方案复核。")
        return discussions.convene(db, who, args, addresses, send)
    if state["step"] == "waiting":
        raise Problem("仍有工作或答复在投递，请结束本轮，等全部交回后再请同伴复核方案。")
    if not state["results"]:
        raise Problem("请先用 assign_task 派工，等实际收到调查结果后再发起方案复核。")
    if len(args["member_ids"]) > state["max_reviewers"]:
        raise Problem("超出本次咨询权限、复核轮数或投递额度。请查 list_tasks.study.max_reviewers。")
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
        raise Problem("还有工作或答复在投递，请结束本轮等待自动送达。")
    if step == "assign":
        raise Problem("尚未派工。请用 list_members 核对名册，按职责用 assign_task 委派调查。")
    if step == "discuss":
        raise Problem(
            "有待复核的证据或多方结果。请查 list_tasks.study.signals，用 discuss_plan 交给同伴质疑，再汇报。"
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
            "还有缺交回、未完成复核、未决意见或未选定依据的冲突。请在 limitations 中明确说明限制，勿当作已核实。"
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
            "你承担自主研究中的一项调查。只调查本人获准的材料。优先检索、定位并回读相关原文，"
            "核查证据是否重复、独立和可比。遇到计数或计算问题且有权限时用程序逐项复算，"
            "保留可复现的脚本、输入版本和结果，在 files 中交回实际文件。"
            "交回正文写清范围、出处与具体位置、核心证据、反例和可执行建议。简短标出检索回执或实验编号供追溯。"
            "负责人可能无权查看附件。未解决的限制或疑点也写入 limitations。"
            "原委派用 submit_result，普通咨询用 reply_message。"
        )
    return (
        "研究者只交给你研究问题。你负责组织调查、证据交接、方案复核和最终设计。"
        "不要让研究者代做分工、转述结果、选择可逆的设计细节或批准建议。"
        "明确必要假设和替代方案，真实授权或不可逆的取舍才请示。不得代研究者作决定或扩权。"
        "用 list_tasks.study 看当前步骤和已到的依据。"
        "assign 时先 list_members，按实际职责和工具把互补的调查用 assign_task 尽早并行发出，"
        "覆盖影响决策的不同证据。请同伴核查反例、原文位置和可比条件，必要时保留可复现的程序与结果。"
        "约定能直接合并的正文、单位、同名指标、计数口径和限制。同步核对你本人的获准原件。"
        "waiting 时完成手边工作就结束本轮，等待自动投递。缺交回时查 can_remind 和 can_close。"
        "discuss 时先形成候选设计，按 signals（conflict 同名数值或单位不同、limit 有限制、"
        "untraced 正文缺可追溯编号或核对值、combine 多方合并、objection 文件有异议、updated 目标变化）"
        "用 discuss_plan 请相关同伴质疑。member_ids 选 1 至 max_reviewers 人，"
        "reason 写为什么需要质疑，body 给出可分享的具体方案与要查的反例，勿转发私人记录。"
        "普通会商 convene 不代替方案复核。"
        "report 时用 submit_report 交付一套可执行设计，写清判断、证据出处与位置、对照、验证及停止条件、"
        "缺口、未解决的异议和复核后实际改动。逐条回应 study.opinions，review_actions 数组每项包含"
        " reply_id、action（change 修改、keep 保留或 open 未决）和具体 reason。"
        "limited、有 study.limits 或 open 时在 limitations 说明原因，不把未核实内容当结论。"
        "投递有限，优先留出同伴答复和负责人收束所需额度。"
    )
