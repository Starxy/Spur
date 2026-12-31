"""Version-bound numeric statements. An assertion about a cell is not a method review."""

import csv
import io
import json
import re
from collections import defaultdict
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from . import handoffs, materials
from .db import Problem, encode, now, one, rows
from .models import Id, Input

LABEL = r"[\w\u3400-\u9fff][\w.\-\u3400-\u9fff]{0,39}"
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3})?"
LITERAL = r"[+−-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+)(?:[eE][+−-]?\d{1,3})?"
TOKEN = re.compile(r"\{\{(" + LABEL + r")\}\}")
TOTALS = ("合计", "总计", "总和", "sum", "total")


class Fact(Input):
    label: str = Field(pattern="^" + LABEL + "$")
    source: str = Field(
        min_length=1, max_length=400, description="本轮原件 id、获准读取的附件 id 或本次提交的文件名"
    )
    column: str = Field(min_length=1, max_length=128)
    op: Literal["cell", "sum", "mean", "min", "max", "count"] = "cell"
    rows: list[Annotated[int, Field(ge=1, le=100000)]] = Field(
        default_factory=list, max_length=2048, description="表头后从 1 起的数据行，不填取全部"
    )
    digits: int = Field(default=6, ge=0, le=12, description="小数位数，按最接近的偶数舍入")
    unit: str = Field(default="", max_length=24, pattern=r"^[^\x00-\x1f]*$")
    depends_on: list[Id] = Field(
        default_factory=list, max_length=12, description="影响此值的其他授权原件 id"
    )
    version_note: str = Field(
        default="",
        max_length=480,
        pattern=r"^[^\x00]*$",
        description="仅在新增材料沿用原定义时，说明新旧依据各自的作用。两版都列入 depends_on。",
    )


class Citation(Input):
    label: str = Field(pattern="^" + LABEL + "$")
    via: Id
    reason: str = Field(min_length=1, max_length=900, pattern=r"^[^\x00]+$")


class Resolution(Input):
    objection_id: Id
    review_id: Id
    reason: str = Field(min_length=1, max_length=900, pattern=r"^[^\x00]+$")


def fields():
    return {
        "facts": {
            "type": "array",
            "maxItems": 12,
            "items": Fact.model_json_schema(),
            "description": "可选。将正文 {{标签}} 绑定到 CSV/TSV 的数值，或核对 标签=数字。单位按原列，不换算。",
        },
        "limitations": {
            "type": "string",
            "minLength": 1,
            "maxLength": 1500,
            "description": "确认仍未解决的差异或范围限制，随报告提交，保留待核对标记。",
        },
    }


def reviews(db, who):
    return rows(
        db,
        """
        SELECT p.id,p.seq,a.seq AS sent_seq,r.verdict,r.fully_read,p.reply_to AS task_id
        FROM room_posts p JOIN review_results r ON r.post_id=p.id
        JOIN room_posts a ON a.id=p.reply_to JOIN room_deliveries d ON d.post_id=p.id
        JOIN turns t ON t.id=d.turn_id JOIN turns me ON me.id=?
        WHERE p.root_id=? AND t.session_id=me.session_id AND t.seq<=me.seq
        AND (t.sent_at IS NOT NULL OR t.id=me.id) ORDER BY p.seq""",
        (who.turn, who.root["id"]),
    )


def resolve(db, who, proposed):
    if not proposed:
        return []
    seen = {r["id"]: r for r in reviews(db, who)}
    resolved = []
    used = set()
    for raw in proposed:
        try:
            choice = Resolution.model_validate(raw)
        except ValidationError as exc:
            raise Problem("解决异议需要原异议编号、后续复核意见编号和具体理由。") from exc
        earlier, later = seen.get(choice.objection_id), seen.get(choice.review_id)
        if (
            not earlier
            or not later
            or choice.objection_id in used
            or earlier["verdict"] == "verified"
            or later["verdict"] != "verified"
            or not later["fully_read"]
            or later["sent_seq"] <= earlier["seq"]
        ):
            raise Problem("只能使用本次收到的异议和其后另行送审并通过的完整复核。")
        before = {f["id"] for f in handoffs.attached(db, earlier["task_id"])}
        after = {f["id"] for f in handoffs.attached(db, later["task_id"])}
        if not before or not before <= after:
            raise Problem("解决依据没有覆盖原异议的全部文件版本，请保留异议并说明限制。")
        used.add(choice.objection_id)
        resolved.append(choice.model_dump())
    return resolved


def material(db, who, key):
    if not db.execute(
        "SELECT 1 FROM grants WHERE chat_id=? AND material_id=?", (who.post["chat_id"], key)
    ).fetchone():
        raise Problem("这项证据或依赖未获本会话的原件授权。")
    return materials.original(db, key)


def source(db, who, key, files):
    own = db.execute(
        "SELECT * FROM artifacts WHERE id IN (SELECT value FROM json_each(?)) AND name=?",
        (encode(files), key),
    ).fetchone()
    if own:
        return own, "artifact"
    if (
        "read_artifact" in who.people[who.member_id]["tools"]
        and db.execute(
            """SELECT 1 FROM post_files f JOIN room_posts p ON p.id=f.post_id
           JOIN room_deliveries d ON d.post_id=p.id WHERE p.root_id=? AND d.member_id=? AND f.artifact_id=?""",
            (who.root["id"], who.member_id, key),
        ).fetchone()
    ):
        return handoffs.received(db, who, key), "artifact"
    return material(db, who, key), "material"


def compute(db, who, raw, files):
    try:
        spec = Fact.model_validate(raw)
    except ValidationError as exc:
        raise Problem("请核对 facts 的 label、source、column、op 和数据行号。") from exc
    wanted = set(spec.rows)
    if len(wanted) != len(spec.rows):
        raise Problem("同一行不能重复计入。")
    item, kind = source(db, who, spec.source, files)
    suffix = Path(item["name"]).suffix.lower()
    if suffix not in (".csv", ".tsv"):
        raise Problem("只可核对带表头的 UTF-8 CSV 或 TSV。")
    deps = [compact(material(db, who, key), "material") for key in dict.fromkeys(spec.depends_on)]
    try:
        reader = csv.reader(
            io.StringIO(item["data"].decode("utf-8-sig"), newline=""),
            delimiter="," if suffix == ".csv" else "\t",
            strict=True,
        )
        header = next(reader, [])
        if header.count(spec.column) != 1:
            raise Problem("指定列不存在或列名不唯一。")
        idx = header.index(spec.column)
        values = []
        last_line = reader.line_num
        file_lines = []
        for n, entry in enumerate(reader, 1):
            first_line, last_line = last_line + 1, reader.line_num
            if n > 100000 or len(entry) != len(header):
                raise Problem("表超过十万行或行列不齐，请先核对原表。")
            if wanted and n not in wanted:
                continue
            if spec.op == "cell":
                file_lines = [first_line, last_line]
            text = entry[idx].strip()
            if not text or (
                spec.op != "count"
                and (
                    len(text) > 40
                    or not re.fullmatch(NUMBER, text)
                    or abs(Decimal(text).adjusted()) > 40
                )
            ):
                raise Problem(f"第 {n} 条数据为空或不是支持的有限数值，不自动补零。")
            values.append(Decimal(text) if spec.op != "count" else Decimal(1))
        if (
            not values
            or (wanted and len(values) != len(wanted))
            or spec.op == "cell"
            and len(values) != 1
        ):
            raise Problem("请核对数据行范围。cell 必须恰好选择一行，行号从表头后第 1 条起算。")
        with localcontext() as ctx:
            ctx.prec = 144
            if spec.op == "min":
                value = min(values)
            elif spec.op == "max":
                value = max(values)
            else:
                value = sum(values)
                if spec.op == "mean":
                    value /= len(values)
            rounded = value.quantize(Decimal(1).scaleb(-spec.digits), rounding=ROUND_HALF_EVEN)
            rendered = format(rounded.normalize(), "f") if rounded else "0"
    except (csv.Error, UnicodeError, InvalidOperation) as exc:
        raise Problem("无法无歧义地读取或计算这份表格。") from exc
    return {
        "label": spec.label,
        "value": rendered,
        "op": spec.op,
        "column": spec.column,
        "unit": spec.unit,
        "rows": spec.rows,
        **({"file_lines": file_lines} if file_lines else {}),
        "count": len(values),
        "digits": spec.digits,
        "source": compact(item, kind),
        "dependencies": deps,
        **({"version_note": spec.version_note} if spec.version_note else {}),
    }, value


def signature(args):
    return materials.digest(json.dumps(args, sort_keys=True, ensure_ascii=False).encode())


def same_request(db, prior, args):
    old = db.execute(
        "SELECT request_sha256 FROM report_evidence WHERE post_id=?", (prior["id"],)
    ).fetchone()
    if old:
        return old[0] == signature(args)
    return prior["body"] == args["body"] and not set(args).intersection(
        {
            "facts",
            "citations",
            "limitations",
            "resolutions",
            "takeaway",
            "source_ids",
            "stance",
            "review_actions",
            "hypotheses",
            "claims",
            "assessment",
        }
    )


def numbers(body, label, labels=(), *, bare=False):
    # Numeric literals only. A formula such as looB=23/11 asserts neither
    # 23 nor 11. Its result can be bound separately, including in a JSON field.
    decoration = r"(?:\*\*|__|`{1,3})?"
    # A number next to a name may be an example identifier. Require an
    # assignment for implicit citations, except for the familiar "合计 30".
    relation = r"(?:[=:：为是]|等于|共计?)"
    if bare or label in TOTALS:
        relation += "?"
    # Match the longest declared name (e.g. 甲组合计 before 合计).
    boundary = "".join(
        "(?<!" + re.escape(other.removesuffix(label)) + ")"
        for other in labels
        if other != label and other.endswith(label)
    )
    matches = re.finditer(
        boundary
        + (r"(?<![a-zA-Z0-9_])" if label.isascii() else "")
        + re.escape(label)
        + decoration
        + r'(?:"\s*:\s*"?|\s*'
        + relation
        + r")\s*"
        + decoration
        + r"("
        + LITERAL
        + r")(?![\d.,]\d|[eE\d%％]|[ \t]*[+\-*/×÷−^][ \t]*[+\-.(\d])",
        body,
    )
    # In "new − old = −8", the result belongs to the difference.
    operation = re.compile(r"[\w)\]}][ \t]*[-+*/×÷−^][ \t]*\Z")
    return [m[1] for m in matches if not operation.search(body[: m.start()])]


def compact(item, kind):
    return {"kind": kind, **{k: item[k] for k in ("id", "name", "sha256")}}


def simple_return(db, files, body):
    # An author has already consented to share *this* cell in plain text.
    # Do not supply a hidden cell to the recipient or infer which of two
    # same-named measurements they mean.
    found = []
    for key in files:
        item = one(db, "SELECT * FROM artifacts WHERE id=?", (key,))
        if not item["name"].lower().endswith(".csv") or item["size"] > 4096:
            continue
        try:
            data = list(csv.reader(io.StringIO(item["data"].decode("utf-8-sig")), strict=True))
        except (csv.Error, UnicodeError):
            continue
        if len(data) != 2 or any(len(r) != 1 for r in data):
            continue
        column, value = data[0][0], data[1][0].strip()
        if column.lower() not in TOTALS or len(value) > 48 or not re.fullmatch(NUMBER, value):
            continue
        found.append((item, column, value))
    if len(found) != 1:
        return []
    item, column, value = found[0]
    for label in TOTALS:
        if numbers(body, label):
            return [
                {
                    "label": label,
                    "value": value,
                    "op": "cell",
                    "column": column,
                    "rows": [1],
                    "source": compact(item, "artifact"),
                    "dependencies": [],
                    "unit": "",
                }
            ]
    return []


def delivered(db, who):
    """Only inbound work actually delivered to this native session, including a batch."""
    return rows(
        db,
        """SELECT p.id,p.seq,p.sender_id,p.kind,p.source_turn,p.reply_to,p.body
           FROM room_posts p LEFT JOIN discussion_batches b ON b.reply_id=p.id
           JOIN room_deliveries d ON d.post_id=coalesce(b.first_reply_id,p.id)
           JOIN turns t ON t.id=d.turn_id JOIN turns me ON me.id=? AND me.session_id=t.session_id
           WHERE p.root_id=? AND d.member_id=? AND p.kind IN ('submit_result','reply_message')
           AND (t.id=me.id OR (t.seq<me.seq AND t.sent_at IS NOT NULL AND t.status='done'))
           ORDER BY p.seq""",
        (who.turn, who.root["id"], who.member_id),
    )


def incoming(db, who):
    # Only values already submitted in text to this session, never a sibling
    # conversation, an undelivered reply or the sender's working papers.
    if "submit_report" not in who.tools:
        return []
    received = rows(
        db,
        """
        SELECT e.details_json,p.id FROM report_evidence e JOIN room_posts p ON p.id=e.post_id
        LEFT JOIN discussion_batches b ON b.reply_id=p.id
        JOIN room_deliveries d ON d.post_id=coalesce(b.first_reply_id,p.id)
        JOIN turns t ON t.id=d.turn_id
        JOIN turns me ON me.id=? WHERE p.root_id=? AND p.kind IN ('submit_result','reply_message')
        AND t.session_id=me.session_id AND t.seq<=me.seq AND (t.sent_at IS NOT NULL OR t.id=me.id)
        ORDER BY p.seq""",
        (who.turn, who.root["id"]),
    )
    return [
        {**fact, "via": r["id"]} for r in received for fact in json.loads(r["details_json"])["facts"]
    ]


def locator(fact):
    # A rejected post is rolled back, including its fresh artifact id. On
    # correction compare the same bytes, address and computation instead.
    source = fact["source"]
    if source["kind"] == "artifact" and "via" not in fact:
        source = {k: v for k, v in source.items() if k != "id"}
    stable = {
        k: v
        for k, v in fact.items()
        if k not in ("other_returns", "choice", "precise_values", "file_lines")
    }
    return signature({**stable, "source": source})


class Conflict(Problem):
    def __init__(self, task, fact, reported):
        self.task = task
        self.info = {
            "label": fact["label"],
            "locator": locator(fact),
            "reported": reported[:96],
            "value": fact["value"],
        }
        location = (
            ("任务结果 " + fact["via"])
            if "via" in fact
            else (
                f"{fact['source']['name']} · {fact['column']} · {fact['op']} · 数据行 {str(fact['rows'])[:90]}"
            )
        )
        super().__init__(
            f"数字冲突：{fact['label']} 写作 {reported[:96]}，{location} 为 {fact['value']}。"
            "请复查口径，改正后用新的操作编号提交，或在 limitations 中说明未解决的限制。"
        )


def record(db, turn, conflict):
    db.execute(
        "INSERT OR IGNORE INTO evidence_conflicts(turn_id,task_id,details_json,created_at) VALUES (?,?,?,?)",
        (turn, conflict.task, encode(conflict.info), now()),
    )


def conflicts(db, who, task):
    return [
        json.loads(r[0])
        for r in db.execute(
            """SELECT c.details_json FROM evidence_conflicts c JOIN turns t ON t.id=c.turn_id
        WHERE c.task_id=? AND t.session_id=(SELECT session_id FROM turns WHERE id=?) ORDER BY c.id""",
            (task, who.turn),
        )
    ]


def received_facts(received, args, explicit):
    """Only use claims delivered to the recipient. Never choose between different values silently."""
    by_label = defaultdict(list)
    for fact in received:
        by_label[fact["label"]].append(fact)
    selected = {}
    for raw in args.get("citations", []):
        try:
            choice = Citation.model_validate(raw)
        except ValidationError as exc:
            raise Problem("引用数字需填写 label、via 和选用该结果的理由 reason。") from exc
        if (
            choice.label in selected
            or choice.label in explicit
            or not any(f["via"] == choice.via for f in by_label.get(choice.label, ()))
        ):
            raise Problem("只能按标签选用本轮已收到的数字，每项限一份依据。请检查 reported_values。")
        selected[choice.label] = choice
    body = args["body"]
    labels = set(by_label) | explicit
    for label, group in by_label.items():
        if label in explicit:
            continue
        ref = selected.get(label)
        token = "{{" + label + "}}"
        written = claims(body, label, labels)
        if not ref and token not in body and not written:
            continue
        if not ref and len({(Decimal(f["value"]), f["unit"]) for f in group}) > 1:
            if args.get("limitations") and token not in body:
                continue
            raise Problem(
                f"各份结果中 {label} 的数值或单位不同。请核对 list_tasks.reported_values，"
                "在 citations 选定 label、via 并说明 reason，或省略引用并用 limitations 说明限制。"
            )
        chosen = next(f for f in group if f["via"] == ref.via) if ref else group[-1]
        result = dict(chosen)
        if ref:
            result["choice"] = ref.reason
        if len(group) > 1:
            result["other_returns"] = [
                {k: f[k] for k in ("via", "value", "unit")} for f in group if f is not chosen
            ]
        yield result


def claims(body, label, labels):
    if label in TOTALS and len(set(TOTALS).intersection(labels)) == 1:
        return [number for alias in TOTALS for number in numbers(body, alias, labels)]
    return numbers(body, label, labels)


def check_literal(task, fact, reported, original):
    number = Decimal(reported.replace("−", "-").replace(",", ""))
    if number == Decimal(fact["value"]) or any(
        number == Decimal(s) for s in fact.get("precise_values", ())
    ):
        return
    # A CSV may carry more precision than the display. Verify additional
    # digits against the original computation, never against a rounded value.
    # Only literals actually present in the submission may pass to a peer.
    places = -number.as_tuple().exponent
    if original is not None and fact["digits"] < places <= 12:
        with localcontext() as ctx:
            ctx.prec = 144
            if number == original.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN):
                fact.setdefault("precise_values", []).append(format(number, "f"))
                return
    raise Conflict(task, fact, reported)


def prepare(db, who, task, args, files):
    body = args["body"]
    computed = [compute(db, who, raw, files) for raw in args.get("facts", [])]
    facts = [fact for fact, _ in computed]
    originals = {fact["label"]: value for fact, value in computed}
    if len({f["label"] for f in facts}) != len(facts):
        raise Problem("同一次提交的数字标签不能重复。")
    if not facts:
        facts = simple_return(db, files, body)
    # A consultation response can only publish explicitly selected measurements.
    # Do not resolve tokens against another peer's answers or an earlier report.
    stale = []
    if "message_id" not in args:
        facts.extend(received_facts(incoming(db, who), args, {f["label"] for f in facts}))
        stale = inherit(db, who, args, facts)
    labels = {f["label"] for f in facts}
    takeaway = args.get("takeaway", "")
    for fact in facts:
        label, value = fact["label"], fact["value"]
        written = claims(args["body"], label, labels)
        if not written and label in originals and "{{" + label + "}}" not in body:
            # The author explicitly bound this label and supplied no
            # assignment or placeholder. Check all their bare readings.
            written = numbers(args["body"], label, labels, bare=True)
        if not written and "{{" + label + "}}" not in body:
            raise Problem("请在正文使用 {{" + label + "}} 引用这个数字，或写明 " + label + "=数字。")
        for reported in [*written, *claims(takeaway, label, labels)]:
            check_literal(task, fact, reported, originals.get(label))
        body = body.replace("{{" + label + "}}", value)
        takeaway = takeaway.replace("{{" + label + "}}", value)
    if TOKEN.search(body) or TOKEN.search(takeaway):
        raise Problem("有数字引用无法定位，请核对 label 和本次可用证据。")
    prior = conflicts(db, who, task)
    limits = args.get("limitations", "")
    for c in prior:
        c["corrected"] = any(locator(f) == c["locator"] for f in facts)
    if not limits and any(not c["corrected"] for c in prior):
        raise Problem("仍有数字冲突，请改正并引用原证据或在 limitations 中说明限制。")
    return body, {
        "status": "limited" if limits or stale else "partial" if facts else "unchecked",
        "facts": facts,
        "corrections": prior,
        "limitations": limits,
        "needs_recheck": stale,
        "resolutions": resolve(db, who, args.get("resolutions")),
    }


def save(db, post, args, details):
    db.execute("INSERT INTO report_evidence VALUES (?,?,?)", (post, signature(args), encode(details)))


def detail(db, posts):
    for post, data in db.execute(
        "SELECT post_id,details_json FROM report_evidence WHERE post_id IN (SELECT value FROM json_each(?))",
        (encode(list(posts)),),
    ):
        posts[post]["evidence"] = json.loads(data)


def public_summary(db, post):
    row = db.execute("SELECT details_json FROM report_evidence WHERE post_id=?", (post,)).fetchone()
    if not row:
        return None
    info = json.loads(row[0])
    # Only highlight sentences already present in the delivered body. The
    # original references, private excerpts and interpretations stay local.
    statements = [
        {"statement": c["statement"], "needs_review": c["needs_review"]}
        for c in info.get("science", {}).get("claims", [])
    ]
    if (
        not statements
        and not info["facts"]
        and not info.get("limitations")
        and not info.get("needs_recheck")
    ):
        return None
    return {
        "limitations": info["limitations"],
        **({"claims": statements} if statements else {}),
        **({"needs_recheck": info["needs_recheck"]} if info.get("needs_recheck") else {}),
        "facts": [{k: f[k] for k in ("label", "value", "unit")} for f in info["facts"]],
    }


def prior_values(db, report):
    """A same-name addition is a reason to check, never implicit supersession.

    Compare against the grants at the original computation. A second
    continuation may start from an already inherited fact.
    """
    row = db.execute(
        "SELECT details_json FROM report_evidence WHERE post_id=?", (report["id"],)
    ).fetchone()
    if not row:
        return
    for fact in json.loads(row[0])["facts"]:
        origin = fact.get("via") or fact.get("inherited_from") or report["id"]
        newer = rows(
            db,
            """
            SELECT m.id,m.name FROM room_posts p JOIN room_members rm
              ON rm.room_id=p.room_id AND rm.member_id=p.sender_id
            JOIN turns t ON t.id=p.source_turn
            JOIN access_log a ON a.chat_id=t.chat_id AND a.revision=t.revision
            JOIN json_each(rm.materials_json) j JOIN materials m ON m.id=j.value
            WHERE p.id=? AND m.id NOT IN (SELECT value FROM json_each(a.materials_json))
        """,
            (origin,),
        )
        changed = [
            {"original": ref["id"], "replacement": new["id"]}
            for ref in [fact["source"], *fact["dependencies"]]
            if ref["kind"] == "material"
            for new in newer
            if new["name"].casefold() == ref["name"].casefold() and new["id"] != ref["id"]
        ]
        yield fact, changed


def preview(db, report):
    return [
        {
            "label": f["label"],
            "unit": f["unit"],
            "value": f["value"],
            "needs_recheck": bool(changes),
            **({"changes": changes} if "via" not in f else {}),
        }
        for f, changes in prior_values(db, report)
    ]


def selected_report(db, root):
    return db.execute(
        """SELECT p.* FROM goal_commissions c JOIN room_posts p ON p.id=c.source_report_id
        WHERE c.root_id=? AND json_extract(c.selection_json,'$.report')=1
          AND json_extract(c.selection_json,'$.inherited')=1""",
        (root,),
    ).fetchone()


def dependencies(db, prior):
    yield from prior_values(db, prior)
    # A limited report may name an unresolved measurement without publishing
    # its old value. Trace just those names across explicitly selected reports
    # for validation, never include the older measurements in a new prompt.
    pending = set((public_summary(db, prior["id"]) or {}).get("needs_recheck", ()))
    while pending and (prior := selected_report(db, prior["root_id"])):
        for fact, changes in prior_values(db, prior):
            if fact["label"] in pending:
                pending.remove(fact["label"])
                if changes:
                    yield fact, changes


def inherit(db, who, args, facts):
    from . import goals

    if not goals.is_owner(who):
        return []
    prior = selected_report(db, who.root["id"])
    if not prior:
        return []
    stale = []
    body = args["body"]
    previous = list(dependencies(db, prior))
    labels = {f["label"] for f in facts} | {f["label"] for f, _ in previous}
    for old, changes in previous:
        label = old["label"]
        bound = next((f for f in facts if f["label"] == label), None)
        token = "{{" + label + "}}" in body
        written = claims(body, label, labels)
        if changes:
            ids = {f["id"] for f in [bound["source"], *bound["dependencies"]]} if bound else set()
            addresses = {c["original"] for c in changes}
            # A supplement can amend one condition while retaining the rest of
            # a protocol. This exception never licenses the obsolete data source.
            retained = addresses & ids
            explained = (
                bound
                and bound.get("version_note")
                and old["source"]["id"] not in retained
                and bound["source"]["id"] not in retained
            )
            if (retained and not explained) or not all(
                any(
                    c["original"] == ref
                    and c["replacement"] in ids
                    and (ref != old["source"]["id"] or c["replacement"] == bound["source"]["id"])
                    for c in changes
                )
                for ref in addresses
            ):
                if bound or token or (written and not args.get("limitations")):
                    raise Problem(
                        f"上次的 {label} 有新版本。请更新 facts 的来源与依赖。仅当新增材料保留部分原定义时，"
                        "可将两版依赖列入 depends_on，并用 version_note 写明各自用途。或不引用旧值并说明限制。"
                    )
                stale.append(label)
        elif not bound and (token or written):
            facts.append({"inherited_from": prior["id"], **old})
    return stale
