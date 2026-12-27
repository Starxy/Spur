"""Read and authorize the same versioned checks for the UI and for the workers."""

from sqlalchemy import text
from sqlalchemy.orm import Session

from spur.acceptance import same_json
from spur.errors import Failure
from spur.materials import ArtifactStore
from spur.projects import Member
from spur.research.runs.rules import measure
from spur.tasks import get_task


def records(session: Session, member: Member, study: str, run_id: str, *, analyze=False):
    rows = session.execute(text("""
        SELECT * FROM run_check WHERE project_id=:project AND run_id=:run
        ORDER BY version, position
    """), {**member.scope, "run": run_id}).mappings()
    for row in rows:
        # Derived values (including those from superseded exports) follow original access.
        task = get_task(session, member, row.task_id, study=study, for_analysis=analyze)
        if row.result is not None:
            store = ArtifactStore(session, member)
            files = {slot: store.read(rev) for slot, rev in task["inputs"].items()}
            if not same_json(row.result, measure(task, files)):
                raise Failure("unavailable", reason="count_mismatch")
        yield row, task


def check_view(row, task):
    report = task["report"]
    return {
        "name": row.name, "position": row.position, "version": row.version, "change": row.change,
        "result": row.result, "reportId": report["reportId"] if report else None,
        **{k: task[k] for k in ("taskId", "inputs", "state", "revision", "generation", "waitingFor",
                               "diagnosisTrace", "inputError") if k in task},
    }
