import json
import os
import sys
import uuid
from contextlib import asynccontextmanager
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

_DIR = os.path.dirname(os.path.abspath(__file__))
_CORE = os.path.join(os.path.dirname(os.path.dirname(_DIR)), "core")
for _p in (_DIR, _CORE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from log_service import get_logger
import registry_client

log = get_logger("cos_agent")

_mcp_spec: dict = {}

AGENT_CARD = {
    "name": "gmp-cos-agent",
    "type": "agent",
    "description": "Computes cosine values via MCP for a list of input values in radians",
    "url": "http://localhost:8003",
    "version": "1.0.0",
    "capabilities": {"streaming": False},
    "skills": [
        {
            "id": "compute_cos",
            "name": "Compute Cos",
            "description": "Returns cos(x) for each value in the provided list",
        }
    ],
}


async def _compute_via_mcp(values: list[float]) -> list[float]:
    server_params = StdioServerParameters(
        command=_mcp_spec["command"],
        args=_mcp_spec["args"],
        cwd=_mcp_spec["cwd"],
    )
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            log.info("MCP session established")
            log.info("MCP tool call → compute_cos_tool  n=%d", len(values))
            result = await session.call_tool("compute_cos_tool", {"values": values})
            raw = result.content[0].text
            cosines = json.loads(raw) if raw.startswith("[") else [float(c.text) for c in result.content]
            log.info("MCP result received  n=%d", len(cosines))
    return cosines


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await registry_client.register(AGENT_CARD)
        log.info("Registered with registry")
    except Exception:
        log.warning("Could not reach registry — continuing unregistered")
    try:
        _mcp_spec.update(await registry_client.discover_mcp_server("gmp-cos-mcp"))
        log.info("Discovered MCP server  name=%s", _mcp_spec["name"])
    except Exception:
        log.warning("Could not discover MCP server from registry")
    yield


app = FastAPI(lifespan=lifespan)


@app.get("/.well-known/agent.json")
async def agent_card():
    return JSONResponse(AGENT_CARD)


@app.post("/")
async def handle(request: Request):
    body = await request.json()
    rpc_id = body.get("id", str(uuid.uuid4()))
    method = body.get("method")

    if method != "message/send":
        return JSONResponse(
            {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": "Method not found"}},
            status_code=400,
        )

    parts = body.get("params", {}).get("message", {}).get("parts", [])
    data = next((p["data"] for p in parts if p.get("kind") == "data"), {})
    values = list(data.get("values", []))

    log.info("Request received  n=%d", len(values))

    try:
        outputs = await _compute_via_mcp(values)
        inputs = values
    except Exception:
        log.exception("MCP call failed")
        return JSONResponse(
            {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32603, "message": "MCP call failed"}},
            status_code=500,
        )

    log.info("Computation complete  n=%d", len(inputs))
    return JSONResponse({
        "jsonrpc": "2.0",
        "id": rpc_id,
        "result": {"inputs": inputs, "outputs": outputs},
    })


if __name__ == "__main__":
    log.info("cos_agent starting on port 8003")
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8003)
