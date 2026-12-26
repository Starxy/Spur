"""Local credentials map to synthetic projects only. They never enter a session."""

import os
import re
from dataclasses import dataclass
from secrets import compare_digest

from spur.errors import Failure
from spur.validation import identifier

TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*")


@dataclass(frozen=True)
class Identity:
    principal: str
    projects: frozenset[str] = frozenset({"R17"})
    enabled: bool = True


def development_only():
    if os.getenv("SPUR_ENV") != "development":
        raise RuntimeError("The local identity provider requires SPUR_ENV=development")


class LocalIdentities:
    def __init__(self, credentials: dict[str, Identity] | None = None):
        development_only()
        if credentials is None:
            credentials = {os.getenv("SPUR_DEV_TOKEN", ""): Identity("student")}
        if not credentials or any(not TOKEN.fullmatch(value) for value in credentials):
            raise RuntimeError("A valid local bearer credential is required")
        self._credentials = dict(credentials)

    def resolve(self, token: str, project: str) -> str:
        if TOKEN.fullmatch(token):
            for value, identity in self._credentials.items():
                if compare_digest(value, token) and identity.enabled:
                    if identifier(project) not in identity.projects:
                        raise Failure("not_found")
                    return identity.principal
        raise Failure("unauthenticated")
