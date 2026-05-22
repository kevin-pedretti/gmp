import json
import sys
from pathlib import Path

_DIR = Path(__file__).parent
_ROOT = _DIR.parent
_CORE = _ROOT / "core"

for _p in (str(_DIR), str(_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from log_service import get_logger

log = get_logger("ui_service")
REGISTRY_URL = "http://localhost:8001"

app = FastAPI()


@app.get("/", response_class=HTMLResponse)
async def index():
    return (_DIR / "index.html").read_text()


# ── Registry proxy (keeps CORS out of registry_service) ───────────────────────

@app.get("/registry/{path:path}")
async def registry_get(path: str):
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{REGISTRY_URL}/{path}", timeout=5)
    return JSONResponse(resp.json(), status_code=resp.status_code)


@app.post("/registry/{path:path}")
async def registry_post(path: str, request: Request):
    body = await request.json()
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{REGISTRY_URL}/{path}", json=body, timeout=5)
    return JSONResponse(resp.json(), status_code=resp.status_code)


# ── Workflow save: write JSON to workflows/ and register ──────────────────────

@app.post("/save-workflow")
async def save_workflow(request: Request):
    wf = await request.json()
    name = wf.get("name", "").strip()
    if not name:
        return JSONResponse({"detail": "Workflow must have a name"}, status_code=422)

    path = _ROOT / "workflows" / f"{name}.json"
    with open(path, "w") as f:
        json.dump(wf, f, indent=2)
    log.info("Saved workflow  name=%s  path=%s", name, path)

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(f"{REGISTRY_URL}/register", json=wf, timeout=5)
            resp.raise_for_status()
        log.info("Registered workflow  name=%s", name)
    except Exception as e:
        log.warning("Could not register  name=%s  error=%s", name, e)
        return JSONResponse({"saved": str(path.relative_to(_ROOT)), "registered": False, "error": str(e)})

    return {"saved": str(path.relative_to(_ROOT)), "registered": True}


if __name__ == "__main__":
    log.info("ui_service starting on port 8005")
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8005)
