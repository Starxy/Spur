"""HTTP adapter for local intake, task reads and explicit diagnosis requests."""

import logging
from collections.abc import AsyncIterator, Callable
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from fastapi.responses import JSONResponse

from spur.api import payloads
from spur.diagnosis.executor import default_executor
from spur.model_access import destination_matches, public_destination
from spur.diagnosis.service import diagnose, grant_demo
from spur.errors import Failure
from spur.intake import execute
from spur.materials import ArtifactStore
from spur.research.boards import ensure_example, key
from spur.tasks import accept, get_task, recent_tasks
from spur.validation import identifier

router = APIRouter(prefix="/api/v1/projects/{project_id}")
logger = logging.getLogger(__name__)

ERRORS = {
    "unauthenticated": (401, "请提供有效的身份证明。"),
    "forbidden": (403, "未获准执行此操作。"),
    "not_found": (404, "未找到请求的对象。"),
    "idempotency_conflict": (409, "该请求键已用于不同内容。"),
    "task_conflict": (409, "任务状态或授权范围已变化，请刷新核对。"),
    "too_large": (413, "文件或请求正文超过大小上限。"),
    "unsupported_media": (415, "不支持此请求媒体类型。"),
    "invalid_request": (422, "请检查请求格式和输入。"),
    "unavailable": (503, "服务暂不可用，请保留原请求键重试。"),
}


def request_id(request: Request) -> str:
    if not hasattr(request.state, "trace_id"):
        request.state.trace_id = uuid4().hex
    return request.state.trace_id


async def handle_failure(request: Request, exc: Failure):
    status, message = ERRORS[exc.code]
    trace_id = request_id(request)
    if status == 503:
        logger.warning(
            "request_id=%s operation=%s reason=%s",
            trace_id, request.scope["route"].operation_id, exc.reason,
        )
    return JSONResponse(
        {"code": exc.code, "message": message, "requestId": trace_id},
        status_code=status,
        headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
    )


def identify(request: Request) -> str:
    if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
        raise Failure("unauthenticated")
    headers = request.headers.getlist("authorization")
    if len(headers) != 1:
        raise Failure("unauthenticated")
    scheme, _, token = headers[0].partition(" ")
    if scheme.lower() != "bearer":
        raise Failure("unauthenticated")
    return request.app.state.identities.resolve(token, request.path_params["project_id"])


def body_limit(limit: int):
    async def read(request: Request) -> AsyncIterator[bytes]:
        length = request.headers.get("content-length")
        if length is not None and not (length.isascii() and length.isdecimal()):
            raise Failure("invalid_request")
        if length is not None and (len(length) > 20 or int(length) > limit):
            raise Failure("too_large")
        # Limit concurrent buffers before starting a transaction. Keep the
        # slot until the route has finished using its copy of the input.
        async with request.app.state.write_slots:
            data = bytearray()
            async for chunk in request.stream():
                if len(data) + len(chunk) > limit:
                    raise Failure("too_large")
                data.extend(chunk)
            yield bytes(data)

    return read


ArtifactBody = Annotated[bytes, Depends(body_limit(2 * 1024 * 1024))]
AnalysisBody = Annotated[bytes, Depends(body_limit(32 * 1024))]


def dispatch(request: Request, project: str, action: Callable):
    return execute(
        request.app.state.sessions, project, identify(request), action,
        operation=request.scope["route"].operation_id,
    )


def write(request: Request, project: str, decode: Callable, action: Callable):
    # Parse outside the transaction. Defer format errors until after authorization.
    try:
        key, data = decode()
        command = (data.intent(key), data)
    except Failure as exc:
        if exc.code == "too_large":
            raise
        command = exc
    except (ValueError, RecursionError):
        command = Failure("invalid_request")

    def perform(session, member):
        if isinstance(command, Failure):
            raise command
        return action(session, member, *command)

    return dispatch(request, project, perform)


@router.post("/artifacts", status_code=201, operation_id="registerArtifact")
def register_artifact(request: Request, project_id: str, body: ArtifactBody):
    return write(
        request, project_id,
        lambda: payloads.upload(request, body),
        lambda session, member, intent, data: ArtifactStore(session, member).register(intent, data),
    )


@router.get("/artifacts/{rev}/content", operation_id="readArtifact")
def read_artifact(request: Request, project_id: str, rev: str):
    data = dispatch(
        request, project_id,
        lambda session, member: ArtifactStore(session, member).read(identifier(rev)),
    )
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Cache-Control": "no-store", "Content-Disposition": "attachment"},
    )


@router.post("/analyses", status_code=202, operation_id="createAnalysis")
def create_analysis(request: Request, project_id: str, body: AnalysisBody):
    cause = request_id(request)
    study = getattr(request.state, "study", None)

    def submit(session, member, intent, data):
        # A check can be the first write to a built-in study. Its task needs the
        # same parent row as a board edit, in the same transaction.
        if study and study != member.project:
            ensure_example(session, key(member, study))
        return accept(session, member, intent, data, cause, study=study)

    return write(request, project_id, lambda: payloads.analysis(request, body), submit)


@router.get("/tasks", operation_id="recentTasks")
def list_tasks(request: Request, response: Response, project_id: str):
    response.headers["Cache-Control"] = "no-store"
    return dispatch(request, project_id, lambda session, member: recent_tasks(
        session, member, study=getattr(request.state, "study", None),
    ))


@router.get("/tasks/{id}", operation_id="getTask")
def read_task(request: Request, response: Response, project_id: str, id: str):
    response.headers["Cache-Control"] = "no-store"
    task = dispatch(
        request, project_id,
        lambda session, member: get_task(
            session, member, identifier(id), study=getattr(request.state, "study", None),
        ),
    )
    destination = public_destination()
    if task["state"] == "Waiting" and "modelUrl" in destination:
        task["diagnosisModel"] = destination
    return task


@router.post("/tasks/{id}/diagnosis", status_code=202, operation_id="requestDiagnosis")
def request_diagnosis(
    request: Request, project_id: str, id: str, body: AnalysisBody, background: BackgroundTasks,
):
    def check(session, member):
        if project_id != "R17" or member.principal != "student":
            raise Failure("not_found")
        get_task(session, member, identifier(id), for_analysis=True, study=getattr(request.state, "study", None))
        return payloads.approval(request, body)

    approval = dispatch(request, project_id, check)
    if not destination_matches(approval.modelBinding) or (
        approval.consent == "one_local_request" and approval.modelBinding
    ):
        raise Failure("task_conflict")
    engine = request.app.state.engine
    # Recheck the exact revision, log and authority under lock before creating a grant.
    if not grant_demo(
        engine, id, approval.logRev, first=approval.first, last=approval.last,
        revision=approval.revision, generation=approval.generation,
    ):
        raise Failure("task_conflict")
    background.add_task(diagnose, engine, id, default_executor())
    return {"taskId": id, "statusUrl": f"/api/v1/projects/{project_id}/tasks/{id}"}
