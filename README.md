# gmp

A multi-agent trig computation pipeline using MCP, A2A, and a workflow orchestration layer.

## Directory structure

```
agents/
  sin/     sin_agent.py  sin_mcp_server.py  sin_computer.py
  cos/     cos_agent.py  cos_mcp_server.py  cos_computer.py
  viz/     viz_agent.py
  relwork/ relwork_agent.py
core/    log_service.py  registry_service.py  registry_client.py
         workflow.py  heartbeat.py
data/
  trig-inputs-100/  card.json  values.json  seed.py
  papers-sample/    card.json  seed.py  pdfs/
ui/      ui_service.py  index.html
tests/   test_all.py  conftest.py
logs/    (log output — one file per component)
workflows/
  sin_and_visualize.json
  cos_and_visualize.json
  relwork.json
```

## Architecture

```
core/registry_service.py (port 8001)
    ├── loads data/*/card.json on startup → registers datasets (type=dataset)
    └── all components self-register on startup; workflows discover by name

core/workflow.py
    │
    ├── sin_and_visualize
    │       ├─ Step 1 ──discover dataset──▶  registry /datasets/trig-inputs-100
    │       │        ──read values──────▶  data/trig-inputs-100/values.json
    │       │        ──A2A HTTP─────────▶  agents/sin/sin_agent.py (port 8002)
    │       │                                   └──MCP stdio──▶  agents/sin/sin_mcp_server.py
    │       └─ Step 2 ──A2A HTTP──▶  agents/viz/viz_agent.py (port 8000)
    │
    ├── cos_and_visualize
    │       ├─ Step 1 ──discover dataset──▶  registry /datasets/trig-inputs-100
    │       │        ──read values──────▶  data/trig-inputs-100/values.json
    │       │        ──A2A HTTP─────────▶  agents/cos/cos_agent.py (port 8003)
    │       │                                   └──MCP stdio──▶  agents/cos/cos_mcp_server.py
    │       └─ Step 2 ──A2A HTTP──▶  agents/viz/viz_agent.py (port 8000)
    │
    └── relwork
            └─ Step 1 ──discover dataset──▶  registry /datasets/papers-sample
                     ──inject directory──▶  data/papers-sample/pdfs/
                     ──A2A HTTP──────────▶  agents/relwork/relwork_agent.py (port 8004)
                                                └──Anthropic API──▶  claude-sonnet-4-6

core/log_service.py — shared logging factory used by all components
core/registry_client.py — register, discover_agent, discover_mcp_server, discover_dataset
```

## Services

| File | Port | Description |
|---|---|---|
| `core/registry_service.py` | 8001 | Single registry for all component types. Loads dataset cards from `data/*/card.json` on startup. Typed endpoints for `/agents`, `/mcp-servers`, `/workflows`, `/datasets`. |
| `agents/sin/sin_agent.py` | 8002 | Computes sin values via MCP. Accepts `values[]` directly. Registers as `type=agent` on startup. |
| `agents/cos/cos_agent.py` | 8003 | Computes cosine values via MCP. Accepts `values[]` directly. Registers as `type=agent` on startup. |
| `agents/viz/viz_agent.py` | 8000 | Plots input/output pairs with matplotlib. Accepts `filename` and `label` in the request payload. |
| `agents/relwork/relwork_agent.py` | 8004 | Reads PDF files from a directory and calls Claude (`claude-sonnet-4-6`) to write a related work section. Accepts `directory` path. |
| `agents/novelty/novelty_agent.py` | 8007 | Receives hypotheses text + PDF directory; calls Claude Opus (`claude-opus-4-7`) to score each hypothesis for novelty (1–5) and explain its verdict relative to the source papers. |
| `ui/ui_service.py` | 8005 | Web UI — registry browser and workflow builder. Proxies registry API calls; saves new workflows to `workflows/` and registers them. |

## Libraries and utilities

| File | Description |
|---|---|
| `agents/relwork/relwork_agent.py` | PDF extraction (`pypdf`) + Anthropic SDK streaming call to `claude-sonnet-4-6`. `import anthropic` is lazy so the module is importable in tests without the SDK installed. |
| `agents/sin/sin_computer.py` | Pure math — `compute_sin(values)`. |
| `agents/cos/cos_computer.py` | Pure math — `compute_cos(values)`. |
| `agents/sin/sin_mcp_server.py` | MCP server exposing `compute_sin_tool` via stdio. Registers as `type=mcp` on startup. |
| `agents/cos/cos_mcp_server.py` | MCP server exposing `compute_cos_tool` via stdio. Registers as `type=mcp` on startup. |
| `core/log_service.py` | Shared logging factory. `get_logger(name)` returns a file-backed logger writing to `logs/{name}.log`. Supports optional `console=True`. |
| `core/registry_client.py` | Shared registry access. `register`, `register_sync`, `discover_agent`, `discover_mcp_server`, `discover_workflow`, `discover_dataset`. Single source for `REGISTRY_URL`. |
| `core/workflow.py` | Workflow definitions and runner. Steps reference datasets by name; `run_workflow` discovers the card, reads `values_file` from disk, and merges values into the agent payload. |
| `core/heartbeat.py` | Hourly monitor that counts files and lines of code across the project root. |

## Registry endpoints

All component types share one registry (port 8001).

| Endpoint | Description |
|---|---|
| `POST /register` | Register any card. Type-agnostic — routes to the correct bucket via `type` field. |
| `GET /agents` | List all registered HTTP agents (`type=agent`). |
| `GET /agents/{name}` | Lookup a single agent. |
| `DELETE /agents/{name}` | Deregister an agent. |
| `GET /mcp-servers` | List all registered MCP servers (`type=mcp`). |
| `GET /mcp-servers/{name}` | Lookup a single MCP server (used by agents at startup). |
| `DELETE /mcp-servers/{name}` | Deregister an MCP server. |
| `GET /workflows` | List all registered workflows (`type=workflow`). |
| `GET /workflows/{name}` | Lookup a single workflow. |
| `DELETE /workflows/{name}` | Deregister a workflow. |
| `GET /datasets` | List all registered datasets (`type=dataset`). |
| `GET /datasets/{name}` | Lookup a dataset card (contains `values_file` pointer). |
| `DELETE /datasets/{name}` | Deregister a dataset. |

## Datasets

Each dataset lives in its own subdirectory under `data/` with three files:

| File | Purpose |
|---|---|
| `card.json` | Metadata card with a `values_file` pointer. Committed to the repo. Loaded into the registry on startup. |
| `values.json` | The data array. Referenced by `values_file` in the card. Read from disk at workflow step execution time. |
| `seed.py` | Generates (or regenerates) both `card.json` and `values.json`. |

| Dataset | Values | Description |
|---|---|---|
| `trig-inputs-100` | 100 floats, 0 → 2π | Shared input for both sin and cos workflows |
| `papers-sample` | — | Directory pointer (`data/papers-sample/pdfs/`) for PDF papers used by the relwork workflow |

To regenerate a dataset:
```bash
python3 data/trig-inputs-100/seed.py
```

## Workflows

Defined as JSON files in `workflows/`. Loaded and registered at startup by `core/workflow.py`.

When a step has a `"dataset"` key, the workflow runner:
1. Discovers the card from the registry (`GET /datasets/{name}`)
2. Reads `values_file` from disk
3. Injects `values` into the agent payload before the A2A call

| Workflow | Dataset | Steps | Output |
|---|---|---|---|
| `sin_and_visualize` | `trig-inputs-100` | sin_agent → viz_agent | `sin_plot.png` |
| `cos_and_visualize` | `trig-inputs-100` | cos_agent → viz_agent | `cos_plot.png` |
| `relwork` | `papers-sample` | relwork_agent | `related_work` text |

## Web UI

`ui/ui_service.py` (port 8005) is a vanilla-JS single-page app with no build step.

**Registry browser** — four tabs (Agents, MCP Servers, Workflows, Datasets) display all registered cards as a live grid. A green/grey status dot shows registry reachability.

**Workflow builder** — form to create new workflows:
- Name and description fields
- Dynamic step list — each step picks an agent from the registered agents dropdown, an optional dataset from the registered datasets dropdown, and freeform `static_data` (JSON), `context_keys`, and `extract` fields
- "Preview JSON" toggle shows the full workflow JSON before saving
- "Save & Register" POSTs to `/save-workflow`, which writes `workflows/{name}.json` to disk and registers it with the registry; the workflow appears in the browser tab immediately

All registry calls from the browser go through `/registry/{path}` proxy endpoints on the UI service, so the registry never needs CORS configuration.

## Log files

All logs are written to `logs/`.

| File | Written by |
|---|---|
| `logs/registry_service.log` | Registrations, dataset loads, and discovery lookups |
| `logs/sin_agent.log` | Startup, MCP calls, request handling |
| `logs/cos_agent.log` | Startup, MCP calls, request handling |
| `logs/sin_mcp_server.log` | Tool invocations |
| `logs/cos_mcp_server.log` | Tool invocations |
| `logs/viz_agent.log` | Startup, each plot request |
| `logs/relwork_agent.log` | Startup, each PDF extraction, Claude usage (tokens + cache hits) |
| `logs/workflow.log` | Workflow start/complete, each step with agent name and dataset fetch |
| `logs/ui_service.log` | Incoming requests to the UI and registry proxy |
| `logs/heartbeat.log` | Hourly file and line count |

## Design notes

### Startup registration: lifespan vs `__main__`

HTTP agents (`sin_agent`, `cos_agent`, `viz_agent`) register with the registry inside a FastAPI
`lifespan` context manager — the ASGI standard hook for startup/shutdown logic. FastAPI guarantees
it runs before the first request is served.

MCP servers (`sin_mcp_server`, `cos_mcp_server`) are not ASGI apps. They are plain Python
processes that hand control to `mcp.run()`, which then blocks reading stdio. There is no
framework-provided startup hook, so registration happens in the `__main__` block immediately
before `mcp.run()` — the direct equivalent for a stdio process.

In both cases registration happens exactly once at process startup, before any work is served.
The mechanism differs because the runtime differs, not because the intent differs.

### Datasets: card pointer, values on disk

Dataset cards carry a `values_file` path (relative to the project root) rather than an inline
array. The registry holds the lightweight card; the values file is read from disk only when a
workflow step actually needs it. This keeps the registry memory-efficient and makes it easy to
inspect or replace data without changing any card metadata.

The registry loads `data/*/card.json` on startup — the same directory-scan pattern used by
`workflow.py` for `workflows/*.json`. Adding a new dataset means dropping a subdirectory with
`card.json`, `values.json`, and `seed.py` — no code changes required.

### Registry extensibility

`core/registry_service.py` uses per-type predicate functions (`_is_agent`, `_is_mcp_server`,
`_is_workflow`, `_is_dataset`) as the single source of truth for each type's membership rule.
Every list, lookup, and delete endpoint delegates to the relevant predicate. Adding a new type
means adding one predicate and one route group — nothing else changes.

### MCP server card introspection

Each MCP server exposes `get_card() -> dict` as an importable function and supports
`python3 <server>.py --card` to print its full spawn spec as JSON without starting the server
or touching the registry. This mirrors the `GET /.well-known/agent.json` pattern used by HTTP
agents, adapted for stdio transport.

### Import path wiring

Each runnable file adds its own directory and `core/` to `sys.path` at the top of the module.
This means all files use flat import names (`from log_service import get_logger`,
`import registry_client`) regardless of whether they are run as a script or imported as a module
by the test suite.

## How to run

Requires [uv](https://astral.sh/uv) and Python 3.12.

### Quick start

```bash
# Start all services (registry → MCP servers → agents → UI)
uv run --python 3.12 --with httpx python3 core/lifecycle.py start

# Check health of every service
uv run --python 3.12 --with httpx python3 core/lifecycle.py status

# Stop all services (snapshots registry to data/registry_snapshot.json first)
uv run --python 3.12 --with httpx python3 core/lifecycle.py stop
```

`start` is idempotent — re-running it when services are already up detects the bound ports and
updates `data/pids.json` without starting duplicate processes. Startup takes ~5 s from cold.

### Services and ports

| Service | Port | Notes |
|---|---|---|
| `registry_service` | 8001 | Loads `data/*/card.json` on startup |
| `sin_agent` | 8002 | A2A JSON-RPC; spawns sin MCP server per request |
| `cos_agent` | 8003 | A2A JSON-RPC; spawns cos MCP server per request |
| `viz_agent` | 8000 | Writes `sin_plot.png` / `cos_plot.png` |
| `relwork_agent` | 8004 | Needs `ANTHROPIC_API_KEY` |
| `hypothesis_agent` | 8006 | Needs `ANTHROPIC_API_KEY` |
| `novelty_agent` | 8007 | Needs `ANTHROPIC_API_KEY` |
| `ui_service` | 8005 | Registry browser + workflow builder at http://localhost:8005 |
| `sin_mcp_server` | stdio | Ephemeral: registers card on startup, then exits |
| `cos_mcp_server` | stdio | Ephemeral: registers card on startup, then exits |

### API key

`relwork_agent`, `hypothesis_agent`, and `novelty_agent` call the Anthropic API. Set your key
using any of these methods (checked in order):

**1. `.api_key` file** (recommended — persists across restarts):

```bash
echo "sk-ant-..." > .api_key
chmod 600 .api_key
```

**2. Environment variable:**

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
```

**3. `/configure` endpoint** (sets the `.api_key` file at runtime):

```bash
curl -s -X POST http://localhost:8004/configure \
  -H "Content-Type: application/json" \
  -d '{"api_key": "sk-ant-..."}'
```

All three agents share the same key file (`core/api_key.py`), so one write covers all of them.
The Anthropic SDK falls back to `ANTHROPIC_API_KEY` automatically when no file is present.

### Manual start (without lifecycle.py)

Start order matters — MCP servers must register before the agents that depend on them start.

```
1. core/registry_service.py         (loads dataset cards; provides all discovery)
2. agents/sin/sin_mcp_server.py     (registers MCP spec)
   agents/cos/cos_mcp_server.py
3. agents/sin/sin_agent.py          (discovers gmp-sin-mcp at startup)
   agents/cos/cos_agent.py          (discovers gmp-cos-mcp at startup)
   agents/viz/viz_agent.py
   agents/relwork/relwork_agent.py  (no MCP dependency)
   agents/hypothesis/hypothesis_agent.py
   agents/novelty/novelty_agent.py
4. ui/ui_service.py                 (optional; open http://localhost:8005)
```

```bash
# 1 — registry
uv run --python 3.12 --with fastapi --with uvicorn python3 core/registry_service.py

# 2 — MCP servers
uv run --python 3.12 --with mcp --with httpx python3 agents/sin/sin_mcp_server.py
uv run --python 3.12 --with mcp --with httpx python3 agents/cos/cos_mcp_server.py

# 3 — HTTP agents
uv run --python 3.12 --with fastapi --with uvicorn --with mcp --with httpx python3 agents/sin/sin_agent.py
uv run --python 3.12 --with fastapi --with uvicorn --with mcp --with httpx python3 agents/cos/cos_agent.py
uv run --python 3.12 --with fastapi --with uvicorn --with matplotlib --with httpx python3 agents/viz/viz_agent.py
uv run --python 3.12 --with fastapi --with uvicorn --with httpx --with pypdf --with anthropic python3 agents/relwork/relwork_agent.py
uv run --python 3.12 --with fastapi --with uvicorn --with httpx --with pypdf --with anthropic python3 agents/hypothesis/hypothesis_agent.py
uv run --python 3.12 --with fastapi --with uvicorn --with httpx --with pypdf --with anthropic python3 agents/novelty/novelty_agent.py

# 4 — UI (optional)
uv run --python 3.12 --with fastapi --with uvicorn --with httpx python3 ui/ui_service.py
```

### Run a workflow

```bash
uv run --python 3.12 --with httpx python3 core/workflow.py sin_and_visualize
uv run --python 3.12 --with httpx python3 core/workflow.py cos_and_visualize
uv run --python 3.12 --with httpx python3 core/workflow.py relwork
uv run --python 3.12 --with httpx python3 core/workflow.py hypothesis
uv run --python 3.12 --with httpx python3 core/workflow.py novelty_eval
```

The `relwork` workflow reads all `*.pdf` files from `data/papers-sample/pdfs/`, extracts their text, and calls `claude-sonnet-4-6` to produce a related work section. Requires `ANTHROPIC_API_KEY` in the environment. Drop your PDF files into `data/papers-sample/pdfs/` before running.

The `novelty_eval` workflow chains two agents: `hypothesis_agent` (Sonnet) generates hypotheses from the PDFs, then `novelty_agent` (Opus) evaluates each one for novelty against the same papers. Output saved to `novelty_eval_evaluation.txt`.

### Inspect an MCP server card

```bash
uv run --python 3.12 --with mcp --with httpx python3 agents/sin/sin_mcp_server.py --card
uv run --python 3.12 --with mcp --with httpx python3 agents/cos/cos_mcp_server.py --card
```

### Run the heartbeat monitor

```bash
uv run --python 3.12 python3 core/heartbeat.py
```

### Run the standalone computers

```bash
python3 agents/sin/sin_computer.py
# Enter values in radians (space-separated): 0 1.5707963 3.14159

python3 agents/cos/cos_computer.py
# Enter values in radians (space-separated): 0 1.5707963 3.14159
```

### Regenerate a dataset

```bash
python3 data/trig-inputs-100/seed.py
```

### Run the tests

```bash
uv run --python 3.12 --with fastapi --with httpx --with pytest --with mcp python -m pytest tests/
```
