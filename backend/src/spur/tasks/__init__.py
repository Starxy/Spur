"""Intake writes Ready once. Reading a task never dispatches work."""

import json
from uuid import uuid4
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.orm import Session

from spur.acceptance.service import read_report
from spur.diagnosis.service import read_diagnosis
from spur.errors import Failure
from spur.materials import ArtifactStore
from spur.persistence.receipts import Intent, analysis_intent, matches_submission, reserve
from spur.projects import Member
from spur.validation import Identifier, Question


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    expected: Identifier
    predictions: Identifier
    log: Identifier


class Analysis(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    kind: Literal["coverage_diagnosis"]
    question: Question
    inputs: Inputs

    def intent(self, key: str) -> Intent:
        return analysis_intent(key, self.kind, self.question, self.inputs.model_dump())


def accept(
    session: Session, member: Member, intent: Intent, request: Analysis, cause: str, *, study: str | None = None,
) -> dict:
    study_id = study if study != member.project else None
    if study_id and not session.scalar(text("""
        SELECT true FROM research_space
        WHERE project_id=:project AND principal_id=:principal AND id=:study FOR KEY SHARE
    """), {**member.scope, "study": study_id}):
        raise Failure("not_found")
    inputs = request.inputs.model_dump()
    grants = ArtifactStore(session, member).authorized(inputs, analyze=True)
    receipt = reserve(session, member, intent)
    task_id = receipt.target
    response = {
        "taskId": task_id,
        "statusUrl": f"/api/v1/projects/{member.project}/tasks/{task_id}",
    }
    params = {**member.scope, "task": task_id, "study": study_id}
    if receipt.replay:
        get_task(session, member, task_id, for_analysis=True)
        receipt.require_match()
        if session.scalar(text("""
            SELECT study_id FROM task WHERE project_id=:project AND id=:task
        """), params) != study_id:
            raise Failure("idempotency_conflict")
        return response
    session.execute(
        text("""
            INSERT INTO task (
                project_id, id, kind, question, rule_revision, requested_by, study_id, basis, state, revision
            ) VALUES (:project, :task, :kind, :question, 'coverage/v1', :principal, :study, 'direct', 'Ready', 1)
            RETURNING id
        """),
        {**params, "kind": request.kind, "question": request.question},
    ).scalar_one()
    for slot, rev in inputs.items():
        grant = grants[rev]
        snapshot = {
            "principalId": member.principal,
            "policyRevision": member.policy_revision,
            "memberRevision": member.revision,
            "grantRevision": grant.revision,
            "canView": grant.can_view,
            "canRead": grant.can_read,
            "canAnalyze": grant.can_analyze,
        }
        session.execute(
            text("""
                INSERT INTO task_input (
                    project_id, task_id, slot, rev, grant_revision, grant_snapshot
                ) VALUES (:project, :task, :slot, :rev, :revision, CAST(:snapshot AS jsonb))
                RETURNING slot
            """),
            {
                **params, "slot": slot, "rev": rev,
                "revision": grant.revision, "snapshot": json.dumps(snapshot),
            },
        ).scalar_one()
    session.execute(
        text("""
            INSERT INTO outbox_event (project_id, event_id, type, task_id, task_revision, cause_id)
            VALUES (:project, :event, 'TaskReady', :task, 1, :cause)
            RETURNING event_id
        """),
        {**params, "event": uuid4().hex, "cause": cause},
    ).scalar_one()
    return response


def recent_tasks(
    session: Session, member: Member, *, study: str | None = None, delivered_only: bool = False,
) -> dict:
    """Only the requester's own readable receipts, without loading file contents."""
    rows = session.execute(text("""
        SELECT t.id, t.kind, t.question, t.state, t.created_at, r.request_digest,
               jsonb_object_agg(i.slot, i.rev) AS inputs
        FROM task t
        JOIN request_receipt r ON r.project_id=t.project_id AND r.task_id=t.id
            AND r.principal_id=t.requested_by AND r.operation='createAnalysis'
        JOIN task_input i ON i.project_id=t.project_id AND i.task_id=t.id
        JOIN artifact_grant g ON g.project_id=t.project_id AND g.rev=i.rev
            AND g.principal_id=t.requested_by AND g.can_view AND g.can_read
        WHERE t.project_id=:project AND t.requested_by=:principal
          AND (CAST(:study AS varchar) IS NULL OR coalesce(t.study_id, t.project_id)=:study)
          AND (NOT :delivered_only OR t.state='Delivered')
        GROUP BY t.project_id, t.id, r.request_digest HAVING count(*)=3
        ORDER BY t.created_at DESC, t.id DESC LIMIT 12
    """), {**member.scope, "study": study, "delivered_only": delivered_only})
    return {"tasks": [
        {
            "taskId": row.id, "question": row.question, "state": row.state,
            "createdAt": row.created_at.isoformat(),
        }
        for row in rows if analysis_intent("", row.kind, row.question, row.inputs).digest == row.request_digest
    ]}


def get_task(
    session: Session, member: Member, task_id: str, *, for_analysis: bool = False, study: str | None = None,
) -> dict:
    params = {**member.scope, "task": task_id}
    task = session.execute(
        text("""
            SELECT id, revision, kind, question, rule_revision, state, requested_by, study_id,
                   generation, waiting_for, input_error, report_id FROM task
            WHERE project_id=:project AND id=:task FOR SHARE
        """),
        params,
    ).mappings().one_or_none()
    if (
        task is None or (task.requested_by != member.principal and not member.can_view_tasks)
        or (study and (task.study_id or member.project) != study)
    ):
        raise Failure("not_found")
    inputs = dict(session.execute(
        text("""
            SELECT slot, rev FROM task_input WHERE project_id=:project AND task_id=:task
            ORDER BY slot FOR SHARE
        """),
        params,
    ).all())
    if not matches_submission(session, member.project, task, inputs):
        raise Failure("not_found")
    digests = ArtifactStore(session, member).verified_digests(inputs, analyze=for_analysis)
    coverage = session.scalar(text("""
        SELECT facts FROM coverage_result WHERE project_id=:project AND task_id=:task FOR SHARE
    """), params)
    if coverage and any(coverage.get(slot) != inputs[slot] for slot in ("expected", "predictions")):
        raise Failure("not_found")
    details = {}
    if task.waiting_for == "acceptance_rejected":
        details["acceptanceFailure"] = session.execute(text("""
            SELECT reason FROM acceptance WHERE project_id=:project AND task_id=:task
              AND task_revision=:revision AND NOT passed
        """), {**params, "revision": task.revision - 1}).scalar_one()
    elif coverage and not task.report_id:
        details = read_diagnosis(session, params, task, member.principal)
    return {
        "taskId": task.id,
        "revision": task.revision,
        "kind": task.kind,
        "question": task.question,
        "inputs": inputs,
        "ruleRevision": task.rule_revision,
        "state": task.state,
        **({"generation": task.generation} if task.revision > 1 else {}),
        "waitingFor": [task.waiting_for] if task.waiting_for else [],
        **({"coverage": coverage} if coverage else {}),
        **details,
        **({"inputError": task.input_error} if task.input_error else {}),
        "report": read_report(session, params, task, coverage, digests) if task.report_id else None,
    }
