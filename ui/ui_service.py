import asyncio
import json
import sys
import uuid
from pathlib import Path

_DIR = Path(__file__).parent
_ROOT = _DIR.parent
_CORE = _ROOT / "core"

for _p in (str(_DIR), str(_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from log_service import get_logger

log = get_logger("ui_service")
REGISTRY_URL = "http://localhost:8001"

app = FastAPI()

# ── In-memory run state ────────────────────────────────────────────────────────
_runs: dict[str, dict] = {}  # run_id → {status, workflow_name, artifacts, error}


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


# ── Workflow run ───────────────────────────────────────────────────────────────

async def _execute_workflow(run_id: str, name: str) -> None:
    from workflow import Workflow, run_workflow
    try:
        wf_path = _ROOT / "workflows" / f"{name}.json"
        with open(wf_path) as f:
            wf = Workflow.from_dict(json.load(f))
        out_dir = _ROOT / "output" / name
        out_dir.mkdir(parents=True, exist_ok=True)
        context = await run_workflow(wf, save_dir=str(out_dir))
        artifacts = []
        artifact = context.get("artifact")
        if artifact:
            try:
                artifacts.append(str(Path(artifact).relative_to(_ROOT)))
            except ValueError:
                pass
        _runs[run_id].update({"status": "complete", "artifacts": artifacts})
        log.info("Run complete  run_id=%s  name=%s  artifacts=%s", run_id, name, artifacts)
    except Exception as e:
        _runs[run_id].update({"status": "error", "error": str(e)})
        log.error("Run failed  run_id=%s  name=%s  error=%s", run_id, name, e)


@app.post("/run-workflow/{name}")
async def run_workflow_endpoint(name: str):
    wf_path = _ROOT / "workflows" / f"{name}.json"
    if not wf_path.exists():
        return JSONResponse({"detail": f"Workflow '{name}' not found"}, status_code=404)
    run_id = str(uuid.uuid4())
    _runs[run_id] = {"status": "running", "workflow_name": name, "artifacts": [], "error": None}
    asyncio.create_task(_execute_workflow(run_id, name))
    log.info("Run started  run_id=%s  name=%s", run_id, name)
    return {"run_id": run_id}


@app.get("/run-status/{run_id}")
async def run_status(run_id: str):
    run = _runs.get(run_id)
    if not run:
        return JSONResponse({"detail": "Run not found"}, status_code=404)
    return run


# ── Output file serving ────────────────────────────────────────────────────────

@app.get("/output/{path:path}")
async def serve_output(path: str):
    file_path = (_ROOT / "output" / path).resolve()
    output_root = (_ROOT / "output").resolve()
    if not str(file_path).startswith(str(output_root)):
        return JSONResponse({"detail": "Access denied"}, status_code=403)
    if not file_path.exists() or not file_path.is_file():
        return JSONResponse({"detail": "File not found"}, status_code=404)
    return FileResponse(str(file_path))


if __name__ == "__main__":
    log.info("ui_service starting on port 8005")
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8005)
