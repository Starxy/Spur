"""Loopback-only HTTP interface. The browser owns no runtime process or credential."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import quote, unquote

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from filelock import FileLock
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from . import (
    agenda,
    capabilities,
    claim_review,
    discovery,
    drafts,
    goals,
    inbox,
    materials,
    mcp_servers,
    member_activity,
    memory,
    research_tools,
    resources,
    room_files,
    room_folders,
    rooms,
    service,
    skill_home,
    skill_import,
    supervision,
    welcome,
    zotero,
)
from . import impact as edit_impact
from .config import FRONTEND, PORT, Paths
from .db import Problem, init, one, transaction
from .models import (
    Access,
    Chat,
    DiscussionMode,
    EditMember,
    EditRoom,
    FollowUpPolicy,
    Id,
    Member,
    Message,
    Positive,
    Post,
    ReviseGoal,
    Revision,
    Room,
    Runtime,
    Skill,
    Stage,
    StopWork,
    Title,
)
from .signin import BrowserLogin
from .worker import Worker, reconcile


# Interactive clients can only start native work. Reject a stale client's opt-out
# rather than silently giving a request more access than its preview promised.
class ChatMessage(Message):
    native_tools: Literal[True] | None = None


class RoomPost(Post):
    native_tools: Literal[True] | None = None


def error(message: str, code: int):
    return JSONResponse({"message": message}, status_code=code)


def create_app(
    paths: Paths,
    port: int = PORT,
    frontend: Path = FRONTEND,
    worker: Worker | None = None,
    *,
    defaults=False,
):
    runner = worker or Worker(paths)
    db = paths.database
    signin = BrowserLogin(paths, runner.connections.refresh)

    @asynccontextmanager
    async def lifespan(_app):
        paths.prepare()
        with FileLock(paths.root / "workbench.lock", timeout=0):
            init(db)
            if defaults:
                welcome.install(paths)
            room_folders.provision(paths)
            runner.start()
            try:
                yield
            finally:
                await run_in_threadpool(runner.close)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.signin = signin

    @app.middleware("http")
    async def local(request: Request, call_next):
        host = request.headers.get("host")
        headers = request.headers
        api = request.url.path.startswith("/api/")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return error("仅允许本机工作台访问。", 403)
        if api:
            if (
                headers.get("x-spur-client") != "v2"
                or headers.get("origin", f"http://{host}") != f"http://{host}"
                or headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none")
            ):
                return error("请从本机 V2 页面访问。", 403)
            if request.method != "GET":
                uploading = request.url.path in {"/api/materials", "/api/skill-import"}
                limit = materials.MAX_BYTES if uploading else 256 * 1024
                size = headers.get("content-length", "")
                if (
                    not size.isdigit()
                    or len(size) > 10
                    or int(size) > limit
                    or "transfer-encoding" in headers
                ):
                    return error("请求过大。每份材料最多 8 MiB，请检查内容。", 413)
        response = await call_next(request)
        response.headers.update(
            {
                "cache-control": "no-store",
                "x-content-type-options": "nosniff",
                "referrer-policy": "no-referrer",
                "content-security-policy": "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
                "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
            }
        )
        return response

    @app.exception_handler(Problem)
    async def problem(_req: Request, exc: Problem):
        return error(str(exc), exc.status)

    @app.exception_handler(RequestValidationError)
    async def bad_input(_req: Request, _exc: RequestValidationError):
        return error("请检查必填项、文字长度和可用的运行时设置。", 422)

    @app.get("/api/state")
    def overview():
        saved = service.overview(db)
        return {
            **saved,
            "role_templates": welcome.role_templates(saved["skills"]),
            "runtimes": runner.connections.snapshot(),
            "setup_required": defaults and not saved["members"],
        }

    @app.post("/api/setup")
    def setup():
        if not defaults:
            raise Problem("此工作台未启用首次配置。", 404)
        welcome.first_team(paths, runner.connections.snapshot())
        room_folders.provision(paths)
        return overview()

    @app.get("/api/inbox")
    def project_inbox(room: Id | None = None, limit: Positive = 5):
        return inbox.snapshot(db, room, limit)

    @app.post("/api/runtimes/{name}/check")
    def recheck(name: Runtime):
        if signin.provider == name:
            raise Problem("请先完成或取消登录。")
        runner.connections.refresh(name)
        return {"checking": True}

    # Packaged windows use the frame-checked private pipe. The optional local
    # website also requires the browser's explicit same-origin POST header.
    if defaults and not paths.desktop:

        @app.post("/api/runtimes/{name}/{action}")
        async def web_login(request: Request, name: Runtime, action: Literal["login", "cancel-login"]):
            if request.headers.get("origin") != f"http://{request.headers['host']}":
                raise Problem("请从本机工作台登录。", 403)
            if action == "cancel-login":
                if signin.provider == name:
                    signin.cancel()
                return True
            if runner.connections.snapshot()[name].get("state") not in ("login", "error", "no_models"):
                raise Problem("请先检查此服务的登录状态。")
            return await signin.start(name)

    @app.get("/api/research/{key}")
    def research_result(key: Id):
        with transaction(db, write=False) as conn:
            return research_tools.detail(conn, key)

    @app.get("/api/methods")
    def research_methods():
        return resources.methods()

    @app.post("/api/methods/{key}")
    def add_research_method(key: str):
        return skill_home.save_method(db, key)

    @app.post("/api/discovery")
    def lookup_literature(form: discovery.Lookup):
        return discovery.preview(form)

    @app.post("/api/zotero/search")
    def search_zotero(form: zotero.Search):
        return zotero.search(form)

    @app.post("/api/zotero/attachments")
    def zotero_attachments(form: zotero.Paper):
        return zotero.attachments(form)

    @app.post("/api/zotero/preview")
    def preview_zotero(form: zotero.Selection):
        return zotero.preview(form)

    @app.post("/api/zotero/import")
    def import_zotero(form: zotero.Import):
        return zotero.save(db, form)

    @app.post("/api/skill-import")
    def import_skills(form: skill_import.Request):
        return skill_import.submit(paths, form)

    @app.get("/api/skills/{key}/archive")
    def export_skill(key: Id):
        return Response(skill_import.export(db, key), media_type="application/zip")

    @app.post("/api/skills")
    def create_skill(form: Skill):
        return resources.create_skill(db, form)

    @app.get("/api/skills/{key}")
    def read_skill(key: Id):
        with transaction(db, write=False) as conn:
            return resources.skill_record(conn, key)

    @app.get("/api/skills/{key}/files/{index}")
    def skill_file(key: Id, index: int):
        from .skill_packages import preview

        with transaction(db, write=False) as conn:
            skill, files = resources.skill_snapshot(conn, key)
        if not 0 <= index < len(files):
            raise Problem("此技能版本没有该文件。", 404)
        item = skill["files"][index]
        return {**item, "text": preview(item["path"], files[item["path"]])}

    @app.post("/api/mcp/servers")
    def connect_server(form: mcp_servers.Server):
        return mcp_servers.register(paths, form)

    @app.post("/api/mcp/servers/{key}/check")
    def check_server(key: mcp_servers.ServerId):
        return mcp_servers.refresh(paths, key)

    @app.patch("/api/mcp/servers/{key}")
    def switch_server(key: mcp_servers.ServerId, form: mcp_servers.Switch):
        return mcp_servers.enable(paths, key, form.enabled)

    @app.post("/api/mcp/servers/{key}/remove")
    def forget_server(key: mcp_servers.ServerId):
        return mcp_servers.remove(paths, key)

    @app.post("/api/members")
    def create(form: Member):
        return service.save_member(db, form)

    @app.get("/api/members/{key}/activity")
    def activity(
        key: Id,
        view: Literal["overview", "history", "results", "memory"] = "overview",
        page: Positive = 1,
    ):
        return member_activity.snapshot(db, key, view, page)

    @app.get("/api/members/{key}/capabilities")
    def member_capabilities(key: Id, context: str = "{}"):
        try:
            form = capabilities.Request.model_validate_json(context)
        except ValidationError as error:
            raise Problem("请核对成员能力检查的范围和工作方式。", 422) from error
        return capabilities.inspect(paths, key, form, runner.connections.snapshot())

    @app.post("/api/members/{key}/impact")
    def member_impact(key: Id, form: EditMember):
        return edit_impact.apply(db, key, form, preview=True)

    @app.put("/api/members/{key}")
    def update(key: Id, form: EditMember, impact: str | None = None):
        return edit_impact.apply(db, key, form, token=impact)

    @app.post("/api/rooms")
    def create_room(form: Room):
        return room_folders.create(paths, form)

    @app.get("/api/rooms/{key}")
    def room_detail(key: Id):
        result = rooms.detail(db, key)
        if (folder := result["directory"]) and not paths.desktop and not folder["managed"]:
            result["directory"] = {"desktop_only": True}
        return result

    @app.get("/api/rooms/{key}/directory/{folder_id}/files")
    def directory_files(key: Id, folder_id: Id):
        return room_files.suggestions(paths, key, folder_id)

    @app.get("/api/rooms/{key}/changes")
    def file_history(key: Id, turn: Id | None = None):
        with transaction(db, write=False) as conn:
            folder = room_folders.binding(conn, key)
            if not folder or not (paths.desktop or folder["managed"]):
                return []
            return room_files.history(conn, key, turn)

    @app.get("/api/rooms/{key}/changes/{change}")
    def compare_files(key: Id, change: Id):
        return room_files.compare(paths, key, change)

    @app.post("/api/rooms/{key}/changes/{change}/restore")
    def restore_file(key: Id, change: Id, form: Revision):
        return room_files.restore(paths, key, change, form.revision)

    @app.post("/api/rooms/{key}/impact")
    def room_impact(key: Id, form: EditRoom):
        return edit_impact.apply(db, key, form, preview=True)

    @app.put("/api/rooms/{key}")
    def edit_room(key: Id, form: EditRoom, impact: str | None = None):
        return edit_impact.apply(db, key, form, token=impact)

    @app.put("/api/rooms/{key}/discussion-mode")
    def change_discussion_mode(key: Id, form: DiscussionMode):
        return rooms.set_discussion_mode(db, key, form)

    @app.post("/api/rooms/{key}/stage")
    def room_stage(key: Id, form: Stage):
        result = rooms.change_stage(db, key, form)
        runner.wake.set()
        return result

    @app.post("/api/memories/search")
    def memory_search(form: memory.Search):
        return memory.search(db, form)

    @app.post("/api/memories/review")
    def review_memory(form: drafts.Review):
        return drafts.review(db, form)

    @app.post("/api/memories")
    def memory_save(form: memory.Note):
        return memory.save(db, form)

    @app.get("/api/memories/{key}")
    def memory_history(key: Id, room_id: Id | None = None):
        return memory.history(db, key, room_id)

    @app.post("/api/rooms/{key}/questions")
    def save_question(key: Id, form: agenda.Question):
        return agenda.save(db, key, form)

    @app.post("/api/rooms/{key}/questions/{task}/topics")
    def add_topic(key: Id, task: Id, form: agenda.Topic):
        return agenda.add_topic(db, key, task, form)

    @app.get("/api/rooms/{key}/questions/{question}")
    def question_history(key: Id, question: Id):
        with transaction(db, write=False) as conn:
            return agenda.history(conn, key, question)

    @app.post("/api/rooms/{key}/posts", status_code=202)
    def post_room(key: Id, form: RoomPost):
        result = rooms.send(db, key, form)
        runner.wake.set()
        return result

    @app.post("/api/rooms/{key}/posts/{ref}/supervision")
    def set_supervision(key: Id, ref: Id, form: FollowUpPolicy):
        result = supervision.configure(db, key, ref, form)
        runner.wake.set()
        return result

    @app.post("/api/rooms/{key}/posts/{ref}/stop")
    def stop_room_work(key: Id, ref: Id, form: StopWork):
        result = rooms.stop_commission(db, key, ref, form.revision, form.instruction)
        runner.wake.set()
        return result

    @app.get("/api/rooms/{key}/posts/{ref}/continuation")
    def preview_continuation(key: Id, ref: Id, recipient: Id, revision: int, team: bool):
        return rooms.preview_continuation(db, key, ref, recipient, revision, team)

    @app.post("/api/rooms/{key}/posts/{ref}/revise", status_code=202)
    def revise_goal(key: Id, ref: Id, form: ReviseGoal):
        result = goals.revise(db, key, ref, form)
        runner.wake.set()
        return result

    @app.post("/api/rooms/{key}/posts/{ref}/claim-review", status_code=202)
    def review_claim(key: Id, ref: Id, form: claim_review.Request):
        result = claim_review.request(db, key, ref, form)
        runner.wake.set()
        return result

    @app.post("/api/chats")
    def create_chat(form: Chat):
        return service.create_chat(db, form)

    @app.get("/api/chats/{key}")
    def conversation(key: Id):
        return service.conversation(db, key)

    @app.patch("/api/chats/{key}")
    def rename(key: Id, form: Title):
        return service.rename_chat(db, key, form.title)

    @app.put("/api/chats/{key}/access")
    def access(key: Id, form: Access):
        return service.set_access(db, key, form)

    @app.post("/api/chats/{key}/reset")
    def reset(key: Id, form: Revision):
        return service.reset_session(db, key, form.revision)

    @app.post("/api/chats/{key}/messages", status_code=202)
    def post(key: Id, form: ChatMessage):
        reply = service.send(db, key, form)
        runner.wake.set()
        return reply

    @app.post("/api/turns/{key}/{verb}")
    def change(key: Id, verb: Literal["retry", "stop", "close", "check"]):
        reply = reconcile(paths, key) if verb == "check" else service.action(db, key, verb)
        runner.wake.set()
        return reply

    @app.post("/api/materials")
    async def upload(request: Request):
        name = unquote(request.headers.get("x-spur-filename", ""))
        return await run_in_threadpool(materials.upload, db, name, await request.body())

    @app.get("/api/materials/{key}")
    def preview(key: Id):
        with transaction(db, write=False) as conn:
            record = materials.original(conn, key)
            return {"text": record["extracted"], "sha256": record["sha256"]}

    @app.get("/api/artifacts/{key}/preview")
    def preview_document(key: Id):
        with transaction(db, write=False) as conn:
            record = one(conn, "SELECT data,name,sha256 FROM artifacts WHERE id=?", (key,))
        if materials.digest(record["data"]) != record["sha256"]:
            raise Problem("文件版本不符，已停止预览。")
        text = materials.document_text(Path(record["name"]).suffix.lower(), record["data"])
        return {"text": text, "sha256": record["sha256"]}

    @app.get("/api/{kind}/{key}/file")
    def file(kind: Literal["materials", "artifacts"], key: Id):
        with transaction(db, write=False) as conn:
            record = one(conn, f"SELECT data,name,sha256 FROM {kind} WHERE id=?", (key,))
            if materials.digest(record["data"]) != record["sha256"]:
                raise Problem("文件版本不符，已停止下载。")
            safe = quote(Path(record["name"]).name, safe="")
            return Response(
                record["data"],
                media_type="application/octet-stream",
                headers={"Content-Disposition": f"attachment; filename*=UTF-8''{safe}"},
            )

    if (frontend / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=frontend / "assets"))

    @app.get("/")
    def index():
        if not (frontend / "index.html").is_file():
            return error("尚未构建界面，请重新运行 V2 启动脚本。", 503)
        return FileResponse(frontend / "index.html")

    return app
