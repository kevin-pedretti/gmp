#!/usr/bin/env python3
"""
lifecycle.py — initialize and shut down all gmp services.

Usage:
    uv run --python 3.12 --with httpx python3 core/lifecycle.py start
    uv run --python 3.12 --with httpx python3 core/lifecycle.py stop
    uv run --python 3.12 --with httpx python3 core/lifecycle.py status
"""

import argparse
import datetime
import json
import os
import signal
import subprocess
import sys
import time

_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_DIR)
_DATA = os.path.join(_ROOT, "data")
os.makedirs(_DATA, exist_ok=True)

if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from log_service import get_logger

log = get_logger("lifecycle", console=True)

PID_FILE      = os.path.join(_DATA, "pids.json")
SNAPSHOT_FILE = os.path.join(_DATA, "registry_snapshot.json")
REGISTRY_URL  = "http://localhost:8001"

_HEALTH_TIMEOUT  = 30   # seconds before giving up on a service
_HEALTH_INTERVAL = 0.5  # seconds between health-check retries

# Startup order matters (registry → MCP servers → HTTP agents → UI).
# Shutdown runs this list in reverse, skipping MCP servers (they are ephemeral).
#
# health="http"      — poll <host>:<port><health_path> until HTTP < 500,
#                      then resolve actual PID via lsof
# health="registry"  — run briefly with stdin=DEVNULL so the server registers
#                      its spawn spec and exits; poll registry until card appears
SERVICES = [
    {
        "name":        "registry_service",
        "script":      "core/registry_service.py",
        "deps":        ["fastapi", "uvicorn"],
        "port":        8001,
        "health":      "http",
        "health_path": "/agents",
    },
    # MCP servers register their spawn spec then exit (stdin=DEVNULL → EOF).
    # Agents spawn fresh instances per request using the card from the registry.
    {
        "name":          "sin_mcp_server",
        "script":        "agents/sin/sin_mcp_server.py",
        "deps":          ["mcp", "httpx"],
        "port":          None,
        "health":        "registry",
        "registry_name": "gmp-sin-mcp",
        "registry_type": "mcp-servers",
    },
    {
        "name":          "cos_mcp_server",
        "script":        "agents/cos/cos_mcp_server.py",
        "deps":          ["mcp", "httpx"],
        "port":          None,
        "health":        "registry",
        "registry_name": "gmp-cos-mcp",
        "registry_type": "mcp-servers",
    },
    {
        "name":        "sin_agent",
        "script":      "agents/sin/sin_agent.py",
        "deps":        ["fastapi", "uvicorn", "mcp", "httpx"],
        "port":        8002,
        "health":      "http",
        "health_path": "/.well-known/agent.json",
    },
    {
        "name":        "cos_agent",
        "script":      "agents/cos/cos_agent.py",
        "deps":        ["fastapi", "uvicorn", "mcp", "httpx"],
        "port":        8003,
        "health":      "http",
        "health_path": "/.well-known/agent.json",
    },
    {
        "name":        "viz_agent",
        "script":      "agents/viz/viz_agent.py",
        "deps":        ["fastapi", "uvicorn", "matplotlib", "httpx"],
        "port":        8000,
        "health":      "http",
        "health_path": "/.well-known/agent.json",
    },
    {
        "name":        "relwork_agent",
        "script":      "agents/relwork/relwork_agent.py",
        "deps":        ["fastapi", "uvicorn", "httpx", "pypdf", "anthropic"],
        "port":        8004,
        "health":      "http",
        "health_path": "/.well-known/agent.json",
    },
    {
        "name":        "hypothesis_agent",
        "script":      "agents/hypothesis/hypothesis_agent.py",
        "deps":        ["fastapi", "uvicorn", "httpx", "pypdf", "anthropic"],
        "port":        8006,
        "health":      "http",
        "health_path": "/.well-known/agent.json",
    },
    {
        "name":        "novelty_agent",
        "script":      "agents/novelty/novelty_agent.py",
        "deps":        ["fastapi", "uvicorn", "httpx", "pypdf", "anthropic"],
        "port":        8007,
        "health":      "http",
        "health_path": "/.well-known/agent.json",
    },
    {
        "name":        "ui_service",
        "script":      "ui/ui_service.py",
        "deps":        ["fastapi", "uvicorn", "httpx"],
        "port":        8005,
        "health":      "http",
        "health_path": "/",
    },
]


# ── Helpers ────────────────────────────────────────────────────────────────────

def _uv_cmd(script: str, deps: list[str]) -> list[str]:
    cmd = ["uv", "run", "--python", "3.12"]
    for dep in deps:
        cmd += ["--with", dep]
    cmd += ["python3", os.path.join(_ROOT, script)]
    return cmd


def _load_pids() -> dict[str, int]:
    if not os.path.exists(PID_FILE):
        return {}
    with open(PID_FILE) as f:
        return json.load(f)


def _save_pids(pids: dict[str, int]) -> None:
    with open(PID_FILE, "w") as f:
        json.dump(pids, f, indent=2)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def _port_pid(port: int) -> int | None:
    """Return the PID of the process listening on a TCP port, or None."""
    try:
        r = subprocess.run(
            ["lsof", "-ti", f"tcp:{port}"],
            capture_output=True, text=True, timeout=5,
        )
        for line in r.stdout.strip().splitlines():
            if line.strip().isdigit():
                return int(line.strip())
    except Exception:
        pass
    return None


def _wait_http_healthy(port: int, health_path: str) -> bool:
    import httpx
    url = f"http://localhost:{port}{health_path}"
    deadline = time.monotonic() + _HEALTH_TIMEOUT
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=2).status_code < 500:
                return True
        except Exception:
            pass
        time.sleep(_HEALTH_INTERVAL)
    return False


def _wait_registry_card(registry_type: str, registry_name: str) -> bool:
    import httpx
    url = f"{REGISTRY_URL}/{registry_type}/{registry_name}"
    deadline = time.monotonic() + _HEALTH_TIMEOUT
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(_HEALTH_INTERVAL)
    return False


def _snapshot_registry() -> dict:
    import httpx
    snapshot: dict = {
        "timestamp": datetime.datetime.utcnow().isoformat() + "Z",
        "services":  {},
    }
    for resource in ("agents", "mcp-servers", "workflows", "datasets"):
        try:
            r = httpx.get(f"{REGISTRY_URL}/{resource}", timeout=5)
            r.raise_for_status()
            snapshot["services"][resource] = r.json()
        except Exception as exc:
            log.warning("Could not snapshot /%s: %s", resource, exc)
            snapshot["services"][resource] = []
    return snapshot


# ── Commands ──────────────────────────────────────────────────────────────────

def cmd_start() -> None:
    pids = _load_pids()

    for svc in SERVICES:
        name = svc["name"]

        if svc["health"] == "http":
            # If port already bound, track that PID and skip starting a new instance.
            existing = _port_pid(svc["port"])
            if existing:
                if pids.get(name) != existing:
                    pids[name] = existing
                    _save_pids(pids)
                log.info("%-24s already running  pid=%d  port=%d", name, existing, svc["port"])
                continue

        elif svc["health"] == "registry":
            # Check if the card is already registered (from a prior start).
            import httpx
            try:
                r = httpx.get(
                    f"{REGISTRY_URL}/{svc['registry_type']}/{svc['registry_name']}",
                    timeout=2,
                )
                if r.status_code == 200:
                    log.info("%-24s already registered", name)
                    continue
            except Exception:
                pass

        # Launch with stdin=DEVNULL so MCP servers exit cleanly after registering.
        cmd = _uv_cmd(svc["script"], svc["deps"])
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        port_info = f"  port={svc['port']}" if svc["port"] else ""
        log.info("%-24s starting  uv_pid=%d%s", name, proc.pid, port_info)

        if svc["health"] == "http":
            if not _wait_http_healthy(svc["port"], svc["health_path"]):
                log.error("%-24s did not become healthy within %ds", name, _HEALTH_TIMEOUT)
                continue
            actual = _port_pid(svc["port"])
            if actual:
                pids[name] = actual
                _save_pids(pids)
                log.info("%-24s healthy  pid=%d", name, actual)
            else:
                log.warning("%-24s healthy but could not resolve PID", name)

        else:  # registry
            if not _wait_registry_card(svc["registry_type"], svc["registry_name"]):
                log.error("%-24s did not register within %ds", name, _HEALTH_TIMEOUT)
            else:
                log.info("%-24s registered", name)

    log.info("Initialize complete.")


def cmd_stop() -> None:
    pids = _load_pids()

    if not pids:
        log.warning("No PID file found — nothing tracked to stop.")

    # Snapshot registry before any process is touched.
    snapshot = _snapshot_registry()
    total = sum(len(v) for v in snapshot["services"].values() if isinstance(v, list))
    with open(SNAPSHOT_FILE, "w") as f:
        json.dump(snapshot, f, indent=2)
    log.info(
        "Registry snapshot saved  registered=%d  file=%s",
        total,
        os.path.relpath(SNAPSHOT_FILE, _ROOT),
    )

    # Stop HTTP services in reverse startup order; skip ephemeral MCP servers.
    for svc in reversed(SERVICES):
        if svc["health"] != "http":
            continue

        name = svc["name"]
        pid  = pids.get(name)

        if pid is None:
            continue

        if not _pid_alive(pid):
            log.info("%-24s already gone  pid=%d", name, pid)
            continue

        os.kill(pid, signal.SIGTERM)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if not _pid_alive(pid):
                break
            time.sleep(0.2)
        else:
            try:
                os.kill(pid, signal.SIGKILL)
                log.warning("%-24s force-killed  pid=%d", name, pid)
            except ProcessLookupError:
                pass

        log.info("%-24s stopped  pid=%d", name, pid)

    if os.path.exists(PID_FILE):
        os.remove(PID_FILE)

    log.info("Shutdown complete.")


def cmd_status() -> None:
    import httpx
    pids = _load_pids()

    for svc in SERVICES:
        name = svc["name"]

        if svc["health"] == "http":
            pid   = pids.get(name)
            alive = pid is not None and _pid_alive(pid)
            if alive:
                try:
                    r = httpx.get(
                        f"http://localhost:{svc['port']}{svc['health_path']}", timeout=2
                    )
                    healthy = r.status_code < 500
                except Exception:
                    healthy = False
                label = "healthy" if healthy else "running (unhealthy)"
            elif pid:
                label = "stale"
            else:
                label = "stopped"
            pid_info = f"  pid={pid}" if pid else ""
            log.info("%-24s %s%s", name, label, pid_info)

        else:  # registry card
            try:
                r = httpx.get(
                    f"{REGISTRY_URL}/{svc['registry_type']}/{svc['registry_name']}",
                    timeout=2,
                )
                label = "registered" if r.status_code == 200 else "not registered"
            except Exception:
                label = "registry unreachable"
            log.info("%-24s %s", name, label)


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="gmp service lifecycle manager")
    parser.add_argument("command", choices=["start", "stop", "status"])
    args = parser.parse_args()
    {"start": cmd_start, "stop": cmd_stop, "status": cmd_status}[args.command]()


if __name__ == "__main__":
    main()
