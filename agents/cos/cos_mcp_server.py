import os
import sys

_DIR = os.path.dirname(os.path.abspath(__file__))
_CORE = os.path.join(os.path.dirname(os.path.dirname(_DIR)), "core")
for _p in (_DIR, _CORE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from mcp.server.fastmcp import FastMCP
from cos_computer import compute_cos
from log_service import get_logger
import registry_client

BASE = _DIR

log = get_logger("cos_mcp_server")

MCP_CARD = {
    "name": "gmp-cos-mcp",
    "type": "mcp",
    "description": "Computes cosine values via MCP stdio transport",
    "transport": "stdio",
    "command": "uv",
    "args": ["run", "--python", "3.12", "--with", "mcp", "--with", "httpx", "python3", f"{BASE}/cos_mcp_server.py"],
    "cwd": BASE,
    "tools": ["compute_cos_tool"],
}

def get_card() -> dict:
    return MCP_CARD


mcp = FastMCP("gmp-cos-server")


@mcp.tool()
def compute_cos_tool(values: list[float]) -> list[float]:
    """Compute the cosine of each value in the input sequence (values in radians)."""
    log.info("compute_cos_tool called  n=%d  first=%.4f  last=%.4f",
             len(values), values[0] if values else 0, values[-1] if values else 0)
    result = compute_cos(values)
    log.info("compute_cos_tool returning  n=%d", len(result))
    return result


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--card":
        import json
        print(json.dumps(get_card(), indent=2))
    else:
        # No ASGI lifespan here — __main__ before mcp.run() is the stdio startup equivalent.
        log.info("cos_mcp_server starting")
        try:
            registry_client.register_sync(MCP_CARD)
            log.info("Registered with registry")
        except Exception:
            log.warning("Could not reach registry — continuing unregistered")
        mcp.run()
