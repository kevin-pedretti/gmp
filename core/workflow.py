import asyncio
import glob
import json
import os
import sys
import uuid
from dataclasses import dataclass
from typing import Callable
import httpx

_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from log_service import get_logger
import registry_client

log = get_logger("workflow")

WORKFLOWS_DIR = os.path.join(os.path.dirname(_DIR), "workflows")


@dataclass
class Step:
    agent_name: str
    dataset_name: str | None
    build_data: Callable[[dict], dict]     # context → data payload sent in message parts
    extract_result: Callable[[dict], dict] # result dict → context updates for next step

    @classmethod
    def from_dict(cls, d: dict) -> "Step":
        static = d.get("static_data", {})
        keys = d.get("context_keys", [])
        extract = d.get("extract", [])
        return cls(
            agent_name=d["agent"],
            dataset_name=d.get("dataset"),
            build_data=lambda ctx, s=static, k=keys: {**s, **{key: ctx[key] for key in k if key in ctx}},
            extract_result=lambda r, e=extract: {key: r[key] for key in e},
        )


@dataclass
class Workflow:
    name: str
    description: str
    steps: list[Step]
    max_iterations: int = 1  # >1 repeats all steps, carrying context forward each pass

    @classmethod
    def from_dict(cls, d: dict) -> "Workflow":
        return cls(
            name=d["name"],
            description=d.get("description", ""),
            steps=[Step.from_dict(s) for s in d["steps"]],
            max_iterations=d.get("loop", {}).get("max_iterations", 1),
        )

    def to_card(self) -> dict:
        return {
            "name": self.name,
            "type": "workflow",
            "description": self.description,
            "steps": [
                {"agent": s.agent_name, **({"dataset": s.dataset_name} if s.dataset_name else {})}
                for s in self.steps
            ],
        }


async def _discover(name: str) -> str:
    card = await registry_client.discover_agent(name)
    url = card["url"]
    log.info("Discovered  name=%s  url=%s", name, url)
    return url


async def _call_agent(url: str, data: dict) -> dict:
    payload = {
        "jsonrpc": "2.0",
        "method": "message/send",
        "id": str(uuid.uuid4()),
        "params": {
            "message": {
                "messageId": str(uuid.uuid4()),
                "role": "user",
                "parts": [{"kind": "data", "data": data}],
            }
        },
    }
    async with httpx.AsyncClient() as client:
        resp = await client.post(url, json=payload, timeout=600)
        resp.raise_for_status()
    return resp.json().get("result", {})


async def _run_step(step: Step, context: dict, label: str) -> dict:
    url = await _discover(step.agent_name)
    data = step.build_data(context)
    if step.dataset_name:
        card = await registry_client.discover_dataset(step.dataset_name)
        if "values_file" in card:
            values_path = os.path.join(os.path.dirname(_DIR), card["values_file"])
            with open(values_path) as f:
                data["values"] = json.load(f)
            log.info("%s dataset values  name=%s  n=%d", label, step.dataset_name, len(data["values"]))
        elif "directory" in card:
            data["directory"] = os.path.join(os.path.dirname(_DIR), card["directory"])
            log.info("%s dataset directory  name=%s  path=%s", label, step.dataset_name, data["directory"])
    result = await _call_agent(url, data)
    updates = step.extract_result(result)
    log.info("%s complete", label)
    return updates


def _save_iter(workflow_name: str, save_dir: str, iteration: int, context: dict) -> None:
    for key, value in context.items():
        if isinstance(value, str) and len(value) > 100:
            path = os.path.join(save_dir, f"{workflow_name}_{key}_iter{iteration}.txt")
            with open(path, "w") as f:
                f.write(value)
            log.info("Saved  key=%s  iter=%d  file=%s", key, iteration, os.path.basename(path))


async def run_workflow(
    workflow: Workflow,
    initial_context: dict | None = None,
    save_dir: str | None = None,
) -> dict:
    context = dict(initial_context or {})
    n = len(workflow.steps)
    log.info("Workflow start  name=%s  steps=%d  iterations=%d",
             workflow.name, n, workflow.max_iterations)
    for iteration in range(workflow.max_iterations):
        iter_label = (f"iter {iteration + 1}/{workflow.max_iterations} "
                      if workflow.max_iterations > 1 else "")
        for i, step in enumerate(workflow.steps):
            label = f"{iter_label}step {i + 1}/{n}  agent={step.agent_name}"
            log.info("%s start", label)
            context.update(await _run_step(step, context, label))
        if save_dir and workflow.max_iterations > 1:
            _save_iter(workflow.name, save_dir, iteration + 1, context)
    log.info("Workflow complete  name=%s", workflow.name)
    return context


def load_workflows() -> dict[str, Workflow]:
    workflows = {}
    for path in sorted(glob.glob(os.path.join(WORKFLOWS_DIR, "*.json"))):
        with open(path) as f:
            d = json.load(f)
        workflow = Workflow.from_dict(d)
        workflows[workflow.name] = workflow
        log.info("Loaded workflow  name=%s  steps=%d  file=%s",
                 workflow.name, len(workflow.steps), os.path.basename(path))
    return workflows


async def register_workflows(workflows: dict[str, Workflow]) -> None:
    for workflow in workflows.values():
        await registry_client.register(workflow.to_card())
        log.info("Registered workflow  name=%s", workflow.name)


if __name__ == "__main__":
    import sys

    async def main():
        workflows = load_workflows()
        await register_workflows(workflows)
        name = sys.argv[1] if len(sys.argv) > 1 else list(workflows)[0]
        if name not in workflows:
            print(f"Unknown workflow '{name}'. Available: {list(workflows)}")
            sys.exit(1)
        root = os.path.dirname(_DIR)
        out_dir = os.path.join(root, "output", name)
        os.makedirs(out_dir, exist_ok=True)
        result = await run_workflow(workflows[name], save_dir=out_dir)
        print(f"\n[workflow] {name} complete → artifact={result.get('artifact')}")
        for key, value in result.items():
            if isinstance(value, str) and len(value) > 100:
                out_path = os.path.join(out_dir, f"{name}_{key}.txt")
                with open(out_path, "w") as f:
                    f.write(value)
                print(f"[workflow] saved {key} → {out_path}")

    asyncio.run(main())
