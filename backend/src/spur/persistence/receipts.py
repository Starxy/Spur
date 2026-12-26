"""Reserve a target in the same transaction as the records it names."""

import json
from dataclasses import dataclass
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from spur.errors import Failure
from spur.projects import Member


@dataclass(frozen=True)
class Intent:
    key: str
    operation: str
    digest: str

    @classmethod
    def prepare(cls, key: str, operation: str, *fields: str | int) -> "Intent":
        data = json.dumps(
            [f"{operation}/v1", *fields],
            ensure_ascii=False, separators=(",", ":"), allow_nan=False,
        )
        return cls(key, operation, sha256(data.encode("utf-8")).hexdigest())


@dataclass(frozen=True)
class Reservation:
    target: str
    replay: bool
    matches: bool

    def require_match(self):
        if not self.matches:
            raise Failure("idempotency_conflict")


def reserve(session: Session, member: Member, intent: Intent) -> Reservation:
    target = uuid4().hex
    upload = intent.operation == "registerArtifact"
    scope = {**member.scope, "operation": intent.operation, "key": intent.key}
    inserted = session.scalar(
        text("""
            INSERT INTO request_receipt (
                project_id, principal_id, operation, request_key, request_digest,
                artifact_rev, task_id, status_code
            ) VALUES (:project, :principal, :operation, :key, :digest, :rev, :task, :status)
            ON CONFLICT (project_id, principal_id, operation, request_key) DO NOTHING
            RETURNING true
        """),
        {
            **scope, "digest": intent.digest,
            "rev": target if upload else None, "task": None if upload else target,
            "status": 201 if upload else 202,
        },
    )
    if inserted:
        return Reservation(target, replay=False, matches=True)

    # READ COMMITTED: only a *new* statement can see a concurrent winner.
    existing = session.execute(
        text("""
            SELECT coalesce(artifact_rev, task_id) AS target, request_digest
            FROM request_receipt WHERE project_id=:project AND principal_id=:principal
                AND operation=:operation AND request_key=:key FOR SHARE
        """),
        scope,
    ).one_or_none()
    if existing is None:
        raise Failure("unavailable", reason="missing_receipt")
    return Reservation(existing.target, replay=True, matches=existing.request_digest == intent.digest)
