"""Strict, local prompt checks for the selected cases. No fuzzy answer extraction."""

import json
import re
from decimal import Decimal

RELATIVE = Decimal("0.05")
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]{1,3})?")


def compare(count, relation, threshold):
    if relation == "less than":
        return count < threshold
    if relation == "at least":
        return count >= threshold
    raise ValueError(f"未知计数条件 {relation}")


def rule(text, name, params):
    """Restricted to the fixed English rules. Refuse to silently drop unknown checks."""
    match name:
        case "punctuation:no_comma":
            return "," not in text
        case "keywords:existence":
            return all(word.lower() in text.lower() for word in params["keywords"])
        case "keywords:forbidden_words":
            return not any(
                re.search(r"\b" + re.escape(w) + r"\b", text, re.I) for w in params["forbidden_words"]
            )
        case "keywords:letter_frequency":
            n = text.lower().count(params["letter"].lower())
            return compare(n, params["let_relation"], params["let_frequency"])
        case "keywords:frequency":
            n = text.lower().count(params["keyword"].lower())
            return compare(n, params["relation"], params["frequency"])
        case "length_constraints:number_words":
            return compare(len(re.findall(r"\w+", text)), params["relation"], params["num_words"])
        case "detectable_content:number_placeholders":
            return len(re.findall(r"\[.*?\]", text)) >= params["num_placeholders"]
        case "detectable_content:postscript":
            if params["postscript_marker"] == "P.P.S":
                return bool(re.search(r"p\.\s?p\.\s?s", text, re.I))
        case "detectable_format:number_bullet_lists":
            stars = len(re.findall(r"^\s*\*[^*].*$", text, re.M))
            dashes = len(re.findall(r"^\s*-.*$", text, re.M))
            return stars + dashes == params["num_bullets"]
        case "detectable_format:json_format":
            body = text.strip()
            for opening in ("```json", "```Json", "```JSON", "```"):
                body = body.removeprefix(opening)
            try:
                json.loads(body.removesuffix("```").strip())
            except (ValueError, RecursionError):
                return False
            return True
        case "startend:quotation":
            body = text.strip()
            return len(body) >= 2 and body.startswith('"') and body.endswith('"')
        case "combination:two_responses":
            pieces = [p.strip() for p in text.split("******")]
            if pieces and not pieces[0]:
                pieces.pop(0)
            if pieces and not pieces[-1]:
                pieces.pop()
            return len(pieces) == 2 and all(pieces) and pieces[0] != pieces[1]
    raise ValueError(f"未实现的评分规则 {name}")


def grade(key, answer):
    body = answer.strip()
    kind = key["kind"]
    if kind == "rules":
        checks = [
            {"rule": name, "pass": rule(answer, name, args) and bool(body)}
            for name, args in key["rules"]
        ]
        return {"pass": bool(checks) and all(c["pass"] for c in checks), "checks": checks}
    if kind in ("option", "integer"):
        pattern = r"\([A-G]\)" if kind == "option" else r"-?[0-9]+"
        return {"pass": body == key["target"], "format": bool(re.fullmatch(pattern, body))}
    if kind == "number":
        if len(body) > 128 or not NUMBER.fullmatch(body):
            return {"pass": False, "format": False}
        target, value = Decimal(str(key["target"]).strip()), Decimal(body)
        error = abs(target - value)
        return {
            "pass": error <= abs(target) * RELATIVE,
            "format": True,
            "relative_error": str(error / abs(target)) if target else None,
        }
    raise ValueError(f"未知题型 {kind}")
