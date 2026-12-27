"""Pure state and stop decisions for a research goal and its delegated assignments."""

import json
import re
from hashlib import sha256

from spur.research.inquiries import CALL_RANGE, DEFAULT_IDLE_LIMIT, GOAL_CONSENT, IDLE_RANGE, TURN_RANGE, delivery


def enabled(order):
    return order.get("consent") == GOAL_CONSENT


def clauses(question):
    """Lossless audit spans, not tasks or instructions to run particular tools."""
    parts = []
    start = 0
    for end in re.finditer(r"(?:[。？！；!?;]+|\.(?=\s|$)|\n+)\s*", question):
        if question[start:end.end()].strip():
            parts.append(question[start:end.end()])
            start = end.end()
    if tail := question[start:]:
        parts.append(tail)
    # Keep the entire original in order, even for a long, finely split request.
    while len(parts) > 8:
        i = min(range(len(parts) - 1), key=lambda n: len(parts[n]) + len(parts[n + 1]))
        parts[i:i + 2] = [parts[i] + parts[i + 1]]
    return parts


def reserve_after(turn):
    """Leave a review after every proposal, and a full proposal/review pair for the owner."""
    return int(turn.phase == "work") + (2 if turn.actor != "lead" else 0)


def validate_mandate(order):
    """A plan cannot silently replace a saved question or relax the authorized ceilings."""
    if order.get("criteria") != clauses(order["question"]):
        raise ValueError("invalid criteria")
    for key, (low, high) in (("maxTurns", TURN_RANGE), ("maxCalls", CALL_RANGE), ("maxIdle", IDLE_RANGE)):
        if type(order.get(key)) is not int or not low <= order[key] <= high:
            raise ValueError("invalid budget")


def objective(order, answers):
    """Project the immutable mandate and recorded decisions. No additional model calls on read."""
    goal = {"status": "active", "question": order["question"], "items": initial(order.get("criteria") or clauses(order["question"])),
            "maxIdle": idle_limit(order)}
    for answer in answers:
        if not answer:
            continue
        decision = answer.get("decision")
        if decision and decision["target"] == "lead":
            goal["items"] = decision["items"]
            goal["lastCheck"] = decision["reason"]
            goal["proposalStep"] = decision["proposalStep"]
    return goal


def initial(texts):
    return [{"id": f"G{i}", "text": text, "status": "open", "cites": []} for i, text in enumerate(texts, 1)]


def next_phase(order, answer):
    if enabled(order) and answer["move"]["action"] in ("answer", "needs_input", "partial", "report"):
        return "review"
    return "work"


def assignment(sequence):
    return next(t.answer["move"]["task"] for t in reversed(sequence[:-1])
                if t.answer["move"]["action"] == "delegate")


def requirements(order, sequence):
    if sequence[-1].actor != "lead":
        for t in reversed(sequence[:-1]):
            if t.answer["move"]["action"] == "delegate":
                break
            if check := t.answer.get("decision"):
                return check["items"]
        return initial(clauses(assignment(sequence)))
    return objective(order, (t.answer for t in sequence[:-1]))["items"]


def reports(sequence):
    return {d["proposalStep"] for s in sequence[:-1]
            if (d := s.answer.get("decision")) and d["result"] == "handback" and d["accepted"]}


def idle_limit(order):
    return order.get("maxIdle", DEFAULT_IDLE_LIMIT)


def evidence_keys(obs):
    """Content, not operation IDs, query wording or stdout claims about progress."""
    name = obs.get("originalQuery", obs["query"])["tool"]
    if obs.get("error") or name == "read_skill":
        return set()
    if name in ("read", "search", "retrieve"):
        return {("line", row["source"], row["line"]) for row in obs["rows"] if not row.get("truncated")}
    if name == "inspect":
        # Wide profiles may have been cut off before a column was returned.
        return {("profile", row["source"], row["column"]) for row in obs["rows"]}
    if obs["provenance"]["kind"] == "unlinked":
        return set()
    if name == "sql":
        # Changing aliases or bundling previous results does not add observations.
        sets = obs["rows"] if obs["facts"].get("sets") else [{**obs["facts"], "values": obs["rows"]}]
        return {("sql", tuple(s["tables"]), sha256(json.dumps(s["values"]).encode()).hexdigest())
                for s in sets if s.get("tables") and s.get("values")}
    data = {k: obs[k] for k in ("facts", "rows", "outputs", "image") if k in obs}
    digest = sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {(name, tuple(sorted(obs["sources"])), digest)}


def progress(sequence):
    """Measure an assignment locally. To the owner, an empty delegation costs one attempt."""
    actor = sequence[-1].actor
    work = sequence[:-1]
    if actor != "lead":
        start = max(i for i, t in enumerate(work) if t.answer["move"]["action"] == "delegate")
        work = work[start + 1:]
    idle = 0
    seen = set()
    met = set()
    checked = False
    reconsider = False
    last_gain = None
    for step in work:
        if decision := step.answer.get("decision"):
            if decision["target"] == actor:
                checked = True
                reconsider = reconsider or decision.get("reconsider", False)
                met.update(i["id"] for i in decision["items"] if i["status"] == "met")
        elif step.observation:
            keys = evidence_keys(step.observation)
            if keys - seen:
                seen.update(keys)
                idle, checked, last_gain = 0, False, step.step
                reconsider = False
            elif step.actor == actor:
                idle += 1
        elif step.actor == actor and step.answer["move"]["action"] == "delegate":
            idle += 1
    return {"idleActions": idle, "lastGain": last_gain, "checked": checked,
            "met": sorted(met), "reconsider": reconsider}


def repair_stalled(order, sequence, accepted):
    """Count failed work as well as empty operations within this actor's current attempt."""
    turn = sequence[-1]
    if turn.phase != "work":
        return False
    last_gain = progress(accepted)["lastGain"] or 0
    attempts = 1
    for prior in reversed(sequence[:-1]):
        if prior.step <= last_gain or prior.actor != turn.actor or prior.phase != "work":
            break
        if prior.status == "revise" or prior.observation:
            attempts += 1
    return attempts >= idle_limit(order)


def can_reconsider(order, sequence, accepted, issue):
    """A mixed submission may need a new investigation, once per real gain."""
    turn = sequence[-1]
    if (turn.actor != "lead" or turn.phase != "work" or not issue.checked_findings or not issue.unverified
            or order["maxTurns"] - turn.step < 3):
        return False
    work = progress(accepted)
    if not work["lastGain"] or work["idleActions"] >= idle_limit(order):
        return False
    return not any(t.step > work["lastGain"] and t.reason == "evidence gap" for t in sequence)


def decide(order, sequence, items, missing, can_work):
    """Apply evidence, assignment and budget gates to the checked proposal."""
    turn, proposal = sequence[-1], sequence[-2]
    actor = turn.actor
    result, reason = route(order, turn, items, missing, can_work, proposal.answer["move"]["action"])
    work = progress(sequence)
    advanced = any(i["status"] == "met" and i["id"] not in work["met"] for i in items)
    idle = work["idleActions"] >= idle_limit(order)
    reconsider = False
    if result == "continue" and (idle or work["checked"] and not advanced):
        # Two rewrites are not two failed investigations. Allow a single
        # change of approach, never an unbounded sequence of new proposals.
        reconsider = (actor == "lead" and not idle and can_work and not work["reconsider"]
                      and idle_limit(order) > 2 and order["maxTurns"] - turn.step >= 3)
        if reconsider:
            reason = "两次提交没有解决更多要求。可换方法查证、重新委派或如实交回限制。"
        else:
            result = "stalled" if actor == "lead" else "handback"
            reason = ("连续操作没有新增依据。" if idle else "再次提交时没有新增依据或解决更多要求。")
    decision = {"target": actor, "proposalStep": proposal.step, "items": items, "result": result, "reason": reason,
                "accepted": all(i["status"] == "met" for i in items) and result in ("completed", "handback"),
                "idleActions": work["idleActions"], "lastGain": work["lastGain"]}
    if reconsider:
        decision["reconsider"] = True
    next_actor = {"handback": "lead", "continue": actor}.get(result)
    return decision, next_actor


def route(order, turn, items, missing, can_work, action):
    remaining = order["maxTurns"] - turn.step
    pending = [item for item in items if item["status"] != "met"]
    actionable = [item for item in pending if item["status"] == "open"]
    if not pending and not missing and action in ("answer", "report"):
        return ("completed" if turn.actor == "lead" else "handback"), "已逐项核对答复与所引依据。"
    reason = (actionable or pending or [{"reason": "请复核本轮仍有何限制，提交与证据相符的答复。"}])[0]["reason"]
    if turn.actor != "lead":
        if not actionable:
            return "handback", reason
        if not can_work or remaining < 5:
            return "handback", "本次委派剩余权限或预算不足，交回负责人。" + reason
        return "continue", reason
    if not actionable and pending:
        if any(i["status"] == "needs_input" for i in pending):
            return "needs_input", next(i["reason"] for i in pending if i["status"] == "needs_input")
        return ("partial" if len(pending) < len(items) else "blocked"), reason
    if missing:
        reason = "未交付" + "、".join(delivery.LABELS[k] for k in missing) + "。" + (reason if pending else "")
        if not actionable and not any(delivery.producers(order, missing).values()):
            return "partial", reason + "本轮未授权能够产出这些成果的工具。"
    if remaining < 2:
        return "budget_limited", "剩余请求不足以再提交和检查一次答复。" + reason
    return "continue", reason
