"""Compare exported study runs locally. Never executes their code or makes a model request."""

import argparse
import json
from collections import Counter
from pathlib import Path

from spur.research.inquiries.goals import evidence_keys
from spur.research.inquiries.grounding import duplicate_finding
from spur.research.inquiries.team import fingerprint


def settings(run):
    return {
        "question": run["question"], "goal": run.get("goal"), "title": run["title"], "revision": run["revision"],
        "sources": [(s["name"], s["sha256"]) for s in run["sources"]],
        "maxTurns": run["maxTurns"], "maxCalls": run["maxCalls"], "online": run["online"],
        "members": run["members"], "scopes": run["scopes"], "skills": run.get("skillVersions", {}),
        "analysisImage": run.get("analysisImage"), "resultContract": run.get("resultContract"),
        "required": run.get("delivery", {}).get("requested", []), "calling": run.get("calling", "structured"),
        "provider": run.get("provider"), "model": run["model"], "modelDigest": run.get("modelDigest"),
    }


def review(run, base):
    current = settings(run)
    turns = run["turns"]
    operations, observed, refs = set(), set(), set()
    calls, kinds, revisions = Counter(), Counter(), Counter()
    reviews, reopened = Counter(), Counter()
    bodies = {}
    observed_content = set()
    personal = {"lead": observed_content}
    progress = []
    assignee, used = None, 0
    last_decision = None
    objective = run.get("objective")
    problems = []
    verified = unverifiable = failed = without_gain = 0
    for index, turn in enumerate(turns, 1):
        operation, obs = turn["operationId"], turn["observation"]
        if assignee != turn["actor"]:
            assignee, used = turn["actor"], 0
        if turn["step"] != index or operation in operations:
            problems.append({"step": index, "reason": "sequence mismatch"})
        operations.add(operation)
        if digest := turn.get("trace", {}).get("requestSha256"):
            bodies.setdefault(digest, []).append(index)
        if turn["status"] == "done":
            digest = turn.get("trace", {}).get("recordHash")
            if not digest:
                unverifiable += 1
            elif digest != fingerprint(operation, turn["actor"], turn["answer"], obs):
                problems.append({"step": index, "reason": "record mismatch"})
            else:
                verified += 1
        if turn.get("reason"):
            revisions[turn["reason"]] += 1
        if turn.get("phase") == "review":
            reviews[turn["actor"]] += turn.get("requests") or 0
            if obs:
                problems.append({"step": index, "reason": "tool during review"})
        if obs:
            name = obs["query"]["tool"]
            used += 1
            if assignee != "lead" and used > run.get("maxCalls", 5):
                problems.append({"step": index, "reason": "assignment budget exceeded"})
            calls[name] += 1
            failed += bool(obs.get("error"))
            kinds[obs.get("provenance", {}).get("kind", "unclassified")] += 1
            if name not in run["scopes"].get(turn["actor"], []):
                problems.append({"step": index, "reason": "out of scope"})
            if obs["id"] in observed:
                problems.append({"step": index, "reason": "duplicate evidence"})
            observed.add(obs["id"])
            if not obs.get("error") and name != "read_skill":
                refs.add(obs["id"])
            # Count information new to the entire team, separately from tool errors.
            keys = evidence_keys(obs)
            actor_content = personal.setdefault(assignee, set())
            new = bool(keys - observed_content)
            progress.append({"step": index, "actor": assignee, "tool": name,
                             "newForTeam": new, "newForActor": bool(keys - actor_content)})
            without_gain += not new
            actor_content.update(keys)
            observed_content.update(keys)
        decision = (turn.get("answer") or {}).get("decision")
        if decision:
            target, step = decision["target"], decision["proposalStep"]
            if (turn.get("phase") != "review" or target != turn["actor"] or not 0 < step < index
                    or turns[step - 1]["actor"] != target
                    or (turns[step - 1].get("answer") or {}).get("move", {}).get("action") not in
                    (("answer", "partial", "needs_input") if target == "lead" else ("report",))):
                problems.append({"step": index, "reason": "review target mismatch"})
            if any(not set(item["cites"]) <= refs for item in decision["items"]):
                problems.append({"step": index, "reason": "unavailable review citation"})
            if decision["result"] == "continue":
                reopened[target] += 1
            if target == "lead":
                last_decision = decision
        move = (turn.get("answer") or {}).get("move", {})
        cites = move.get("cites", [])
        if repeated := duplicate_finding(move.get("findings", [])):
            problems.append({"step": index, "reason": "repeated finding", "positions": list(repeated)})
        if any(key not in refs for key in cites):
            problems.append({"step": index, "reason": "unavailable citation"})
    requests = sum(t.get("requests") or 0 for t in turns)
    if len(turns) > run["maxTurns"] or requests > run["maxTurns"]:
        problems.append({"step": len(turns), "reason": "budget exceeded"})
    submitted = turns[-1] if turns else {}
    if objective:
        if last_decision and (objective["items"] != last_decision["items"]
                              or objective.get("proposalStep") != last_decision["proposalStep"]):
            problems.append({"step": len(turns), "reason": "objective mismatch"})
        if run["state"] == "completed" and (
            not last_decision or not last_decision["accepted"] or last_decision["result"] != "completed"
            or (submitted.get("answer") or {}).get("decision") != last_decision
            or any(item["status"] != "met" for item in objective["items"]) or run["delivery"]["missing"]
        ):
            problems.append({"step": len(turns), "reason": "unconfirmed completion"})
        submitted = next((t for t in turns if t["step"] == objective.get("proposalStep")), {})
    final = (submitted.get("answer") or {}).get("move", {})
    return {
        "id": run["id"], "state": run["state"], "outcome": final.get("action"),
        "profileOnly": bool(submitted.get("profileOnly")),
        "proposal": submitted.get("step") if final else None,
        "reviews": reviews, "reopened": reopened, "observationsWithoutGain": without_gain,
        "evidenceProgress": progress,
        "repeatedRequests": [steps for steps in bodies.values() if len(steps) > 1],
        "criteria": Counter(i["status"] for i in (objective or {}).get("items", [])),
        "draftFindings": len(turns[-1].get("draftFindings", [])) if turns else 0,
        "changed": [k for k, v in current.items() if v != base[k]],
        "provider": current["provider"], "model": current["model"], "calling": current["calling"],
        "requests": requests, "remaining": run["maxTurns"] - requests,
        "unknownRequests": sum(t.get("requests") is None for t in turns),
        "tokens": {k: sum(t.get(k) or 0 for t in turns) for k in ("inputTokens", "outputTokens")},
        "calls": calls, "failedCalls": failed, "reasons": revisions, "kinds": kinds,
        "missing": run.get("delivery", {}).get("missing", []),
        "verifiedSteps": verified, "unverifiableSteps": unverifiable, "problems": problems,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path, nargs="+", help="Team research JSON exports, baseline first")
    args = parser.parse_args()
    baseline = None
    rows = []
    for path in args.records:
        try:
            run = json.loads(path.read_text(encoding="utf-8-sig"))
            if run["protocol"] != "inquiry/v2":
                raise ValueError
            baseline = baseline or settings(run)
            rows.append(review(run, baseline))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            parser.error(f"{path.name} is not a readable team research export")
    print(json.dumps(rows, indent=2, allow_nan=False))
    return int(any(row["problems"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
