"""One local transaction per attempt, including the authorization checks."""

from collections.abc import Callable

from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from spur.errors import Failure
from spur.projects import Member, member_for


def execute[T](
    sessions: sessionmaker,
    project: str,
    principal: str,
    action: Callable[[Session, Member], T],
    *,
    operation: str,
) -> T:
    def attempt():
        with sessions.begin() as session:
            member = member_for(session, project, principal)
            # Project permission precedes validation. Object-level grants are
            # checked by the selected action before reading or reserving a key.
            allowed = {
                "registerArtifact": member.can_register,
                "createAnalysis": member.can_analyze,
                "getTask": True,
                "recentTasks": True,
                "requestDiagnosis": member.can_analyze,
                "readArtifact": True,
            }
            if not allowed.get(operation, False):
                raise Failure("forbidden")
            return action(session, member)

    try:
        return attempt()
    except DBAPIError as exc:
        # PostgreSQL aborted this transaction. Never retry an ambiguous commit.
        if getattr(exc.orig, "sqlstate", None) != "40P01":
            raise
        return attempt()
