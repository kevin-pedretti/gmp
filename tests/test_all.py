"""
Comprehensive test suite for the gmp multi-agent pipeline.

Test groups:
  1. Pure computation  — sin_computer, cos_computer
  2. log_service       — idempotency
  3. Registry service  — predicates, endpoints (in-process TestClient)
  4. registry_client   — typed helpers against TestClient
  5. Workflow          — Step, Workflow, load_workflows
  6. MCP server cards  — get_card() and --card CLI flag
  7. Registry datasets — _is_dataset predicate, /datasets endpoints, type isolation
  8. Data seed         — generate_card / generate_values, values.json and card.json on disk
"""

import json
import math
import os
import subprocess
import sys
import pytest
from fastapi.testclient import TestClient

# ── 1. Pure computation ───────────────────────────────────────────────────────

from sin_computer import compute_sin
from cos_computer import compute_cos


def test_compute_sin_zero():
    assert compute_sin([0.0]) == pytest.approx([0.0])


def test_compute_sin_pi():
    assert compute_sin([math.pi]) == pytest.approx([0.0], abs=1e-10)


def test_compute_sin_half_pi():
    assert compute_sin([math.pi / 2]) == pytest.approx([1.0])


def test_compute_sin_multiple():
    vals = [0.0, math.pi / 6, math.pi / 2, math.pi]
    expected = [math.sin(v) for v in vals]
    assert compute_sin(vals) == pytest.approx(expected)


def test_compute_sin_empty():
    assert compute_sin([]) == []


def test_compute_cos_zero():
    assert compute_cos([0.0]) == pytest.approx([1.0])


def test_compute_cos_pi():
    assert compute_cos([math.pi]) == pytest.approx([-1.0])


def test_compute_cos_half_pi():
    assert compute_cos([math.pi / 2]) == pytest.approx([0.0], abs=1e-10)


def test_compute_cos_multiple():
    vals = [0.0, math.pi / 3, math.pi / 2, math.pi]
    expected = [math.cos(v) for v in vals]
    assert compute_cos(vals) == pytest.approx(expected)


def test_compute_cos_empty():
    assert compute_cos([]) == []


# ── 2. log_service idempotency ────────────────────────────────────────────────

import logging
from log_service import get_logger


def test_get_logger_returns_logger():
    log = get_logger("_test_logger")
    assert isinstance(log, logging.Logger)


def test_get_logger_idempotent(tmp_path):
    log1 = get_logger("_test_idem", log_dir=str(tmp_path))
    log2 = get_logger("_test_idem", log_dir=str(tmp_path))
    assert log1 is log2
    # Calling twice must not double-add handlers.
    assert len(log1.handlers) == 1


def test_get_logger_separate_names(tmp_path):
    a = get_logger("_test_a", log_dir=str(tmp_path))
    b = get_logger("_test_b", log_dir=str(tmp_path))
    assert a is not b


# ── 3. Registry service — in-process TestClient ───────────────────────────────

from registry_service import app, _registry, _is_agent, _is_mcp_server, _is_workflow

client = TestClient(app)


@pytest.fixture(autouse=True)
def clear_registry():
    """Ensure a clean registry before every test."""
    _registry.clear()
    yield
    _registry.clear()


# Type predicates

def test_is_agent_true():
    assert _is_agent({"type": "agent"}) is True


def test_is_agent_false_mcp():
    assert _is_agent({"type": "mcp"}) is False


def test_is_agent_false_missing():
    assert _is_agent({}) is False


def test_is_mcp_server_true():
    assert _is_mcp_server({"type": "mcp"}) is True


def test_is_mcp_server_false_agent():
    assert _is_mcp_server({"type": "agent"}) is False


def test_is_workflow_true():
    assert _is_workflow({"type": "workflow"}) is True


def test_is_workflow_false():
    assert _is_workflow({"type": "agent"}) is False


# POST /register

def test_register_agent():
    r = client.post("/register", json={"name": "my-agent", "type": "agent"})
    assert r.status_code == 201
    assert r.json() == {"registered": "my-agent"}


def test_register_mcp():
    r = client.post("/register", json={"name": "my-mcp", "type": "mcp"})
    assert r.status_code == 201


def test_register_workflow():
    r = client.post("/register", json={"name": "my-wf", "type": "workflow"})
    assert r.status_code == 201


def test_register_missing_name():
    r = client.post("/register", json={"type": "agent"})
    assert r.status_code == 422


def test_register_overwrites():
    client.post("/register", json={"name": "dup", "type": "agent", "v": 1})
    client.post("/register", json={"name": "dup", "type": "agent", "v": 2})
    r = client.get("/agents/dup")
    assert r.json()["v"] == 2


# GET /agents

def test_list_agents_empty():
    assert client.get("/agents").json() == []


def test_list_agents_only_agents():
    client.post("/register", json={"name": "a1", "type": "agent"})
    client.post("/register", json={"name": "m1", "type": "mcp"})
    names = [c["name"] for c in client.get("/agents").json()]
    assert "a1" in names
    assert "m1" not in names


def test_get_agent_found():
    client.post("/register", json={"name": "alpha", "type": "agent", "url": "http://x"})
    r = client.get("/agents/alpha")
    assert r.status_code == 200
    assert r.json()["url"] == "http://x"


def test_get_agent_not_found():
    assert client.get("/agents/ghost").status_code == 404


def test_get_agent_wrong_type():
    client.post("/register", json={"name": "an-mcp", "type": "mcp"})
    assert client.get("/agents/an-mcp").status_code == 404


# DELETE /agents

def test_delete_agent():
    client.post("/register", json={"name": "del-me", "type": "agent"})
    assert client.delete("/agents/del-me").status_code == 204
    assert client.get("/agents/del-me").status_code == 404


def test_delete_agent_not_found():
    assert client.delete("/agents/nobody").status_code == 404


def test_delete_agent_wrong_type():
    client.post("/register", json={"name": "mcp-not-agent", "type": "mcp"})
    assert client.delete("/agents/mcp-not-agent").status_code == 404


# GET /mcp-servers

def test_list_mcp_empty():
    assert client.get("/mcp-servers").json() == []


def test_list_mcp_only_mcp():
    client.post("/register", json={"name": "s1", "type": "mcp"})
    client.post("/register", json={"name": "a1", "type": "agent"})
    names = [c["name"] for c in client.get("/mcp-servers").json()]
    assert "s1" in names
    assert "a1" not in names


def test_get_mcp_found():
    client.post("/register", json={"name": "my-mcp", "type": "mcp", "command": "uv"})
    r = client.get("/mcp-servers/my-mcp")
    assert r.status_code == 200
    assert r.json()["command"] == "uv"


def test_get_mcp_not_found():
    assert client.get("/mcp-servers/ghost").status_code == 404


def test_get_mcp_wrong_type():
    client.post("/register", json={"name": "an-agent", "type": "agent"})
    assert client.get("/mcp-servers/an-agent").status_code == 404


# DELETE /mcp-servers

def test_delete_mcp():
    client.post("/register", json={"name": "del-mcp", "type": "mcp"})
    assert client.delete("/mcp-servers/del-mcp").status_code == 204
    assert client.get("/mcp-servers/del-mcp").status_code == 404


def test_delete_mcp_not_found():
    assert client.delete("/mcp-servers/nobody").status_code == 404


def test_delete_mcp_wrong_type():
    client.post("/register", json={"name": "agent-not-mcp", "type": "agent"})
    assert client.delete("/mcp-servers/agent-not-mcp").status_code == 404


# GET /workflows

def test_list_workflows_empty():
    assert client.get("/workflows").json() == []


def test_list_workflows_only_workflows():
    client.post("/register", json={"name": "wf1", "type": "workflow"})
    client.post("/register", json={"name": "ag1", "type": "agent"})
    names = [c["name"] for c in client.get("/workflows").json()]
    assert "wf1" in names
    assert "ag1" not in names


def test_get_workflow_found():
    client.post("/register", json={"name": "my-wf", "type": "workflow", "steps": []})
    r = client.get("/workflows/my-wf")
    assert r.status_code == 200


def test_get_workflow_not_found():
    assert client.get("/workflows/ghost").status_code == 404


def test_get_workflow_wrong_type():
    client.post("/register", json={"name": "an-agent", "type": "agent"})
    assert client.get("/workflows/an-agent").status_code == 404


# DELETE /workflows

def test_delete_workflow():
    client.post("/register", json={"name": "del-wf", "type": "workflow"})
    assert client.delete("/workflows/del-wf").status_code == 204
    assert client.get("/workflows/del-wf").status_code == 404


def test_delete_workflow_not_found():
    assert client.delete("/workflows/nobody").status_code == 404


# Type isolation — same name, different types must not bleed across endpoints

def test_type_isolation():
    client.post("/register", json={"name": "shared", "type": "agent"})
    assert client.get("/agents/shared").status_code == 200
    assert client.get("/mcp-servers/shared").status_code == 404
    assert client.get("/workflows/shared").status_code == 404


# ── 4. Workflow — Step, Workflow, load_workflows ──────────────────────────────

from workflow import Step, Workflow, load_workflows


def test_step_dataset_name_parsed():
    step = Step.from_dict({
        "agent": "my-agent",
        "dataset": "trig-inputs-100",
        "static_data": {},
        "context_keys": [],
        "extract": [],
    })
    assert step.dataset_name == "trig-inputs-100"


def test_step_dataset_name_absent():
    step = Step.from_dict({
        "agent": "my-agent",
        "static_data": {},
        "context_keys": [],
        "extract": [],
    })
    assert step.dataset_name is None


def test_step_build_data_static():
    step = Step.from_dict({
        "agent": "my-agent",
        "static_data": {"x": 1, "y": 2},
        "context_keys": [],
        "extract": [],
    })
    assert step.build_data({}) == {"x": 1, "y": 2}


def test_step_build_data_context_keys():
    step = Step.from_dict({
        "agent": "my-agent",
        "static_data": {},
        "context_keys": ["a", "b"],
        "extract": [],
    })
    assert step.build_data({"a": 10, "b": 20, "c": 99}) == {"a": 10, "b": 20}


def test_step_build_data_merged():
    step = Step.from_dict({
        "agent": "my-agent",
        "static_data": {"n": 5},
        "context_keys": ["inputs"],
        "extract": [],
    })
    ctx = {"inputs": [1, 2, 3]}
    result = step.build_data(ctx)
    assert result == {"n": 5, "inputs": [1, 2, 3]}


def test_step_extract_result():
    step = Step.from_dict({
        "agent": "my-agent",
        "static_data": {},
        "context_keys": [],
        "extract": ["outputs", "artifact"],
    })
    r = step.extract_result({"outputs": [1, 2], "artifact": "out.png", "extra": "ignored"})
    assert r == {"outputs": [1, 2], "artifact": "out.png"}


def test_step_extract_empty():
    step = Step.from_dict({
        "agent": "my-agent",
        "static_data": {},
        "context_keys": [],
        "extract": [],
    })
    assert step.extract_result({"anything": 42}) == {}


def test_workflow_from_dict():
    d = {
        "name": "my-wf",
        "description": "does stuff",
        "steps": [
            {"agent": "ag1", "static_data": {}, "context_keys": [], "extract": ["r"]},
            {"agent": "ag2", "static_data": {}, "context_keys": ["r"], "extract": ["final"]},
        ],
    }
    wf = Workflow.from_dict(d)
    assert wf.name == "my-wf"
    assert wf.description == "does stuff"
    assert len(wf.steps) == 2
    assert wf.steps[0].agent_name == "ag1"
    assert wf.steps[1].agent_name == "ag2"


def test_workflow_to_card():
    wf = Workflow.from_dict({
        "name": "test-wf",
        "description": "desc",
        "steps": [
            {"agent": "ag1", "static_data": {}, "context_keys": [], "extract": []},
        ],
    })
    card = wf.to_card()
    assert card["name"] == "test-wf"
    assert card["type"] == "workflow"
    assert card["description"] == "desc"
    assert card["steps"] == [{"agent": "ag1"}]


def test_workflow_to_card_includes_dataset():
    wf = Workflow.from_dict({
        "name": "ds-wf",
        "description": "",
        "steps": [
            {"agent": "ag1", "dataset": "trig-inputs-100", "static_data": {}, "context_keys": [], "extract": []},
            {"agent": "ag2", "static_data": {}, "context_keys": [], "extract": []},
        ],
    })
    card = wf.to_card()
    assert card["steps"][0] == {"agent": "ag1", "dataset": "trig-inputs-100"}
    assert card["steps"][1] == {"agent": "ag2"}


def test_load_workflows_returns_both():
    workflows = load_workflows()
    assert "sin_and_visualize" in workflows
    assert "cos_and_visualize" in workflows


def test_load_workflows_returns_relwork():
    workflows = load_workflows()
    assert "relwork" in workflows


def test_load_workflows_are_workflow_objects():
    workflows = load_workflows()
    for wf in workflows.values():
        assert isinstance(wf, Workflow)
        assert len(wf.steps) >= 1


def test_load_workflows_step_agents():
    workflows = load_workflows()
    sin_steps = [s.agent_name for s in workflows["sin_and_visualize"].steps]
    assert "gmp-sin-agent" in sin_steps
    assert "gmp-viz-agent" in sin_steps

    cos_steps = [s.agent_name for s in workflows["cos_and_visualize"].steps]
    assert "gmp-cos-agent" in cos_steps
    assert "gmp-viz-agent" in cos_steps


# ── 5. MCP server cards ───────────────────────────────────────────────────────

from sin_mcp_server import get_card as sin_get_card, MCP_CARD as SIN_MCP_CARD
from cos_mcp_server import get_card as cos_get_card, MCP_CARD as COS_MCP_CARD


def test_sin_get_card_type():
    card = sin_get_card()
    assert card["type"] == "mcp"
    assert card["name"] == "gmp-sin-mcp"


def test_sin_get_card_has_spawn_spec():
    card = sin_get_card()
    assert "command" in card
    assert "args" in card
    assert "cwd" in card


def test_sin_get_card_is_same_object():
    assert sin_get_card() is SIN_MCP_CARD


def test_cos_get_card_type():
    card = cos_get_card()
    assert card["type"] == "mcp"
    assert card["name"] == "gmp-cos-mcp"


def test_cos_get_card_has_spawn_spec():
    card = cos_get_card()
    assert "command" in card
    assert "args" in card
    assert "cwd" in card


def test_cos_get_card_is_same_object():
    assert cos_get_card() is COS_MCP_CARD


def test_sin_card_cli_flag():
    script = os.path.join(os.path.dirname(os.path.dirname(__file__)), "agents", "sin", "sin_mcp_server.py")
    result = subprocess.run(
        [sys.executable, script, "--card"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0
    parsed = json.loads(result.stdout)
    assert parsed["name"] == "gmp-sin-mcp"
    assert parsed["type"] == "mcp"


def test_cos_card_cli_flag():
    script = os.path.join(os.path.dirname(os.path.dirname(__file__)), "agents", "cos", "cos_mcp_server.py")
    result = subprocess.run(
        [sys.executable, script, "--card"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0
    parsed = json.loads(result.stdout)
    assert parsed["name"] == "gmp-cos-mcp"
    assert parsed["type"] == "mcp"


# ── 7. Registry — dataset predicate and /datasets endpoints ──────────────────

from registry_service import _is_dataset


def test_is_dataset_true():
    assert _is_dataset({"type": "dataset"}) is True


def test_is_dataset_false_agent():
    assert _is_dataset({"type": "agent"}) is False


def test_is_dataset_false_missing():
    assert _is_dataset({}) is False


def test_dataset_type_isolation():
    client.post("/register", json={"name": "shared", "type": "dataset", "values_file": "x"})
    assert client.get("/datasets/shared").status_code == 200
    assert client.get("/agents/shared").status_code == 404
    assert client.get("/mcp-servers/shared").status_code == 404
    assert client.get("/workflows/shared").status_code == 404


def test_list_datasets_empty():
    assert client.get("/datasets").json() == []


def test_list_datasets_only_datasets():
    client.post("/register", json={"name": "ds1", "type": "dataset", "values_file": "x"})
    client.post("/register", json={"name": "ag1", "type": "agent"})
    names = [d["name"] for d in client.get("/datasets").json()]
    assert "ds1" in names
    assert "ag1" not in names


def test_get_dataset_found():
    client.post("/register", json={"name": "my-ds", "type": "dataset", "values_file": "f.json"})
    r = client.get("/datasets/my-ds")
    assert r.status_code == 200
    assert r.json()["values_file"] == "f.json"


def test_get_dataset_not_found():
    assert client.get("/datasets/ghost").status_code == 404


def test_get_dataset_wrong_type():
    client.post("/register", json={"name": "an-agent", "type": "agent"})
    assert client.get("/datasets/an-agent").status_code == 404


def test_delete_dataset():
    client.post("/register", json={"name": "del-ds", "type": "dataset", "values_file": "x"})
    assert client.delete("/datasets/del-ds").status_code == 204
    assert client.get("/datasets/del-ds").status_code == 404


def test_delete_dataset_not_found():
    assert client.delete("/datasets/nobody").status_code == 404


def test_delete_dataset_wrong_type():
    client.post("/register", json={"name": "not-dataset", "type": "agent"})
    assert client.delete("/datasets/not-dataset").status_code == 404


# ── 8. Data seed — trig-inputs-100 card.json and values.json ─────────────────

import importlib.util
import pathlib

_ROOT_DIR = pathlib.Path(__file__).parent.parent
_DS_DIR = _ROOT_DIR / "data" / "trig-inputs-100"
_SEED_PATH = _DS_DIR / "seed.py"
_spec = importlib.util.spec_from_file_location("seed", _SEED_PATH)
_seed_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_seed_mod)


def test_seed_card_has_required_fields():
    card = _seed_mod.generate_card()
    for field in ("name", "type", "description", "values_file"):
        assert field in card


def test_seed_card_has_no_inline_values():
    assert "values" not in _seed_mod.generate_card()


def test_seed_card_type_is_dataset():
    assert _seed_mod.generate_card()["type"] == "dataset"


def test_seed_card_values_file_points_into_data_dir():
    card = _seed_mod.generate_card()
    assert card["values_file"].startswith("data/")


def test_seed_values_correct_count():
    assert len(_seed_mod.generate_values()) == 100


def test_seed_values_starts_at_zero():
    assert _seed_mod.generate_values()[0] == pytest.approx(0.0)


def test_seed_values_ends_at_two_pi():
    assert _seed_mod.generate_values()[-1] == pytest.approx(2 * math.pi, abs=1e-5)


def test_seed_values_monotonically_increasing():
    vals = _seed_mod.generate_values()
    assert all(vals[i] < vals[i + 1] for i in range(len(vals) - 1))


def test_values_json_exists_on_disk():
    assert (_DS_DIR / "values.json").exists()


def test_values_json_matches_seed():
    with open(_DS_DIR / "values.json") as f:
        on_disk = json.load(f)
    assert on_disk == _seed_mod.generate_values()


def test_card_json_matches_seed():
    with open(_DS_DIR / "card.json") as f:
        on_disk = json.load(f)
    generated = _seed_mod.generate_card()
    assert on_disk["name"] == generated["name"]
    assert on_disk["values_file"] == generated["values_file"]
    assert "values" not in on_disk


# ── 9. relwork agent card and directory dataset ───────────────────────────────

from relwork_agent import AGENT_CARD as RELWORK_CARD


def test_relwork_agent_card_type():
    assert RELWORK_CARD["type"] == "agent"


def test_relwork_agent_card_name():
    assert RELWORK_CARD["name"] == "gmp-relwork-agent"


def test_relwork_agent_card_url():
    assert RELWORK_CARD["url"] == "http://localhost:8004"


def test_relwork_agent_card_has_skills():
    assert len(RELWORK_CARD["skills"]) >= 1
    assert RELWORK_CARD["skills"][0]["id"] == "write_related_work"


def test_get_dataset_directory_field():
    client.post("/register", json={"name": "papers-sample", "type": "dataset", "directory": "data/papers-sample/pdfs"})
    r = client.get("/datasets/papers-sample")
    assert r.status_code == 200
    assert r.json()["directory"] == "data/papers-sample/pdfs"


def test_relwork_workflow_agent():
    workflows = load_workflows()
    wf = workflows["relwork"]
    assert wf.steps[0].agent_name == "gmp-relwork-agent"


def test_relwork_workflow_dataset():
    workflows = load_workflows()
    wf = workflows["relwork"]
    assert wf.steps[0].dataset_name == "papers-sample"


# ── 10. Data seed — papers-sample card.json ───────────────────────────────────

_PAPERS_DIR = _ROOT_DIR / "data" / "papers-sample"
_PAPERS_SEED_PATH = _PAPERS_DIR / "seed.py"
_papers_spec = importlib.util.spec_from_file_location("papers_seed", _PAPERS_SEED_PATH)
_papers_seed_mod = importlib.util.module_from_spec(_papers_spec)
_papers_spec.loader.exec_module(_papers_seed_mod)


def test_papers_seed_card_has_required_fields():
    card = _papers_seed_mod.generate_card()
    for field in ("name", "type", "description", "directory"):
        assert field in card


def test_papers_seed_card_type_is_dataset():
    assert _papers_seed_mod.generate_card()["type"] == "dataset"


def test_papers_seed_card_name():
    assert _papers_seed_mod.generate_card()["name"] == "papers-sample"


def test_papers_seed_card_no_values_file():
    assert "values_file" not in _papers_seed_mod.generate_card()


def test_papers_seed_card_directory_in_data():
    assert _papers_seed_mod.generate_card()["directory"].startswith("data/")


def test_papers_card_json_on_disk():
    assert (_PAPERS_DIR / "card.json").exists()


def test_papers_card_json_matches_seed():
    with open(_PAPERS_DIR / "card.json") as f:
        on_disk = json.load(f)
    generated = _papers_seed_mod.generate_card()
    assert on_disk["name"] == generated["name"]
    assert on_disk["directory"] == generated["directory"]
    assert "values_file" not in on_disk


# ── 11. hypothesis agent card and workflow ────────────────────────────────────

from hypothesis_agent import AGENT_CARD as HYPOTHESIS_CARD


def test_hypothesis_agent_card_type():
    assert HYPOTHESIS_CARD["type"] == "agent"


def test_hypothesis_agent_card_name():
    assert HYPOTHESIS_CARD["name"] == "gmp-hypothesis-agent"


def test_hypothesis_agent_card_url():
    assert HYPOTHESIS_CARD["url"] == "http://localhost:8006"


def test_hypothesis_agent_card_has_skills():
    assert len(HYPOTHESIS_CARD["skills"]) >= 1
    assert HYPOTHESIS_CARD["skills"][0]["id"] == "generate_hypotheses"


def test_hypothesis_workflow_loaded():
    workflows = load_workflows()
    assert "hypothesis" in workflows


def test_hypothesis_workflow_agent():
    workflows = load_workflows()
    assert workflows["hypothesis"].steps[0].agent_name == "gmp-hypothesis-agent"


def test_hypothesis_workflow_dataset():
    workflows = load_workflows()
    assert workflows["hypothesis"].steps[0].dataset_name == "papers-sample"


# ── 12. UI service — run and output endpoints ─────────────────────────────────

import ui_service
from ui_service import app as ui_app, _runs as _ui_runs

_ui_client = TestClient(ui_app)


@pytest.fixture()
def clear_ui_runs():
    _ui_runs.clear()
    yield
    _ui_runs.clear()


def test_run_workflow_not_found(tmp_path, monkeypatch):
    monkeypatch.setattr(ui_service, "_ROOT", tmp_path)
    (tmp_path / "workflows").mkdir()
    r = _ui_client.post("/run-workflow/no_such_workflow")
    assert r.status_code == 404


def test_run_workflow_returns_run_id(tmp_path, monkeypatch):
    monkeypatch.setattr(ui_service, "_ROOT", tmp_path)
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir()
    (wf_dir / "test_wf.json").write_text(json.dumps({
        "name": "test_wf", "type": "workflow", "description": "t",
        "steps": [{"agent": "ag1", "static_data": {}, "context_keys": [], "extract": []}],
    }))
    r = _ui_client.post("/run-workflow/test_wf")
    assert r.status_code == 200
    data = r.json()
    assert "run_id" in data
    assert isinstance(data["run_id"], str)


def test_run_workflow_creates_run_entry(tmp_path, monkeypatch, clear_ui_runs):
    monkeypatch.setattr(ui_service, "_ROOT", tmp_path)
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir()
    (wf_dir / "my_wf.json").write_text(json.dumps({
        "name": "my_wf", "type": "workflow", "description": "",
        "steps": [{"agent": "ag1", "static_data": {}, "context_keys": [], "extract": []}],
    }))
    r = _ui_client.post("/run-workflow/my_wf")
    run_id = r.json()["run_id"]
    assert run_id in _ui_runs
    assert _ui_runs[run_id]["workflow_name"] == "my_wf"


def test_run_status_unknown_id():
    r = _ui_client.get("/run-status/does-not-exist")
    assert r.status_code == 404


def test_run_status_known_id(clear_ui_runs):
    _ui_runs["abc123"] = {
        "status": "complete", "workflow_name": "wf",
        "artifacts": ["output/viz/sin_plot.png"], "error": None,
    }
    r = _ui_client.get("/run-status/abc123")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "complete"
    assert data["artifacts"] == ["output/viz/sin_plot.png"]


def test_run_status_running(clear_ui_runs):
    _ui_runs["run99"] = {"status": "running", "workflow_name": "wf", "artifacts": [], "error": None}
    r = _ui_client.get("/run-status/run99")
    assert r.status_code == 200
    assert r.json()["status"] == "running"


def test_serve_output_not_found(tmp_path, monkeypatch):
    monkeypatch.setattr(ui_service, "_ROOT", tmp_path)
    (tmp_path / "output").mkdir()
    r = _ui_client.get("/output/viz/no_such_file.png")
    assert r.status_code == 404


def test_serve_output_success(tmp_path, monkeypatch):
    monkeypatch.setattr(ui_service, "_ROOT", tmp_path)
    out_dir = tmp_path / "output" / "viz"
    out_dir.mkdir(parents=True)
    (out_dir / "test.png").write_bytes(b"\x89PNG\r\n")
    r = _ui_client.get("/output/viz/test.png")
    assert r.status_code == 200
    assert r.content == b"\x89PNG\r\n"


def test_serve_output_path_traversal_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr(ui_service, "_ROOT", tmp_path)
    (tmp_path / "output").mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("private")
    # Path like "viz/../../secret.txt" resolves to _ROOT/secret.txt, outside output/
    r = _ui_client.get("/output/viz/../../secret.txt")
    assert r.status_code in (403, 404)
