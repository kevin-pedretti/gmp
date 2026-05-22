import os
import sys
import uuid
from contextlib import asynccontextmanager
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

_DIR = os.path.dirname(os.path.abspath(__file__))
_CORE = os.path.join(os.path.dirname(os.path.dirname(_DIR)), "core")
for _p in (_DIR, _CORE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from log_service import get_logger
import registry_client

_ROOT = os.path.dirname(os.path.dirname(_DIR))
BASE = os.path.join(_ROOT, "output", "viz")
os.makedirs(BASE, exist_ok=True)

log = get_logger("viz_agent")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await registry_client.register(AGENT_CARD)
        log.info("Registered with registry")
    except Exception:
        log.warning("Could not reach registry — continuing unregistered")
    yield


app = FastAPI(lifespan=lifespan)

AGENT_CARD = {
    "name": "gmp-viz-agent",
    "type": "agent",
    "description": "Visualizes computation results using matplotlib",
    "url": "http://localhost:8000",
    "version": "1.0.0",
    "capabilities": {"streaming": False},
    "skills": [
        {
            "id": "plot_sin",
            "name": "Plot Sin",
            "description": "Plots sin input/output pairs and saves to sin_plot.png",
        }
    ],
}

def plot(inputs: list[float], outputs: list[float], filename: str = "sin_plot.png", label: str = "sin(x)") -> str:
    output_path = f"{BASE}/{filename}"
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(inputs, outputs, marker="o", linewidth=2, color="#1f77b4", label=label)
    ax.axhline(0, color="gray", linewidth=0.8, linestyle="--")
    ax.set_xlabel("Input (radians)")
    ax.set_ylabel(label)
    ax.set_title(f"gmp · {label} Computation Results")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(output_path, dpi=150)
    plt.close(fig)
    return output_path


@app.get("/.well-known/agent.json")
async def agent_card():
    return JSONResponse(AGENT_CARD)


@app.post("/")
async def handle(request: Request):
    body = await request.json()
    rpc_id = body.get("id", str(uuid.uuid4()))
    method = body.get("method")
    msg_id = body.get("params", {}).get("message", {}).get("messageId", "?")

    log.info("Request received  method=%s  messageId=%s", method, msg_id)

    if method != "message/send":
        log.warning("Unknown method: %s", method)
        return JSONResponse(
            {"jsonrpc": "2.0", "id": rpc_id,
             "error": {"code": -32601, "message": "Method not found"}},
            status_code=400,
        )

    parts = body.get("params", {}).get("message", {}).get("parts", [])
    data = next((p["data"] for p in parts if p.get("kind") == "data"), None)

    if data is None or "inputs" not in data or "outputs" not in data:
        log.error("Missing data part  rpc_id=%s", rpc_id)
        return JSONResponse(
            {"jsonrpc": "2.0", "id": rpc_id,
             "error": {"code": -32602, "message": "Missing data part with inputs/outputs"}},
            status_code=422,
        )

    n = len(data["inputs"])
    filename = data.get("filename", "sin_plot.png")
    label = data.get("label", "sin(x)")
    log.info("Plotting  n=%d points  filename=%s  label=%s", n, filename, label)
    path = plot(data["inputs"], data["outputs"], filename, label)
    log.info("Plot saved  path=%s", path)
    print(f"[viz_agent] Plotted {n} points → {path}")

    return JSONResponse({
        "jsonrpc": "2.0",
        "id": rpc_id,
        "result": {"status": "completed", "artifact": path},
    })


if __name__ == "__main__":
    log.info("viz_agent starting on port 8000")
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
