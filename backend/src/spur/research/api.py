"""Private R17 desk routes. Mounted only by the single-user workbench."""

import json
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from spur.api import AnalysisBody, body_limit, identify, payloads
from spur.errors import Failure
from spur.projects import member_for
from spur.research import Message, change
from spur.research.boards import edit
from spur.research.discussion import invite, post, snapshot
from spur.research.inquiries import command as inquiry_command, service as inquiries
from spur.research.inquiries.sources import MaterialError
from spur.research.runs import command, service
from spur.validation import identifier

router = APIRouter(prefix="/_local/projects/{project_id}/research")
InquiryBody = Annotated[bytes, Depends(body_limit(1024 * 1024))]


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


@router.get("/{study}/runs", operation_id="readStudyRun")
def read_run(request: Request, project_id: str, study: str, run: str | None = None):
    with request.app.state.sessions.begin() as session:
        member = access(request, session, project_id, study)
        return service.read(session, member, study, identifier(run) if run is not None else None)


@router.get("/{study}/inquiries", operation_id="readInquiry")
def read_inquiry(request: Request, project_id: str, study: str, run: str | None = None):
    with request.app.state.sessions.begin() as session:
        member = access(request, session, project_id, study)
        return inquiries.read(session, member, study, identifier(run) if run is not None else None)


@router.get("/{study}/inquiries/{run}/sources/{source}", operation_id="readInquiryOriginal")
def read_original(request: Request, project_id: str, study: str, run: str, source: str):
    with request.app.state.sessions.begin() as session:
        member = access(request, session, project_id, study)
        return inquiries.original(session, member, study, identifier(run), identifier(source))


@router.post("/{study}/inquiries", operation_id="actOnInquiry")
def act_on_inquiry(request: Request, project_id: str, study: str, body: InquiryBody):
    try:
        with request.app.state.sessions.begin() as session:
            member = access(request, session, project_id, study, write=True)
            return inquiries.execute(session, member, study, parse(request, body, inquiry_command.validate_json))
    except MaterialError as error:
        return JSONResponse(error.detail, status_code=422)


@router.post("/{study}/runs", operation_id="actOnStudyRun")
def run_action(request: Request, project_id: str, study: str, body: AnalysisBody):
    with request.app.state.sessions.begin() as session:
        member = access(request, session, project_id, study, write=True)
        return service.execute(session, member, study, parse(request, body, command.validate_json))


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
