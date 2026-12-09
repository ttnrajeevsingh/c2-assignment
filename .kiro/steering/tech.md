# Tech decisions

Priority: accuracy of retrieval, MCP tool results and answers. Pick the option that scores best on the 44 questions and 6 attacks.

- Python 3.12 (the MCP SDK needs 3.10+). Manage deps with `uv` and `pyproject.toml`.
- API: FastAPI. MCP: official `mcp` SDK (FastMCP) over HTTP.
- Agent: LangGraph. Flow: route -> retrieve -> grade -> (rewrite once) -> answer | refuse.
- The agent calls the MCP tools using the caller's key. The MCP server is the single place that checks keys and filters by team.
- Final evaluation runs on the Gemini paid tier with `GEMINI_ANSWER_MODEL=gemini-3.5-flash` (answer step only). Do not spend time tuning for the free tier.
- LLM and embeddings: Gemini (`google-genai`). Model names come from env vars. Free tier is rate limited, so throttle, retry on 429 and cache eval results. LLM is swappable (Claude Haiku) if refusal or injection tests fail.
- Reranker: local cross-encoder (`sentence-transformers`, e.g. `BAAI/bge-reranker-base`).
- Vector DB: Qdrant (Docker). Team filter is part of every query.
- Keys + audit log: SQLite (stdlib `sqlite3`), SHA-256 hashed keys with a `revoked` flag.
- UI: one static HTML file served by FastAPI, with a key dropdown. No framework.
- Secrets live in `.env` (gitignored). Never print or commit keys.

## Running
- Local: `docker compose up -d qdrant` then `uv run --env-file .env python -m app.api.server` (port 8000).
- Docker: `docker compose up` (port `APP_PORT`, default 8000). On this dev machine port 8000 is used by another project, so use `APP_PORT=8080` and `MCP_URL=http://127.0.0.1:8080/mcp` for the eval scripts.
- MCP SDK is 2.x: `FastMCP` is now `mcp.server.mcpserver.MCPServer`. Check the installed SDK source, not old examples.

## Rules for dependencies
Add a dependency only when the step that needs it is built. Pin exact versions.
