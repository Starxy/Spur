"""Resolve project membership independently of transport credentials."""

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from spur.errors import Failure


@dataclass(frozen=True)
class Member:
    project: str
    principal: str
    policy_revision: int
    revision: int
    can_register: bool
    can_analyze: bool
    can_view_tasks: bool

    @property
    def scope(self):
        return {"project": self.project, "principal": self.principal}


def member_for(session: Session, project: str, principal: str) -> Member:
    policy = session.scalar(
        text("""
            SELECT policy_revision FROM project
            WHERE id=:project AND enabled AND synthetic FOR SHARE
        """),
        {"project": project},
    )
    if policy is None:
        raise Failure("not_found")
    row = session.execute(
        text("""
            SELECT revision, can_register, can_analyze, can_view_tasks
            FROM project_member
            WHERE project_id=:project AND principal_id=:principal AND enabled FOR SHARE
        """),
        {"project": project, "principal": principal},
    ).mappings().one_or_none()
    if not row:
        raise Failure("not_found")
    return Member(project, principal, policy, **row)
