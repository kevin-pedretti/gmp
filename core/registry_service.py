import glob
import json
import os
import sys

_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_DIR)
_DATA_DIR = os.path.join(_ROOT, "data")
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from log_service import get_logger

log = get_logger("registry_service")

_registry: dict[str, dict] = {}


# ── Startup: load dataset cards from data/*/card.json ────────────────────────

def _load_datasets() -> None:
    for path in sorted(glob.glob(os.path.join(_DATA_DIR, "*/card.json"))):
        with open(path) as f:
            card = json.load(f)
        name = card.get("name")
        if name:
            _registry[name] = card
            log.info("Loaded dataset  name=%s  file=%s",
                     name, os.path.relpath(path, _ROOT))


@asynccontextmanager
async def lifespan(app: FastAPI):
    _load_datasets()
    yield


app = FastAPI(lifespan=lifespan)


# ── Type predicates — add one here when a new type is introduced ─────────────

def _is_agent(card: dict) -> bool:
    return card.get("type") == "agent"


def _is_mcp_server(card: dict) -> bool:
    return card.get("type") == "mcp"


def _is_workflow(card: dict) -> bool:
    return card.get("type") == "workflow"


def _is_dataset(card: dict) -> bool:
    return card.get("type") == "dataset"


# ── Filtered views ────────────────────────────────────────────────────────────

def _agents() -> list[dict]:
    return [c for c in _registry.values() if _is_agent(c)]


def _mcp_servers() -> list[dict]:
    return [c for c in _registry.values() if _is_mcp_server(c)]


def _workflows() -> list[dict]:
    return [c for c in _registry.values() if _is_workflow(c)]


def _datasets() -> list[dict]:
    return [c for c in _registry.values() if _is_dataset(c)]


# ── Registration (type-agnostic) ──────────────────────────────────────────────

@app.post("/register", status_code=201)
async def register(card: dict):
    name = card.get("name")
    if not name:
        raise HTTPException(status_code=422, detail="Card must include 'name'")
    _registry[name] = card
    log.info("Registered  name=%s  type=%s", name, card.get("type"))
    return {"registered": name}


# ── Agent endpoints ───────────────────────────────────────────────────────────

@app.get("/agents")
async def list_agents():
    agents = _agents()
    log.info("List agents  count=%d", len(agents))
    return agents


@app.get("/agents/{name}")
async def get_agent(name: str):
    card = _registry.get(name)
    if card is None or not _is_agent(card):
        log.warning("Agent not found  name=%s", name)
        raise HTTPException(status_code=404, detail=f"Agent '{name}' not found")
    log.info("Lookup agent  name=%s", name)
    return card


@app.delete("/agents/{name}", status_code=204)
async def deregister_agent(name: str):
    card = _registry.get(name)
    if card is None or not _is_agent(card):
        raise HTTPException(status_code=404, detail=f"Agent '{name}' not found")
    del _registry[name]
    log.info("Deregistered agent  name=%s", name)


# ── MCP server endpoints ──────────────────────────────────────────────────────

@app.get("/mcp-servers")
async def list_mcp_servers():
    servers = _mcp_servers()
    log.info("List mcp-servers  count=%d", len(servers))
    return servers


@app.get("/mcp-servers/{name}")
async def get_mcp_server(name: str):
    card = _registry.get(name)
    if card is None or not _is_mcp_server(card):
        log.warning("MCP server not found  name=%s", name)
        raise HTTPException(status_code=404, detail=f"MCP server '{name}' not found")
    log.info("Lookup mcp-server  name=%s", name)
    return card


@app.delete("/mcp-servers/{name}", status_code=204)
async def deregister_mcp_server(name: str):
    card = _registry.get(name)
    if card is None or not _is_mcp_server(card):
        raise HTTPException(status_code=404, detail=f"MCP server '{name}' not found")
    del _registry[name]
    log.info("Deregistered mcp-server  name=%s", name)


# ── Workflow endpoints ────────────────────────────────────────────────────────

@app.get("/workflows")
async def list_workflows():
    wfs = _workflows()
    log.info("List workflows  count=%d", len(wfs))
    return wfs


@app.get("/workflows/{name}")
async def get_workflow(name: str):
    card = _registry.get(name)
    if card is None or not _is_workflow(card):
        log.warning("Workflow not found  name=%s", name)
        raise HTTPException(status_code=404, detail=f"Workflow '{name}' not found")
    log.info("Lookup workflow  name=%s", name)
    return card


@app.delete("/workflows/{name}", status_code=204)
async def deregister_workflow(name: str):
    card = _registry.get(name)
    if card is None or not _is_workflow(card):
        raise HTTPException(status_code=404, detail=f"Workflow '{name}' not found")
    del _registry[name]
    log.info("Deregistered workflow  name=%s", name)


# ── Dataset endpoints ─────────────────────────────────────────────────────────

@app.get("/datasets")
async def list_datasets():
    ds = _datasets()
    log.info("List datasets  count=%d", len(ds))
    return ds


@app.get("/datasets/{name}")
async def get_dataset(name: str):
    card = _registry.get(name)
    if card is None or not _is_dataset(card):
        log.warning("Dataset not found  name=%s", name)
        raise HTTPException(status_code=404, detail=f"Dataset '{name}' not found")
    log.info("Lookup dataset  name=%s", name)
    return card


@app.delete("/datasets/{name}", status_code=204)
async def deregister_dataset(name: str):
    card = _registry.get(name)
    if card is None or not _is_dataset(card):
        raise HTTPException(status_code=404, detail=f"Dataset '{name}' not found")
    del _registry[name]
    log.info("Deregistered dataset  name=%s", name)


if __name__ == "__main__":
    log.info("registry_service starting on port 8001")
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
