"""Small, project-scoped originals. File names are never used as storage keys."""

from collections.abc import Collection
from functools import cached_property
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from spur.errors import Failure
from spur.persistence.receipts import Intent, reserve
from spur.projects import Member
from spur.validation import Source

Kind = Literal["expected", "predictions", "log"]


class TextFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    kind: Kind | Literal["research"]
    source: Source
    data: bytes

    @field_validator("data")
    @classmethod
    def text_only(cls, value: bytes) -> bytes:
        if not value or b"\0" in value:
            raise ValueError("invalid file")
        value.decode("utf-8")
        return value

    @cached_property
    def checksum(self) -> str:
        return sha256(self.data).hexdigest()

    def intent(self, key: str) -> Intent:
        return Intent.prepare(
            key, "registerArtifact", self.kind, self.source, len(self.data), self.checksum
        )


class Upload(TextFile):
    """Only the three coverage roles are accepted by the public multipart API."""

    kind: Kind


class ArtifactStore:
    def __init__(self, session: Session, member: Member):
        self.session = session
        self.member = member

    def register(self, intent: Intent, content: TextFile) -> dict:
        kind, source, data = content.kind, content.source, content.data
        sha = content.checksum
        receipt = reserve(self.session, self.member, intent)
        rev = receipt.target
        if receipt.replay:
            artifacts, _ = self._load([rev])
            receipt.require_match()
            stored = artifacts[rev]
            return {
                "rev": rev, "kind": stored.kind, "source": stored.source,
                "sizeBytes": stored.size_bytes, "sha256": stored.sha256,
            }
        params = {**self.member.scope, "rev": rev}
        self.session.execute(
            text("""
                INSERT INTO artifact_revision (
                    project_id, rev, kind, source, size_bytes, sha256, payload, registered_by
                ) VALUES (:project, :rev, :kind, :source, :size, :sha, :data, :principal)
                RETURNING rev
            """),
            {**params, "kind": kind, "source": source, "size": len(data), "sha": sha, "data": data},
        ).scalar_one()
        self.session.execute(
            text("""
                INSERT INTO artifact_grant (
                    project_id, rev, principal_id, can_view, can_read, can_analyze
                ) VALUES (:project, :rev, :principal, true, true, :analyze)
                RETURNING rev
            """),
            {**params, "analyze": self.member.can_analyze},
        ).scalar_one()
        return {"rev": rev, "kind": kind, "source": source, "sizeBytes": len(data), "sha256": sha}

    def read(self, rev: str) -> bytes:
        artifacts, _ = self._load([rev])
        if artifacts[rev].kind == "research":
            # These originals are only addressable via their study and order.
            raise Failure("not_found")
        return artifacts[rev].payload

    def research_files(self, refs: list[str], *, analyze: bool) -> tuple[list, dict]:
        originals, grants = self._load(refs, analyze=analyze)
        if any(a.kind != "research" or a.registered_by != self.member.principal for a in originals.values()):
            raise Failure("not_found")
        authority = {
            "principal": self.member.principal, "policyRevision": self.member.policy_revision,
            "memberRevision": self.member.revision,
            "grants": {rev: grants[rev].revision for rev in refs},
        }
        return [originals[rev] for rev in refs], authority

    def authorized(self, inputs: dict[str, str], *, analyze: bool) -> dict:
        _, rights = self._load(inputs.values(), inputs, analyze)
        return rights

    def verified_digests(self, inputs: dict[str, str], *, analyze: bool) -> dict[str, str]:
        originals, _ = self._load(inputs.values(), inputs, analyze)
        return {slot: originals[rev].sha256 for slot, rev in inputs.items()}

    def coverage_inputs(self, inputs: dict[str, str]) -> tuple[bytes, bytes]:
        originals, _ = self._load(inputs.values(), inputs, analyze=True)
        return originals[inputs["expected"]].payload, originals[inputs["predictions"]].payload

    def analysis_inputs(self, inputs: dict[str, str]) -> tuple[dict[str, bytes], dict]:
        """Return verified originals and the authority actually used, for platform checks only."""
        originals, grants = self._load(inputs.values(), inputs, analyze=True)
        authority = {
            "principal": self.member.principal, "policyRevision": self.member.policy_revision,
            "memberRevision": self.member.revision,
        }
        for slot, rev in inputs.items():
            artifact = originals[rev]
            authority[slot] = {
                "rev": rev, "sha256": artifact.sha256, "owner": artifact.registered_by,
                "grantRevision": grants[rev].revision,
            }
        return {slot: originals[rev].payload for slot, rev in inputs.items()}, authority

    def _load(
        self, refs: Collection[str], slots: dict[str, str] | None = None, analyze: bool = False
    ) -> tuple[dict, dict]:
        params = {**self.member.scope, "refs": sorted(set(refs))}
        originals = self.session.execute(
            text("""
                SELECT rev, kind, source, size_bytes, sha256, payload, registered_by FROM artifact_revision
                WHERE project_id=:project AND rev=ANY(:refs) ORDER BY rev FOR SHARE
            """),
            params,
        ).mappings()
        artifacts = {row.rev: row for row in originals}
        grants = self.session.execute(
            text("""
                SELECT rev, can_view, can_read, can_analyze, revision FROM artifact_grant
                WHERE project_id=:project AND principal_id=:principal AND rev=ANY(:refs)
                ORDER BY rev FOR SHARE
            """),
            params,
        ).mappings()
        rights = {row.rev: row for row in grants}
        for rev in params["refs"]:
            if rev not in artifacts or rev not in rights or not rights[rev].can_view:
                raise Failure("not_found")
        for grant in rights.values():
            if not grant.can_read or (analyze and not grant.can_analyze):
                raise Failure("forbidden")
        for slot, rev in (slots or {}).items():
            if artifacts[rev].kind != slot:
                raise Failure("invalid_request")
        for artifact in artifacts.values():
            if (len(artifact.payload) != artifact.size_bytes
                    or sha256(artifact.payload).hexdigest() != artifact.sha256):
                raise Failure("unavailable", reason="artifact_integrity")
        return artifacts, rights
