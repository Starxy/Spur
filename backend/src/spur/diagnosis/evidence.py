"""Current permissions, fixed originals and the limited R17 data-role grant."""

from dataclasses import dataclass, field

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from spur.coverage import InvalidCSV, check_coverage
from spur.diagnosis import TaskPacket, build_packet
from spur.diagnosis.executor import ROLE
from spur.model_access import grant_executor
from spur.errors import Failure
from spur.materials import ArtifactStore
from spur.persistence.receipts import matches_submission
from spur.projects import member_for


@dataclass(frozen=True)
class Evidence:
    originals: dict[str, bytes] = field(repr=False)
    authority: dict
    grant: RowMapping | None
    error: str | None = None

    def authorized(self, *, for_executor: str | None = None) -> bool:
        g = self.grant
        return bool(
            g and g.enabled and g.current and g.agent_id == "data"
            and g.role_revision == ROLE and g.executor == (for_executor or grant_executor())
            and g.granted_by == self.authority.get("principal") and g.authority == self.authority
        )

    def matches(self, session: Session, task) -> bool:
        if self.error:
            return False
        refs = {slot: self.authority[slot]["rev"] for slot in self.originals}
        return matches_submission(session, task.project_id, task, refs)

    def binding(self) -> dict:
        return self.authority | {
            "roleGrant": self.grant.revision,
            "firstLine": self.grant.first_line, "lastLine": self.grant.last_line,
        }

    def packet(self, facts: dict) -> TaskPacket:
        if not self.authorized():
            raise ValueError(self.error or "diagnosis_authorization")
        try:
            verified = check_coverage(
                self.authority["expected"]["rev"], self.originals["expected"],
                self.authority["predictions"]["rev"], self.originals["predictions"],
            )
        except InvalidCSV:
            raise ValueError("diagnosis_inputs") from None
        if verified != facts:
            raise ValueError("diagnosis_inputs")
        return build_packet(
            verified, self.authority["log"]["rev"], self.originals["log"],
            first=self.grant.first_line, last=self.grant.last_line,
        )


def read_evidence(session: Session, key: dict, principal: str) -> Evidence:
    try:
        member = member_for(session, key["project"], principal)
        if not member.can_analyze:
            raise Failure("forbidden")
        refs = dict(session.execute(text("""
            SELECT slot, rev FROM task_input
            WHERE project_id=:project AND task_id=:task ORDER BY slot FOR SHARE
        """), key).all())
        if len(refs) != 3:
            return Evidence({}, {}, None, "diagnosis_inputs")
        raw, authority = ArtifactStore(session, member).analysis_inputs(refs)
    except Failure as exc:
        reason = "diagnosis_inputs" if exc.reason == "artifact_integrity" else "diagnosis_authorization"
        return Evidence({}, {}, None, reason)
    grant = session.execute(text("""
        SELECT *, valid_until > clock_timestamp() AS current FROM diagnosis_grant
        WHERE project_id=:project AND task_id=:task FOR SHARE
    """), key).mappings().one_or_none()
    return Evidence(raw, authority, grant)


def lock_task(session: Session, key: dict) -> RowMapping | None:
    return session.execute(text("""
        SELECT t.*, c.facts, c.check_id, c.generation AS coverage_generation
        FROM task t JOIN coverage_result c ON c.project_id=t.project_id AND c.task_id=t.id
        WHERE t.project_id=:project AND t.id=:task
        FOR UPDATE OF t FOR SHARE OF c
    """), key).mappings().one_or_none()
