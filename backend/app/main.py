import base64
import logging
import os
from contextlib import asynccontextmanager
from hmac import compare_digest

import duckdb
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from app.agent.gemini_client import configured
from app.config import MAX_UPLOAD, ORIGIN
from app.default_datasets import initialization
from app.limits import AnalyticsRateLimit
from app.routes import analyst, analytics, approvals, capabilities, datasets, heatmaps, intelligence, match_lab, reports, scouting, tactics

class RequestLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        max_body = {
            "/api/datasets/upload": MAX_UPLOAD + 65536,
            "/api/datasets/upload/football-data": MAX_UPLOAD + 65536,
            "/api/export/csv": 2_200_000,
        }.get(scope["path"], 65536)
        body = bytearray()
        more = True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > max_body:
                response = JSONResponse({"detail": "Request exceeds the size limit."}, status_code=413)
                return await response(scope, receive, send)
            body.extend(chunk)
            more = message.get("more_body", False)
        delivered = False
        async def bounded_receive():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}
        return await self.app(scope, bounded_receive, send)

@asynccontextmanager
async def lifespan(app):
    if app.state.private_seed_mode:
        initialization.start(private_only=True)
    elif not app.state.uploads_only and os.getenv("PITCHIQ_INITIALIZE_DATASETS") == "1":
        initialization.start()
    try:
        yield
    finally:
        initialization.stop.set()


app = FastAPI(title="PitchIQ", debug=False, lifespan=lifespan)
app.state.private_seed_mode = os.getenv("PITCHIQ_DEFAULT_DATASETS") == "private-five"
app.state.uploads_only = not app.state.private_seed_mode and os.getenv("PITCHIQ_UPLOADS_ONLY") == "1"
app.add_middleware(RequestLimit)
app.add_middleware(AnalyticsRateLimit)
app.add_middleware(CORSMiddleware, allow_origins=[ORIGIN], allow_methods=["GET", "POST"],
                   allow_headers=["Content-Type"], expose_headers=["Retry-After"])
for module in (datasets, analytics, analyst, intelligence, match_lab, reports, scouting, tactics, heatmaps, capabilities, approvals):
    app.include_router(module.router)

@app.middleware("http")
async def protect_private_seed_catalog(request: Request, call_next):
    if not app.state.private_seed_mode or request.url.path == "/api/health":
        return await call_next(request)
    password = os.getenv("PITCHIQ_DEMO_PASSWORD")
    if not password:
        return Response("Private dataset mode requires a demo password.", status_code=503)
    try:
        scheme, token = request.headers.get("Authorization", "").split(" ", 1)
        supplied = base64.b64decode(token, validate=True)
        if scheme.lower() == "basic" and compare_digest(supplied, ("demo:" + password).encode()):
            return await call_next(request)
    except ValueError:
        pass
    return Response("Demo credentials required.", status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="PitchIQ Demo"'})


@app.get("/api/health")
def health():
    return {"status": "ok", "gemini_configured": configured(), "read_only": True,
            "uploads_only": app.state.uploads_only}

@app.exception_handler(duckdb.Error)
async def database_error(_: Request, exc: duckdb.Error):
    logging.getLogger("pitchiq").warning("Database request failed (%s)", type(exc).__name__)
    return JSONResponse({"detail": "The selected dataset could not be read."}, status_code=503)
