"""The main web app.
- GET  /       demo page with a key dropdown (app/api/static)
- POST /ask    ask the agent a question (needs an API key)
- GET  /audit  latest audit log rows (needs the admin key)
- /mcp         the MCP server (needs an API key)

Run: uv run --env-file .env python -m app.api.server
"""

import contextlib
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from app.agent.graph import ask
from app.core.audit import log_call, recent_entries
from app.core.auth import get_document_team, is_admin, read_api_key, save_demo_keys
from app.core.index import index_if_missing
from app.core.knowledge import NOT_FOUND
from app.mcp.server import create_mcp_app, mcp

UNAUTHORIZED = {"error": "unauthorized"}
STATIC_DIR = Path(__file__).parent / "static"


@contextlib.asynccontextmanager
async def lifespan(app):
    """Runs once when the app starts."""
    save_demo_keys()
    index_if_missing()
    # The MCP app needs its session manager running. A mounted app does not start it
    # by itself, so we start it here.
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Secure Knowledge Assistant", lifespan=lifespan)


class AskRequest(BaseModel):
    question: str


@app.post("/ask")
def ask_endpoint(body: AskRequest, request: Request):
    api_key = read_api_key(request.headers)
    team = get_document_team(api_key)
    if team is None:
        log_call(None, "ask", body.question, "unauthorized")
        return JSONResponse(UNAUTHORIZED, status_code=401)

    try:
        result = ask(body.question, api_key)
    except Exception:
        # Never send error details (they could include internal information)
        log_call(team, "ask", body.question, "error")
        return JSONResponse({"error": "The assistant is busy. Please try again."}, status_code=503)

    if result["answer"] == NOT_FOUND:
        log_call(team, "ask", body.question, "not_found")
    else:
        log_call(team, "ask", body.question, "ok")
    return result


@app.get("/")
def home_page():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/app.js")
def home_page_script():
    return FileResponse(STATIC_DIR / "app.js")


@app.get("/audit")
def audit_endpoint(request: Request):
    if not is_admin(read_api_key(request.headers)):
        return JSONResponse(UNAUTHORIZED, status_code=401)
    return {"entries": recent_entries()}


# The MCP app is mounted LAST, at the root, and serves /mcp itself.
# Routes added above (/ask, /audit, /docs) are matched first.
app.mount("/", create_mcp_app())


if __name__ == "__main__":
    import sys

    import uvicorn

    if not os.environ.get("GEMINI_API_KEY"):
        print("GEMINI_API_KEY is missing. Copy .env.example to .env and add your key (see README).")
        sys.exit(1)

    # Inside Docker HOST is 0.0.0.0, so the app can be reached from outside the container
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=8000)
