"""Same-origin hosted frontend for the public demo."""

from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles

from app.config import ROOT
from app.main import app

web = ROOT / "web"

if web.is_dir():
    app.mount("/assets", StaticFiles(directory=web / "assets"), name="web-assets")

@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    if path == "api" or path.startswith("api/") or not (web / "index.html").is_file():
        return Response(status_code=404)
    return FileResponse(web / "index.html")
