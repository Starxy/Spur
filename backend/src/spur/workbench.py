"""Local UI for the dedicated, single-user synthetic R17 database only."""

import secrets
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from spur.main import create_app
from spur.projects.development import Identity, development_only
from spur.research.api import router as research_router
from spur.validation import ID


def create_workbench(url: str, port: int, dist: Path):
    development_only()
    host = f"127.0.0.1:{port}"
    token = secrets.token_urlsafe(32)
    app = create_app(url, {token: Identity("student")})

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if (
            not request.client or request.client.host != "127.0.0.1"
            or request.headers.getlist("host") != [host]
        ):
            return Response(status_code=403)
        studies = request.headers.getlist("x-spur-study")
        if len(studies) > 1 or (studies and not ID.fullmatch(studies[0])):
            return Response(status_code=422)
        request.state.study = studies[0] if studies else "R17"
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'; style-src 'self' 'unsafe-inline'"
        )
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/_local/session", include_in_schema=False)
    def session(request: Request):
        # Local processes are trusted in this demo. Do not mount on the normal API.
        if (
            request.headers.getlist("origin") != ["http://" + host]
            or request.headers.get("sec-fetch-site") != "same-origin"
            or request.headers.get("x-spur-workbench") != "R17"
        ):
            return Response(status_code=403)
        return JSONResponse({"bearer": token})

    app.include_router(research_router)
    app.mount("/", StaticFiles(directory=dist, html=True), name="workbench")
    return app
