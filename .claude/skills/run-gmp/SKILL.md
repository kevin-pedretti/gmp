---
name: run-gmp
description: run, start, launch, stop, smoke test, verify, screenshot the gmp multi-agent pipeline — registry, sin/cos/viz/relwork/hypothesis agents, UI service, workflows
---

gmp is a multi-service Python stack (FastAPI + MCP + A2A). All services are managed by
`core/lifecycle.py`. The smoke harness is `.claude/skills/run-gmp/smoke.sh` — it starts
the stack, exercises every layer with `curl`, runs a full workflow, and exits 0 on success.
No browser needed; `chromium-cli` is not required. All commands run from the project root.

## Prerequisites

```bash
# uv and Python 3.12 — the only runtime requirement
curl -LsSf https://astral.sh/uv/install.sh | sh
# No apt-get needed; uv fetches all Python deps on first run.
```

## Start / stop

```bash
# Start all services (registry → MCP servers → agents → UI)
uv run --python 3.12 --with httpx python3 core/lifecycle.py start

# Stop all services; writes registry snapshot to data/registry_snapshot.json
uv run --python 3.12 --with httpx python3 core/lifecycle.py stop

# Show health of each service
uv run --python 3.12 --with httpx python3 core/lifecycle.py status
```

Startup takes ~5 s from cold. Services and ports:

| Service | Port | Notes |
|---|---|---|
| `registry_service` | 8001 | Loads `data/*/card.json` on startup |
| `sin_agent` | 8002 | A2A JSON-RPC; spawns sin MCP server per request |
| `cos_agent` | 8003 | A2A JSON-RPC; spawns cos MCP server per request |
| `viz_agent` | 8000 | Writes `sin_plot.png` / `cos_plot.png` |
| `relwork_agent` | 8004 | Needs `ANTHROPIC_API_KEY` |
| `hypothesis_agent` | 8006 | Needs `ANTHROPIC_API_KEY` |
| `ui_service` | 8005 | Registry browser + workflow builder |
| `sin_mcp_server` | stdio | Ephemeral: registers card, then exits |
| `cos_mcp_server` | stdio | Ephemeral: registers card, then exits |

## Run the smoke harness (agent path)

```bash
bash .claude/skills/run-gmp/smoke.sh
```

The script starts services if not running, then checks:
1. Registry — all agents and MCP cards present
2. A2A calls — `sin(π/2) = 1.0`, `cos(0) = 1.0`
3. Full workflow — `sin_and_visualize` → `sin_plot.png`
4. UI service — registry proxy and `save-workflow` endpoint

All five checks print `PASS`; the script exits non-zero on first failure.

## Drive individual layers

```bash
# Registry — list agents
curl -s http://localhost:8001/agents | python3 -m json.tool

# Agent A2A call (sin)
curl -s -X POST http://localhost:8002/ \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":"1","method":"message/send","params":{"message":{"parts":[{"kind":"data","data":{"values":[0,1.5707963,3.14159]}}]}}}' \
  | python3 -m json.tool

# Run a workflow
uv run --python 3.12 --with httpx python3 core/workflow.py sin_and_visualize
uv run --python 3.12 --with httpx python3 core/workflow.py cos_and_visualize

# UI registry proxy
curl -s http://localhost:8005/registry/agents | python3 -m json.tool

# Save and register a workflow via UI service
curl -s -X POST http://localhost:8005/save-workflow \
  -H "Content-Type: application/json" \
  -d '{"name":"my-wf","type":"workflow","description":"test","steps":[]}' \
  | python3 -m json.tool
```

## Run relwork / hypothesis workflows

These require an Anthropic API key and PDF files:

```bash
export ANTHROPIC_API_KEY=sk-...
# Drop PDFs into data/papers-sample/pdfs/ first
uv run --python 3.12 --with httpx python3 core/workflow.py relwork
uv run --python 3.12 --with httpx python3 core/workflow.py hypothesis
```

Output written to `relwork_related_work.txt` / `hypothesis_hypotheses.txt`.

## Run tests

```bash
uv run --python 3.12 --with fastapi --with httpx --with pytest --with mcp python -m pytest tests/
```

## Gotchas

- **MCP servers are ephemeral.** `sin_mcp_server` and `cos_mcp_server` are started with
  `stdin=DEVNULL` so they register their spawn card and exit immediately. `status` shows them
  as `registered` (a registry check), not `healthy`. Agents spawn fresh instances per request.

- **`lifecycle.py` tracks the python3 PID, not the `uv run` wrapper.** `uv run` forks a
  child python3 process and stays alive as the parent. After health check, the actual listening
  PID is resolved via `lsof -ti tcp:<port>` and saved to `data/pids.json`. If you kill a
  service manually and restart it, run `lifecycle.py start` again to refresh `pids.json`.

- **Re-running `start` is idempotent.** If a port is already bound, `start` detects it via
  `lsof`, updates `pids.json` with the current PID, and skips starting a new instance.

- **`stop` snapshots the registry first.** `data/registry_snapshot.json` is written before
  any SIGTERM is sent, so the registered state is preserved across restarts.

- **`relwork` / `hypothesis` agents are slow.** They call the Anthropic API synchronously.
  The workflow runner will wait; no timeout is enforced.
