"""Join the current checks of an explicit order. No browser or model is needed here."""

import json

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from spur.errors import Failure
from spur.materials import ArtifactStore
from spur.projects import member_for
from spur.research.runs.rules import measure, summarize
from spur.research.runs.sources import check_view, records


def advance_next(engine: Engine, project: str = "R17") -> bool:
    # Task state and the accepted report are committed together. A pending check
    # doubles as the durable subscription; no consumption of unrelated deliveries.
    with engine.connect() as conn:
        pending = conn.execute(text("""
            SELECT r.id, c.task_id FROM study_run r
            JOIN run_check c ON (c.project_id, c.run_id) = (r.project_id, r.id)
            JOIN task t ON (t.project_id, t.id) = (c.project_id, c.task_id)
            WHERE r.project_id=:project AND r.state='checking' AND c.result IS NULL
              AND (t.state IN ('Closed','Delivered') OR
                   (t.state IN ('Waiting','Review','Reconcile') AND t.waiting_for IS DISTINCT FROM 'acceptance'))
            ORDER BY r.created_at, c.position
        """), {"project": project}).all()
    for run_id, task_id in pending:
        params = {"project": project, "run": run_id, "task": task_id}
        with Session(engine) as session, session.begin():
            run = session.execute(text("""
                SELECT * FROM study_run WHERE project_id=:project AND id=:run AND state='checking'
                FOR UPDATE SKIP LOCKED
            """), params).mappings().one_or_none()
            if not run:
                continue
            try:
                member = member_for(session, project, run.principal_id)
                if not member.can_analyze:
                    continue
                items = list(records(session, member, run.study_id, run_id, analyze=True))
                task = next((t for c, t in items if c.task_id == task_id and c.result is None), None)
                if not task or not ("coverage" in task or "inputError" in task):
                    continue
                files, _ = ArtifactStore(session, member).analysis_inputs(task["inputs"])
                result = measure(task, files)
            except Failure:
                continue  # revoked or damaged evidence cannot advance this order
            session.execute(text("""
                UPDATE run_check SET result=CAST(:result AS jsonb)
                WHERE project_id=:project AND run_id=:run AND task_id=:task AND result IS NULL
            """), {**params, "result": json.dumps(result)})
            checks = [check_view(c, t) for c, t in items]
            for check in checks:
                if check["taskId"] == task_id:
                    check["result"] = result
            if all(c["result"] is not None for c in checks):
                state = "ready" if summarize(checks, run.minimum) else "needs_input"
                session.execute(text("""
                    UPDATE study_run SET state=:state WHERE project_id=:project AND id=:run
                """), {**params, "state": state})
            return True
    return False
