"""Private R17 desk routes. Mounted only by the single-user workbench."""

import json

from fastapi import APIRouter, BackgroundTasks, Request
from sqlalchemy.orm import Session

from spur.api import AnalysisBody, identify, payloads
from spur.errors import Failure
from spur.projects import member_for
from spur.research import Message, change
from spur.research.boards import edit
from spur.research.discussion import invite, post, snapshot
from spur.validation import identifier

router = APIRouter(prefix="/_local/projects/{project_id}/research")


def access(request: Request, session: Session, project: str, study: str, write=False):
    principal = identify(request)
    if project != "R17" or principal != "student":
        raise Failure("not_found")
    member = member_for(session, project, principal)
    identifier(study)
    if write and not member.can_analyze:
        raise Failure("forbidden")
    return member


def parse(request: Request, data: bytes, validate):
    payloads.require_media(request, b"application/json")
    try:
        # Reject ambiguous duplicate keys and values PostgreSQL text cannot store.
        value = json.loads(data.decode("utf-8"), object_pairs_hook=payloads.unique_fields)
        normalized = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        if b"\\u0000" in normalized:
            raise Failure("invalid_request")
        return validate(normalized)
    except (ValueError, RecursionError):
        raise Failure("invalid_request") from None


@router.get("/{study}", operation_id="readStudy")
def read_study(request: Request, project_id: str, study: str):
    with request.app.state.sessions.begin() as session:
        member = access(request, session, project_id, study)
        return snapshot(session, member, study)


@router.post("/{study}", operation_id="editStudy")
def update(request: Request, project_id: str, study: str, body: AnalysisBody):
    with request.app.state.sessions.begin() as session:
        member = access(request, session, project_id, study, write=True)
        return edit(session, member, study, parse(request, body, change.validate_json))


@router.post("/{study}/messages", status_code=202, operation_id="postResearchMessage")
def discuss(request: Request, project_id: str, study: str, body: AnalysisBody, background: BackgroundTasks):
    with request.app.state.sessions.begin() as session:
        member = access(request, session, project_id, study, write=True)
        message = parse(request, body, Message.model_validate_json)
        jobs = post(session, member, study, message)
    if jobs:
        background.add_task(invite, request.app.state.engine, jobs)
    return {"id": message.id}
