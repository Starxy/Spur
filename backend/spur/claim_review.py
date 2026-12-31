"""A researcher's explicit request for a fresh, narrowly scoped second opinion."""

from pydantic import Field

from . import continuation, goals, rooms, science, service
from .db import Problem, transaction
from .models import Id, ResearchGoal, Revision


class Request(Revision):
    id: Id
    reviewer: Id
    statement: science.Text
    materials: list[Id] = Field(min_length=1, max_length=12)
    python: bool = False


def question(statement):
    return "请独立核查所选材料能否支持下列判断，说明理由、证据位置、反例和限制。\n\n" + statement


def request(path, room_id, report_id, form: Request):
    with transaction(path) as db:
        signature = continuation.checksum([room_id, report_id, form.model_dump()])
        if db.execute("SELECT 1 FROM room_posts WHERE id=?", (form.id,)).fetchone():
            previous = science.review_selection(db, form.id)
            if not previous or previous["request_sha256"] != signature:
                raise Problem("这个操作号已用于不同的复核。")
            return {"id": form.id, "duplicate": True}
        group = rooms.room(db, room_id)
        rooms.active(group)
        service.check_revision(group, form.revision)
        root, report = continuation.source(db, room_id, report_id)
        if continuation.restriction(db, root, report["sender_id"]):
            raise Problem("来源委托的授权已变更，不能直接分享旧判断。")
        if form.statement not in report["body"]:
            raise Problem("请选择原报告中一段连续的判断。")
        reviewer = next((p for p in rooms.roster(db, room_id) if p["member_id"] == form.reviewer), None)
        if not reviewer or reviewer["disabled"] or form.reviewer == report["sender_id"]:
            raise Problem("请另选一位有效成员独立复核。")
        if len(set(form.materials)) != len(form.materials) or set(form.materials) - set(
            reviewer["materials"] + reviewer["library"]
        ):
            raise Problem("只能选这位复核人已获准的原件版本，不能重复。")
        if form.python and not {"write_output", "run_python"}.issubset(reviewer["tools"]):
            raise Problem("复核人没有获准在课题中运行 Python。")
        selection = {
            "source_report_id": report_id,
            "source_sha256": continuation.checksum(report["body"]),
            "statement": form.statement,
            "materials": form.materials,
            "python": form.python,
            "request_sha256": signature,
        }
        return rooms.enqueue(
            db,
            group,
            key=form.id,
            kind="assign_task",
            recipients=[form.reviewer],
            body=question(form.statement),
            claim_review=selection,
            native_tools=False,
        )


def register(db, post, review):
    goals.start(
        db,
        post,
        ResearchGoal(question=post["body"]).model_dump(),
        request=review["request_sha256"],
        selection={"claim_review": review},
    )
