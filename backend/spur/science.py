"""Optional, immutable scientific arguments attached to an existing handoff.

Only the author and the researcher see the underlying excerpts. A peer may cite
the text actually delivered to their session, never a colleague's private inputs.
"""

import json
import re
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from . import evidence, literature, materials
from .db import Problem, encode, rows
from .models import Id, Input

Label = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f]+$")]
Text = Annotated[str, Field(min_length=1, max_length=480, pattern=r"^[^\x00]+$")]
CONDITIONS = {"population": "研究对象", "comparison": "比较条件"}
ASSESSMENTS = ("supports", "partial", "contradicts", "insufficient")


class Hypothesis(Input):
    label: Label
    statement: Text
    alternative: Text = Field(description="能解释相同观察的竞争解释")
    test: Text = Field(description="什么结果能区分这些解释或推翻假设")
    status: Literal["open", "strengthened", "weakened", "revised", "rejected"] = "open"
    reason: str = Field(default="", max_length=480, pattern=r"^[^\x00]*$")


class Conditions(Input):
    population: Text = Field(description="人群、样本或其他研究对象，缺失时注明未知")
    comparison: Text = Field(description="实际对照、指标、时点等条件，未知请注明")


class Basis(Conditions):
    source: Id = Field(description="可引用的 id 来自授权材料、本会话实验、收到的任务结果或答复")
    quote: Text = Field(description="该版本原文、实验 stdout 或收到的正文中唯一的连续原句，含必要上下文")
    study: Text = Field(description="研究标识或资料来源。同一研究不同版本沿用同一标识")
    version: Text = Field(description="论文版本和位置、数据批次或分析版本")
    doi: str = Field(default="", max_length=240, description="该版文献的 DOI，未提供时省略")
    relation: Literal["supports", "partial", "contradicts", "context"]
    reason: Text = Field(description="该证据为什么支持、部分支持、反驳或仅提供背景")


class Claim(Conditions):
    label: Label
    statement: Text = Field(description="逐字复制本次 body 中一句关键判断")
    hypothesis: str = Field(default="", max_length=64, description="本次 hypotheses 中的 label，可省略")
    basis: list[Basis] = Field(min_length=1, max_length=5)
    depends_on: list[Id] = Field(
        default_factory=list,
        max_length=12,
        description="其他影响结论的本轮授权材料 id，含实验输入与判据",
    )
    limits: str = Field(default="", max_length=480, pattern=r"^[^\x00]*$")
    change: str = Field(default="", max_length=480, description="沿用同一 label 时解释维持或修订的原因")


def fields():
    # These models are nested inside an MCP tool, so a root-relative $ref
    # generated for the standalone Pydantic model would point outside it.
    claim = Claim.model_json_schema()
    claim["properties"]["basis"]["items"] = claim.pop("$defs")["Basis"]
    return {
        "hypotheses": {
            "type": "array",
            "maxItems": 6,
            "items": Hypothesis.model_json_schema(),
            "description": "可选。保留有价值的假设、竞争解释和判别条件，继续研究时沿用 label。",
        },
        "claims": {
            "type": "array",
            "maxItems": 6,
            "items": claim,
            "description": "可选。把关键原句与支持、反对或限定它的具体证据绑定。原文摘录仅供研究者回查。",
        },
    }


def guidance(data):
    if data.get("claim_review"):
        return (
            "独立复核这条判断。先用 read_material 查阅所选原件，再检查研究对象、比较条件和替代解释。"
            "用 submit_result 提交独立复核的理由、出处和可成立的最窄表述。assessment 只评原句，"
            "直接支持用 supports，相反证据用 contradicts，缺少对应比较用 insufficient，"
            "原句含多个可分的判断且仅部分成立用 partial。数字吻合但对象或对照不同，不支持原归因。"
            "可选 claims 的 statement 逐字取自你这次的 body，basis.source 填所选原件的 32 位 id"
            "或本人成功实验 id，quote 逐字取自原文或实验 stdout。"
        )
    instruction = (
        "简单任务直接提交结果。科研问题由你选择调查路径。区分按规则得到的结果与是否值得据此行动。"
        "判断关系到后续投入时，优先用现有材料检验最可能推翻它的竞争解释，尤其留意异常好或相互矛盾的结果。"
        "区分观察、可能原因和已证实原因。若需跟踪竞争解释，可在提交结果时附上 hypotheses"
        "（label、statement、alternative、test、status、reason）。优先用 claims 保存一两条关键判断，"
        "statement 逐字取自 body，分别写主张和每条 basis 的 population、comparison，"
        "每条依据写 study、version、relation、reason。source 填授权原件、本人实验、收到的任务结果或答复的 id，"
        "quote 须逐字摘自原文、stdout、任务结果或答复，且在该来源中只出现一次。区分版本、反例与缺口。数字吻合不能证明归因。"
        "depends_on 仅列本人获准原件 id，不列其他成员的文件。"
    )
    if data.get("previous_work", {}).get("report", {}).get("science"):
        instruction += "复查 previous_work.report.science 中的判断时沿用 label，结合新增材料在 change 中说明修订或保留的理由。"
    if data.get("evidence", {}).get("claims"):
        instruction += (
            "其他成员的 evidence.claims 标出已绑定的正文原句，needs_review 提醒核对条件或反例。"
            "引用时只用该条结果或答复的 id 和正文，不把其他成员的判断当成你读过原件。"
        )
    if any(n["kind"] == "claim_review" for n in data.get("previous_work", {}).get("notes", [])):
        instruction += "研究者选入的独立复核可用该条 notes.id 和复核正文原句作依据，仍须自行判断。"
    return instruction


def parse(model, raw):
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        # Keep model-supplied arguments out of the audit event. Some runtimes
        # need all missing fields together to correct a nested record in one go.
        messages = []
        for error in exc.errors(include_input=False)[:8]:
            field = ".".join(
                str(k)
                for k in error["loc"]
                if isinstance(k, int) or k in model.model_fields or k in Basis.model_fields
            )
            kind = error["type"]
            hint = {
                "missing": "必填",
                "extra_forbidden": "有未定义字段",
                "list_type": "用数组",
                "string_type": "用文字",
                "string_too_short": "不能为空",
                "literal_error": "可选 " + error.get("ctx", {}).get("expected", ""),
                "string_too_long": "超过长度限制",
                "string_pattern_mismatch": "格式不符",
            }.get(kind, "请检查格式")
            if field.endswith(".source"):
                hint = "填写授权材料、成功实验、已收到的任务结果或答复的 32 位 id"
            messages.append(f"{field} {hint}")
        name = "claims" if model is Claim else "hypotheses"
        raise Problem(
            f"{name} 未保存，" + "，".join(messages) + "。可修正或省略可选记录，保留完整正文。"
        ) from exc


def anchor(db, who, item, delivered):
    key = item.source
    if key in delivered:
        post = delivered[key]
        text = post["body"]
        ref = dict(
            kind="post", id=key, sha256=materials.digest(text.encode()), turn_id=post["source_turn"]
        )
    elif run := db.execute(
        """SELECT x.* FROM experiments x JOIN turns t ON t.session_id=x.session_id
           WHERE t.id=? AND x.id=? AND x.result_json IS NOT NULL""",
        (who.turn, key),
    ).fetchone():
        result = json.loads(run["result_json"])
        if result.get("exit_code") != 0 or result.get("error"):
            raise Problem("计算依据必须来自成功运行的实验记录。失败原因可写在限制中。")
        text = result.get("stdout", "")
        ref = dict(
            kind="experiment",
            id=key,
            name=run["script"],
            turn_id=run["turn_id"],
            sha256=materials.digest(run["result_json"].encode()),
            script_sha256=run["sha256"],
        )
    else:
        record = evidence.material(db, who, key)
        text = record["extracted"]
        ref = evidence.compact(record, "material")
    start = text.find(item.quote)
    if start < 0 or text.find(item.quote, start + 1) >= 0:
        raise Problem("科研依据不能唯一定位。请复制一段连续原文，保留标点、空格和必要上下文。")
    return {**ref, "start": start, "line": text.count("\n", 0, start) + 1}


def bind(db, who, claim, delivered):
    result = claim.model_dump()
    if len(set(claim.depends_on)) != len(claim.depends_on):
        raise Problem("同一条主张的依赖版本不能重复。")
    result["depends_on"] = [
        evidence.compact(evidence.material(db, who, key), "material") for key in claim.depends_on
    ]
    seen = set()
    for spec, item in zip(claim.basis, result["basis"], strict=True):
        if spec.doi:
            if not (identifier := literature.doi(spec.doi)):
                raise Problem("文献 DOI 格式不符。请核对该版本的 DOI，或省略 doi。")
            item["doi"] = identifier
        ref = anchor(db, who, spec, delivered)
        if (ref["id"], ref["start"]) in seen:
            raise Problem("同一条主张重复引用了相同的原文位置。")
        seen.add((ref["id"], ref["start"]))
        item["source"] = ref
        # Different wording is a reason for review, not proof of a mismatch.
        item["differences"] = [
            name for key, name in CONDITIONS.items() if item[key].casefold() != result[key].casefold()
        ]
    result["needs_review"] = not any(
        b["relation"] == "supports" and not b["differences"] for b in result["basis"]
    ) or any(b["relation"] == "contradicts" for b in result["basis"])
    return result


def saved(db, post):
    row = db.execute("SELECT details_json FROM report_evidence WHERE post_id=?", (post,)).fetchone()
    return json.loads(row[0]).get("science", {}) if row else {}


def prepare(db, who, args, body):
    from . import goals

    review = review_selection(db, who.root["id"])
    assessment = args.get("assessment")
    if review:
        if assessment not in ASSESSMENTS:
            raise Problem("独立科学复核请填写 assessment，依据不足可选 insufficient。")
        if (
            assessment != "insufficient"
            and not db.execute(
                """SELECT 1 FROM events e JOIN turns t ON t.id=e.turn_id JOIN turns me ON t.session_id=me.session_id
               WHERE me.id=? AND e.kind='read' AND e.material_id IS NOT NULL
                 AND e.detail!='已到文末'""",
                (who.turn,),
            ).fetchone()
        ):
            raise Problem("请先用 read_material 查阅所选原件。无法查证时选 insufficient。")
    elif assessment:
        raise Problem("只有独立科学复核需要 assessment。")
    hypotheses = [parse(Hypothesis, raw) for raw in args.get("hypotheses", [])]
    claims = [parse(Claim, raw) for raw in args.get("claims", [])]
    labels = {h.label for h in hypotheses}
    if len(labels) != len(hypotheses) or len({c.label for c in claims}) != len(claims):
        raise Problem("假设或主张的 label 在各自列表中不能重复。")
    delivered = {p["id"]: p for p in evidence.delivered(db, who)} if claims else {}
    if claims and goals.is_owner(who):
        for review in selected_reviews(db, who.root["id"]):
            delivered[review["result"]] = {"body": review["reply"], "source_turn": review["review_turn"]}
    records = []
    for claim in claims:
        if claim.statement not in body:
            raise Problem("主张 statement 请逐字摘自本次提交的 body，使用替换数字后的文字。")
        if claim.hypothesis and claim.hypothesis not in labels:
            raise Problem("主张中的 hypothesis 请引用本次提交的假设 label。")
        records.append(bind(db, who, claim, delivered))
    data = {}
    if hypotheses or records:
        data.update(hypotheses=[h.model_dump() for h in hypotheses], claims=records)
    if assessment:
        data["assessment"] = assessment
    if (
        "message_id" not in args
        and goals.is_owner(who)
        and (prior := evidence.selected_report(db, who.root["id"]))
    ):
        update(db, data, prior)
    return data


def review_selection(db, root):
    row = db.execute(
        "SELECT json_extract(selection_json,'$.claim_review') FROM goal_commissions WHERE root_id=?",
        (root,),
    ).fetchone()
    return json.loads(row[0]) if row and row[0] else None


def reviews(db, root):
    """Only completed, separate opinions on this commission's actual report."""
    return rows(
        db,
        """SELECT request.*,reply.id AS result,reply.sender_id AS reviewer,reply.created_at AS submitted,
                  reply.body AS reply,reply.source_turn AS review_turn,
                  json_extract(g.selection_json,'$.claim_review.statement') AS statement,
                  json_extract(e.details_json,'$.science.assessment') AS assessment,
                  json_extract(e.details_json,'$.limitations') AS limits
           FROM room_posts original JOIN goal_commissions g
             ON json_extract(g.selection_json,'$.claim_review.source_report_id')=original.id
           JOIN room_posts request ON request.id=g.root_id AND request.room_id=original.room_id
           JOIN room_posts reply ON reply.reply_to=request.id AND reply.kind='submit_result'
           JOIN report_evidence e ON e.post_id=reply.id
           WHERE original.root_id=? AND original.room_id=? AND request.stopped_at IS NULL
           ORDER BY reply.seq""",
        (root["id"], root["room_id"]),
    )


def review_text(review):
    label = dict(zip(ASSESSMENTS, ("支持", "部分支持", "反驳", "证据不足"), strict=True))[
        review["assessment"]
    ]
    text = f"原判断　{review['statement']}\n独立复核　{label}\n{review['reply']}"
    return text + ("\n限制　" + review["limits"] if review["limits"] else "")


def selected_reviews(db, root):
    source = db.execute(
        """SELECT p.root_id AS id,p.room_id,c.selection_json FROM goal_commissions c
           JOIN room_posts p ON p.id=c.source_report_id WHERE c.root_id=?""",
        (root,),
    ).fetchone()
    if not source:
        return []
    choice = json.loads(source["selection_json"])
    if not choice.get("inherited") or not choice.get("notes"):
        return []
    return [r for r in reviews(db, source) if r["result"] in choice["notes"]]


def additions(db, post):
    """Compare the author's room grants at submission and now.

    A review session only sees a subset. Other versions already held by the
    reviewer were deliberately omitted, not granted after the review.
    """
    grants = db.execute(
        """SELECT rm.materials_json,w.settings_json,prev.value FROM room_posts p
           JOIN room_members rm ON rm.room_id=p.room_id AND rm.member_id=p.sender_id
           JOIN room_work w ON w.room_id=p.room_id AND w.member_id=p.sender_id
           JOIN room_versions v ON v.room_id=p.room_id AND v.revision=p.revision
           JOIN json_each(v.settings_json,'$.members') prev ON json_extract(prev.value,'$.member_id')=p.sender_id
           WHERE p.id=?""",
        (post,),
    ).fetchone()
    if not grants:
        return []
    # Compare the sets once, before fetching text, even for a large library.
    current = set(json.loads(grants[0])) | set(json.loads(grants[1]).get("library", []))
    before = json.loads(grants[2])
    added = current.difference(before["materials"], before.get("library", []))
    if not added:
        return []
    return rows(
        db,
        """SELECT id,name,substr(extracted,1,4096) AS header FROM materials
           WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id""",
        (encode(sorted(added)),),
    )


def sources(claim):
    return [*(b["source"] for b in claim["basis"]), *claim["depends_on"]]


def impact(claim, added):
    """Match same-name supplements, explicitly identified studies and Zotero siblings."""
    from .zotero import ORIGIN

    originals = [s for s in sources(claim) if s["kind"] == "material"]
    origins = {m[1] for s in originals if (m := ORIGIN.match(s["name"]))}
    studies = {value for b in claim["basis"] if (value := b.get("doi") or literature.doi(b["study"]))}
    matches = []
    for row in added:
        key = row["name"].casefold()
        if any(ref["name"].casefold() == key for ref in originals):
            matches.append({"id": row["id"], "reason": "同名新版本"})
        elif (match := ORIGIN.match(row["name"])) and match[1] in origins:
            matches.append({"id": row["id"], "reason": "同一 Zotero 条目有新附件或批注"})
        elif any(
            re.search(
                r"(?<![a-z0-9_.])" + re.escape(identifier) + r"(?![a-z0-9_/-]|\.[a-z0-9_./-])",
                row["header"],
                re.I,
            )
            for identifier in studies
        ):
            matches.append({"id": row["id"], "reason": "提及同一 DOI"})
    return matches


def quoted_claims(db, basis):
    """A message can contain multiple unrelated claims. Trace only the quoted one."""
    post = basis["source"]["id"]
    return [
        c
        for c in saved(db, post).get("claims", [])
        if c["statement"] in basis["quote"] or basis["quote"] in c["statement"]
    ]


def peer_changes(db, claim):
    for basis in claim["basis"]:
        ref = basis["source"]
        if ref["kind"] != "post":
            continue
        added = additions(db, ref["id"])
        ids = {m["id"] for c in quoted_claims(db, basis) for m in impact(c, added)}
        if ids:
            yield ref["id"], ids


def addressed(db, prior, label, current, changes):
    """Keep private version IDs out of both the lead's prompt and the saved warning."""
    ids = {ref["id"] for ref in sources(current)}
    if not current["change"] or any(c["id"] not in ids for c in changes if "id" in c):
        return False
    if not any("via" in c for c in changes):
        return True
    old = next((c for c in saved(db, prior).get("claims", []) if c["label"] == label), None)
    if not old:
        return False
    for basis in current["basis"]:
        if basis["source"]["kind"] == "post":
            ids.update(ref["id"] for c in quoted_claims(db, basis) for ref in sources(c))
    return all(versions <= ids for _, versions in peer_changes(db, old))


def changes_for(db, claim, added):
    changes = impact(claim, added)
    changes.extend(
        {"via": via, "reason": "其他成员引用的材料有更新"} for via in dict(peer_changes(db, claim))
    )
    return changes


def mark_affected(db, group, posts):
    """Flag new grants on the current report without changing its saved evidence."""
    if group["stage"] != "active":
        return
    for post in posts.values():
        claims = post.get("evidence", {}).get("science", {}).get("claims")
        if not claims or post["revision"] >= group["revision"]:
            continue
        if post["kind"] != "submit_report" and not (
            post["kind"] == "submit_result" and post["reply_to"] == post["root_id"]
        ):
            continue
        root = posts[post["root_id"]]
        selection = root.get("research_goal", {}).get("selection", {})
        if root["stopped_at"] or selection.get("claim_review"):
            continue
        successor = posts.get(post.get("continued_by"))
        if successor and not successor["stopped_at"]:
            continue
        added = additions(db, post["id"])
        affected = [c["label"] for c in claims if changes_for(db, c, added)]
        if affected:
            post["affected_claims"] = affected


def preview(db, report):
    """A projection for the original author only, without excerpts or peer inputs."""
    info = saved(db, report["id"])
    if not info:
        return {}
    added = additions(db, report["id"])
    result = {"hypotheses": info.get("hypotheses", []), "claims": []}
    for claim in info.get("claims", []):
        result["claims"].append(
            {
                **{
                    k: claim[k]
                    for k in ("label", "statement", "population", "comparison", "limits", "needs_review")
                },
                "changes": changes_for(db, claim, added),
            }
        )
    # Even a report that deferred the check can be followed by another
    # amendment. Compare against the original grants, without changing history.
    for item in info.get("pending", []):
        origin = item["report"]
        for old in saved(db, origin).get("claims", []):
            if old["label"] == item["label"]:
                item["changes"] = changes_for(db, old, additions(db, origin))
                break
        result.setdefault("pending", []).append(item)
    return result


def update(db, data, prior):
    before = preview(db, prior)
    if not before:
        return
    pending = before.get("pending", [])
    previous = {c["label"]: c for c in before["claims"]}
    for label, claim in previous.items():
        if claim["changes"]:
            pending.append(
                {
                    "label": label,
                    "statement": claim["statement"],
                    "changes": claim["changes"],
                    "report": prior["id"],
                }
            )
    for claim in data.get("claims", []):
        label = claim["label"]
        matching = [p for p in pending if p["label"] == label]
        if label in previous or matching:
            claim["previous_report"] = prior["id"] if label in previous else matching[-1]["report"]
        if matching:
            pending = [
                p
                for p in pending
                if p["label"] != label or not addressed(db, p["report"], label, claim, p["changes"])
            ]
            if any(p["label"] == label for p in pending):
                claim["needs_review"] = True
    if pending:
        data["pending"] = pending
