#!/usr/bin/env bash
# smoke.sh — drive the gmp stack and verify each layer.
# Run from the project root: bash .claude/skills/run-gmp/smoke.sh
# Exits 0 on success, non-zero on first failure.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$ROOT"

pass() { echo "  PASS  $1"; }
fail() { echo "  FAIL  $1"; exit 1; }

json_names() {
  python3 -c "import sys,json; print(' '.join(x['name'] for x in json.load(sys.stdin)))"
}

# ── 1. Start ──────────────────────────────────────────────────────────────────
echo "[1/5] starting services..."
uv run --python 3.12 --with httpx python3 core/lifecycle.py start

# ── 2. Registry ───────────────────────────────────────────────────────────────
echo "[2/5] registry..."
AGENTS=$(curl -sf http://localhost:8001/agents | json_names)
echo "  agents:      $AGENTS"
[[ "$AGENTS" == *"gmp-sin-agent"*   ]] || fail "sin-agent not registered"
[[ "$AGENTS" == *"gmp-cos-agent"*   ]] || fail "cos-agent not registered"
[[ "$AGENTS" == *"gmp-viz-agent"*   ]] || fail "viz-agent not registered"
MCP=$(curl -sf http://localhost:8001/mcp-servers | json_names)
echo "  mcp-servers: $MCP"
[[ "$MCP" == *"gmp-sin-mcp"* ]] || fail "sin-mcp not registered"
[[ "$MCP" == *"gmp-cos-mcp"* ]] || fail "cos-mcp not registered"
pass "registry"

# ── 3. A2A calls ──────────────────────────────────────────────────────────────
echo "[3/5] A2A calls..."
SIN_OUT=$(curl -sf -X POST http://localhost:8002/ \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":"1","method":"message/send","params":{"message":{"parts":[{"kind":"data","data":{"values":[0,1.5707963,3.14159]}}]}}}' \
  | python3 -c "import sys,json; r=json.load(sys.stdin)['result']; print(round(r['outputs'][1],4))")
[[ "$SIN_OUT" == "1.0" ]] || fail "sin(π/2) expected 1.0, got $SIN_OUT"
pass "sin A2A  sin(π/2)=$SIN_OUT"

COS_OUT=$(curl -sf -X POST http://localhost:8003/ \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":"2","method":"message/send","params":{"message":{"parts":[{"kind":"data","data":{"values":[0]}}]}}}' \
  | python3 -c "import sys,json; r=json.load(sys.stdin)['result']; print(round(r['outputs'][0],4))")
[[ "$COS_OUT" == "1.0" ]] || fail "cos(0) expected 1.0, got $COS_OUT"
pass "cos A2A  cos(0)=$COS_OUT"

# ── 4. Workflow ───────────────────────────────────────────────────────────────
echo "[4/5] sin_and_visualize workflow..."
uv run --python 3.12 --with httpx python3 core/workflow.py sin_and_visualize 2>&1 | grep -E "complete|ERROR" || true
[[ -f output/viz/sin_plot.png ]] || fail "output/viz/sin_plot.png not created"
pass "workflow  → output/viz/sin_plot.png ($(du -h output/viz/sin_plot.png | cut -f1))"

# ── 5. UI service ─────────────────────────────────────────────────────────────
echo "[5/5] UI service..."
UI_AGENTS=$(curl -sf http://localhost:8005/registry/agents | json_names)
[[ "$UI_AGENTS" == *"gmp-sin-agent"* ]] || fail "UI proxy not forwarding agents"
WF_SAVE=$(curl -sf -X POST http://localhost:8005/save-workflow \
  -H "Content-Type: application/json" \
  -d '{"name":"_smoke","type":"workflow","description":"smoke","steps":[]}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin).get('registered'))")
[[ "$WF_SAVE" == "True" ]] || fail "save-workflow returned registered=False"
# clean up
curl -sf -X DELETE http://localhost:8001/workflows/_smoke -o /dev/null || true
rm -f workflows/_smoke.json
pass "ui_service (registry proxy + save-workflow)"

echo ""
echo "All checks passed."
