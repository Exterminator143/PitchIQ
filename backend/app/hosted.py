"""Same-origin hosted frontend with a password-protected demo API."""

import base64
from hmac import compare_digest
import os

from fastapi import Request
from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles

from app.config import ROOT
from app.main import app

app.state.uploads_only = True
web = ROOT / "web"

@app.middleware("http")
async def require_demo_password(request: Request, call_next):
    if request.url.path == "/api/health":
        return await call_next(request)
    password = os.environ.get("PITCHIQ_DEMO_PASSWORD")
    if not password:
        return Response("Set PITCHIQ_DEMO_PASSWORD to open the hosted demo.", status_code=503)
    try:
        scheme, token = request.headers.get("Authorization", "").split(" ", 1)
        supplied = base64.b64decode(token, validate=True)
        expected = ("demo:" + password).encode()
        if scheme.lower() == "basic" and compare_digest(supplied, expected):
            return await call_next(request)
    except ValueError:
        pass
    return Response("Demo credentials required.", status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="PitchIQ Demo"'})

if web.is_dir():
    app.mount("/assets", StaticFiles(directory=web / "assets"), name="web-assets")

@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    if path == "api" or path.startswith("api/") or not (web / "index.html").is_file():
        return Response(status_code=404)
    return FileResponse(web / "index.html")

