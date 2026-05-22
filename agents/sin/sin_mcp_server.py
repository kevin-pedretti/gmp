import os
import sys

_DIR = os.path.dirname(os.path.abspath(__file__))
_CORE = os.path.join(os.path.dirname(os.path.dirname(_DIR)), "core")
for _p in (_DIR, _CORE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from mcp.server.fastmcp import FastMCP
from sin_computer import compute_sin
from log_service import get_logger
import registry_client

BASE = _DIR

log = get_logger("sin_mcp_server")

MCP_CARD = {
    "name": "gmp-sin-mcp",
    "type": "mcp",
    "description": "Computes sine values via MCP stdio transport",
    "transport": "stdio",
    "command": "uv",
    "args": ["run", "--python", "3.12", "--with", "mcp", "--with", "httpx", "python3", f"{BASE}/sin_mcp_server.py"],
    "cwd": BASE,
    "tools": ["compute_sin_tool"],
}

def get_card() -> dict:
    return MCP_CARD


mcp = FastMCP("gmp-sin-server")


@mcp.tool()
def compute_sin_tool(values: list[float]) -> list[float]:
    """Compute the sine of each value in the input sequence (values in radians)."""
    log.info("compute_sin_tool called  n=%d  first=%.4f  last=%.4f",
             len(values), values[0] if values else 0, values[-1] if values else 0)
    result = compute_sin(values)
    log.info("compute_sin_tool returning  n=%d", len(result))
    return result


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--card":
        import json
        print(json.dumps(get_card(), indent=2))
    else:
        # No ASGI lifespan here — __main__ before mcp.run() is the stdio startup equivalent.
        log.info("sin_mcp_server starting")
        try:
            registry_client.register_sync(MCP_CARD)
            log.info("Registered with registry")
        except Exception:
            log.warning("Could not reach registry — continuing unregistered")
        mcp.run()
