import os
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

_DIR = os.path.dirname(os.path.abspath(__file__))
_CORE = os.path.join(os.path.dirname(os.path.dirname(_DIR)), "core")
for _p in (_DIR, _CORE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from log_service import get_logger
import registry_client
import api_key as _key_store

log = get_logger("hypothesis_agent")

_api_key: str | None = None


AGENT_CARD = {
    "name": "gmp-hypothesis-agent",
    "type": "agent",
    "description": "Reads PDF papers from a directory and generates new research hypotheses using Claude",
    "url": "http://localhost:8006",
    "version": "1.0.0",
    "capabilities": {"streaming": False},
    "skills": [
        {
            "id": "generate_hypotheses",
            "name": "Generate Hypotheses",
            "description": "Synthesizes PDF papers and proposes novel, testable research hypotheses",
        }
    ],
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _api_key
    _api_key = _key_store.load()
    if _api_key:
        log.info("Loaded API key from %s", _key_store.KEY_FILE)
    else:
        log.warning("No stored API key — POST /configure to set one")
    try:
        await registry_client.register(AGENT_CARD)
        log.info("Registered  name=%s", AGENT_CARD["name"])
    except Exception:
        log.warning("Could not reach registry — continuing unregistered")
    yield


app = FastAPI(lifespan=lifespan)


def _extract_text(pdf_path: Path) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(pdf_path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception as e:
        log.warning("Failed to extract  file=%s  error=%s", pdf_path.name, e)
        return ""


def _generate_hypotheses(papers: list[dict], evaluation: str | None = None) -> str:
    import anthropic  # lazy — module importable in tests without anthropic installed
    parts = []
    for p in papers:
        parts.append(f"=== Paper: {p['filename']} ===\n{p['text'][:15000]}")
    combined = "\n\n".join(parts)
    client = anthropic.Anthropic(api_key=_api_key) if _api_key else anthropic.Anthropic()

    if evaluation:
        task_text = (
            "A novelty evaluator has reviewed your previous hypotheses and provided this feedback:\n\n"
            + evaluation
            + "\n\n"
            "Revise and improve all 5 hypotheses to address the novelty concerns raised. "
            "For hypotheses scored below 4/5, substantially rethink them so they explore genuinely "
            "new directions not already covered in the papers. For hypotheses already scoring 4–5, "
            "sharpen their specificity and testability. Keep the same structure for each hypothesis:\n"
            "1. State the hypothesis clearly\n"
            "2. Explain the gap or insight from the papers that motivates it\n"
            "3. Describe how it could be tested experimentally or empirically\n\n"
            "Draw only from the provided papers as context."
        )
    else:
        task_text = (
            "Based on these papers, propose 5 novel, specific, and testable research hypotheses "
            "that are not already addressed in the literature. For each hypothesis:\n"
            "1. State the hypothesis clearly\n"
            "2. Explain the gap or insight from the papers that motivates it\n"
            "3. Describe how it could be tested experimentally or empirically\n\n"
            "Draw only from the provided papers as context."
        )

    with client.messages.stream(
        model="claude-sonnet-4-6",
        max_tokens=8192,
        thinking={"type": "adaptive"},
        output_config={"effort": "high"},
        system="You are a creative research scientist. Write only what is asked — no preamble, no commentary.",
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": "Here are the papers:\n\n" + combined,
                    "cache_control": {"type": "ephemeral"},
                },
                {
                    "type": "text",
                    "text": task_text,
                },
            ],
        }],
    ) as stream:
        message = stream.get_final_message()
    log.info(
        "Claude usage  input=%d  output=%d  cache_read=%d  refinement=%s",
        message.usage.input_tokens,
        message.usage.output_tokens,
        getattr(message.usage, "cache_read_input_tokens", 0),
        evaluation is not None,
    )
    return next(b.text for b in message.content if b.type == "text")


@app.post("/configure")
async def configure(request: Request):
    global _api_key
    body = await request.json()
    key = body.get("api_key", "").strip()
    if not key:
        return JSONResponse({"error": "api_key required"}, status_code=422)
    _key_store.save(key)
    _api_key = key
    log.info("API key saved to %s", _key_store.KEY_FILE)
    return JSONResponse({"configured": True})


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
    directory = data.get("directory", "")
    evaluation = data.get("evaluation", "").strip() or None

    if not directory:
        return JSONResponse(
            {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32602, "message": "Missing 'directory'"}},
            status_code=422,
        )

    pdf_files = sorted(Path(directory).glob("*.pdf"))
    if not pdf_files:
        return JSONResponse(
            {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32602, "message": f"No PDF files found in {directory}"}},
            status_code=422,
        )

    log.info("Processing  directory=%s  n_pdfs=%d  refinement=%s",
             directory, len(pdf_files), evaluation is not None)
    papers = []
    for pdf_path in pdf_files:
        text = _extract_text(pdf_path)
        papers.append({"filename": pdf_path.name, "text": text})
        log.info("Extracted  file=%s  chars=%d", pdf_path.name, len(text))

    try:
        hypotheses = _generate_hypotheses(papers, evaluation=evaluation)
    except Exception:
        log.exception("Claude call failed")
        return JSONResponse(
            {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32603, "message": "Claude call failed"}},
            status_code=500,
        )

    log.info("Generated hypotheses  chars=%d", len(hypotheses))
    return JSONResponse({
        "jsonrpc": "2.0",
        "id": rpc_id,
        "result": {"hypotheses": hypotheses},
    })


if __name__ == "__main__":
    log.info("hypothesis_agent starting on port 8006")
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8006)
