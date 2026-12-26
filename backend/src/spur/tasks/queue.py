"""PostgreSQL handoff for local, side-effect-free coverage work."""

import json
from dataclasses import dataclass, field
from uuid import uuid4

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from spur.coverage import InvalidCSV
from spur.errors import Failure
from spur.materials import ArtifactStore
from spur.projects import member_for

LEASE_SECONDS = 60


@dataclass(frozen=True)
class Sources:
    expected_rev: str
    predictions_rev: str
    log_rev: str
    expected: bytes = field(repr=False)
    predictions: bytes = field(repr=False)


@dataclass(frozen=True)
class Attempt:
    project: str
    task_id: str
    generation: int
    requester: str
    sources: Sources

    @property
    def key(self):
        return {"project": self.project, "task": self.task_id, "generation": self.generation}


def _access(session: Session, key: dict, requester: str) -> tuple[int, Sources] | str:
    """Read authorized immutable inputs, or identify a missing prerequisite."""
    try:
        member = member_for(session, key["project"], requester)
        if not member.can_analyze:
            return "authorization"
        refs = dict(session.execute(text("""
            SELECT slot, rev FROM task_input
            WHERE project_id=:project AND task_id=:task ORDER BY slot FOR SHARE
        """), key).all())
        expected, predictions = ArtifactStore(session, member).coverage_inputs(refs)
        return member.revision, Sources(
            refs["expected"], refs["predictions"], refs["log"], expected, predictions
        )
    except Failure as exc:
        if exc.code in ("not_found", "forbidden"):
            return "authorization"
        if exc.reason == "artifact_integrity":
            return exc.reason
        raise


def _next_event(session: Session, project: str):
    return session.execute(text("""
        SELECT e.event_id, e.task_id, e.task_revision, t.requested_by
        FROM outbox_event e
        JOIN project p ON p.id=e.project_id AND p.synthetic
        JOIN task t ON t.project_id=e.project_id AND t.id=e.task_id
        WHERE e.project_id=:project AND e.type='TaskReady'
          AND NOT EXISTS (
              SELECT FROM event_consumption c
              WHERE c.project_id=e.project_id AND c.event_id=e.event_id AND c.consumer='coverage'
          )
        ORDER BY e.occurred_at, e.event_id
        LIMIT 1 FOR UPDATE OF e SKIP LOCKED
    """), {"project": project}).one_or_none()


class CoverageQueue:
    def __init__(self, engine: Engine, project: str = "R17"):
        self.sessions = sessionmaker(engine)
        self.project = project
        self.worker_id = uuid4().hex

    def claim(self) -> Attempt | None:
        while True:
            with self.sessions.begin() as session:
                event = _next_event(session, self.project)
                if event is None:
                    return None
                key = {"project": self.project, "task": event.task_id}
                recorded = session.scalar(text("""
                    INSERT INTO event_consumption (project_id, consumer, event_id)
                    VALUES (:project, 'coverage', :event)
                    ON CONFLICT DO NOTHING RETURNING true
                """), {**key, "event": event.event_id})
                if not recorded:
                    continue
                access = _access(session, key, event.requested_by)
                if isinstance(access, str):
                    session.execute(text("""
                        UPDATE task SET state='Blocked', waiting_for=:reason, revision=revision+1
                        WHERE project_id=:project AND id=:task AND state='Ready' AND revision=:revision
                    """), {**key, "reason": access, "revision": event.task_revision})
                    continue
                member_revision, sources = access
                generation = session.scalar(text("""
                    UPDATE task SET state='Active', generation=generation+1, revision=revision+1
                    WHERE project_id=:project AND id=:task AND state='Ready' AND revision=:revision
                    RETURNING generation
                """), {**key, "revision": event.task_revision})
                if generation is None:
                    continue  # A delayed event cannot revive a different revision.
                session.execute(text("""
                    INSERT INTO attempt (
                        project_id, task_id, generation, worker_id, member_revision, lease_until
                    ) VALUES (
                        :project, :task, :generation, :worker, :member,
                        clock_timestamp() + :seconds * interval '1 second'
                    ) RETURNING generation
                """), {
                    **key, "generation": generation, "worker": self.worker_id,
                    "member": member_revision, "seconds": LEASE_SECONDS,
                }).scalar_one()
                return Attempt(self.project, event.task_id, generation, event.requested_by, sources)

    def renew(self, attempt: Attempt) -> bool:
        with self.sessions.begin() as session:
            return bool(session.scalar(text("""
                UPDATE attempt a SET lease_until=clock_timestamp() + :seconds * interval '1 second'
                FROM task t
                WHERE a.project_id=:project AND a.task_id=:task AND a.generation=:generation
                  AND a.worker_id=:worker AND a.ended_at IS NULL AND a.lease_until > clock_timestamp()
                  AND t.project_id=a.project_id AND t.id=a.task_id
                  AND t.state='Active' AND t.generation=a.generation
                RETURNING true
            """), {**attempt.key, "worker": self.worker_id, "seconds": LEASE_SECONDS}))

    def finish(self, attempt: Attempt, result: dict | InvalidCSV) -> bool:
        with self.sessions.begin() as session:
            key = attempt.key
            access = _access(session, key, attempt.requester)
            if not isinstance(access, str) and access[1] != attempt.sources:
                access = "artifact_integrity"
            if isinstance(access, str):
                outcome, reason, error = "blocked", access, None
            elif isinstance(result, InvalidCSV):
                outcome, reason, error = "invalid_input", None, json.dumps(result.issue)
            else:
                outcome = "checked"
                reason, error = ("acceptance" if result["passed"] else "diagnosis"), None
            current = session.scalar(text("""
                SELECT true FROM task WHERE project_id=:project AND id=:task
                  AND generation=:generation AND state='Active' AND requested_by=:requester FOR UPDATE
            """), {**key, "requester": attempt.requester})
            if not current:
                return False
            ended = session.scalar(text("""
                UPDATE attempt SET outcome=:outcome, ended_at=clock_timestamp()
                WHERE project_id=:project AND task_id=:task AND generation=:generation
                  AND worker_id=:worker AND ended_at IS NULL AND lease_until > clock_timestamp()
                RETURNING true
            """), {**key, "worker": self.worker_id, "outcome": outcome})
            if not ended:
                return False
            if outcome == "checked":
                session.execute(text("""
                    INSERT INTO coverage_result (project_id, task_id, generation, facts)
                    VALUES (:project, :task, :generation, CAST(:facts AS jsonb)) RETURNING task_id
                """), {**key, "facts": json.dumps(result, ensure_ascii=False)}).scalar_one()
            session.execute(text("""
                UPDATE task SET state=:state, revision=revision+1, waiting_for=:reason,
                       input_error=CAST(:error AS jsonb)
                WHERE project_id=:project AND id=:task RETURNING id
            """), {
                **key, "state": "Closed" if error else "Waiting", "reason": reason, "error": error,
            }).scalar_one()
            return outcome != "blocked"

    def recover(self) -> int:
        """Fence expired local work. Reopen blocked inputs only after rechecking them."""
        with self.sessions.begin() as session:
            candidates = session.execute(text("""
                SELECT t.id, t.generation, t.requested_by, t.revision, t.state
                FROM task t JOIN project p ON p.id=t.project_id AND p.synthetic
                LEFT JOIN attempt a ON a.project_id=t.project_id AND a.task_id=t.id
                                   AND a.generation=t.generation
                WHERE t.project_id=:project AND NOT EXISTS (
                    SELECT FROM coverage_result c WHERE c.project_id=t.project_id AND c.task_id=t.id
                ) AND (
                    (t.state='Active' AND a.ended_at IS NULL AND a.lease_until <= clock_timestamp())
                    OR t.waiting_for IN ('authorization', 'artifact_integrity')
                )
                ORDER BY t.id
            """), {"project": self.project}).all()
        count = 0
        for task in candidates:
            key = {"project": self.project, "task": task.id, "revision": task.revision}
            with self.sessions.begin() as session:
                access = _access(session, key, task.requested_by)
                if task.state != "Active" and isinstance(access, str):
                    continue
                current = session.scalar(text("""
                    SELECT true FROM task WHERE project_id=:project AND id=:task
                      AND revision=:revision AND state=:state FOR UPDATE
                """), {**key, "state": task.state})
                if not current:
                    continue
                if task.state != "Active":
                    _requeue(session, key)
                    count += 1
                    continue
                frozen = session.scalar(text("""
                    UPDATE attempt SET ended_at=clock_timestamp(), outcome='expired'
                    WHERE project_id=:project AND task_id=:task AND generation=:generation
                      AND ended_at IS NULL AND lease_until <= clock_timestamp()
                    RETURNING true
                """), {**key, "generation": task.generation})
                if not frozen:
                    continue
                if isinstance(access, str):
                    session.execute(text("""
                        UPDATE task SET state='Waiting', waiting_for=:reason, revision=revision+1
                        WHERE project_id=:project AND id=:task
                    """), {**key, "reason": access})
                else:
                    _requeue(session, key)
                count += 1
        return count


def _requeue(session: Session, key: dict):
    revision = session.execute(text("""
        UPDATE task SET state='Ready', waiting_for=NULL, revision=revision+1
        WHERE project_id=:project AND id=:task RETURNING revision
    """), key).scalar_one()
    session.execute(text("""
        INSERT INTO outbox_event (project_id, event_id, type, task_id, task_revision, cause_id)
        SELECT project_id, :event, 'TaskReady', task_id, :revision, event_id FROM outbox_event
        WHERE project_id=:project AND task_id=:task AND type='TaskReady'
        ORDER BY task_revision DESC LIMIT 1 RETURNING event_id
    """), {**key, "revision": revision, "event": uuid4().hex}).scalar_one()
