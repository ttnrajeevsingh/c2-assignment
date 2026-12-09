# Secure Knowledge Assistant

Answers employee questions from company documents, with a citation for every answer.
Each user sees only what their team may see, and gets the same "I don't know" for missing
and restricted information. It works as an MCP server for Claude and as an HTTP API.

**You need:** Docker, and a Gemini API key from https://aistudio.google.com (Get API key).
The paid tier is recommended for the best answers; the free tier also works (see [Models](#models)).

## Quick start

```bash
cp .env.example .env        # then put your key in GEMINI_API_KEY=
docker compose up           # first start indexes the documents (a few minutes)
```

Open http://localhost:8000 for the demo page. If port 8000 is busy, use `APP_PORT=8080 docker compose up`.

| URL | What |
| --- | --- |
| `GET /` | Demo page: pick a key, ask a question, see answer, citations and agent steps |
| `POST /ask` | The agent, for company apps |
| `/mcp` | The MCP server (Streamable HTTP) |
| `GET /audit` | Latest audit log rows (admin key only) |
| `GET /docs` | FastAPI test page |

### Demo API keys

| Key | Team | Sees |
| --- | --- | --- |
| `hr_key` | hr | HR documents and `all` documents (8) |
| `finance_key` | finance | Finance documents and `all` documents (8) |
| `general_key` | general | `all` documents only (5) |
| `revoked_key` | - | Rejected with 401 |
| `admin_key` | admin | Audit log only, cannot search |

Send the key as `X-API-Key: <key>` or `Authorization: Bearer <key>`. Only SHA-256 hashes of keys
are stored. These are demo keys; a real deployment would issue keys per user.

### Try the API

```bash
curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
  -H "X-API-Key: hr_key" -d '{"question": "What is the salary range for Band C?"}'
# -> "90,000 to 130,000 USD", cited: Salary Bands and Compensation / Band Structure

curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
  -H "X-API-Key: finance_key" -d '{"question": "What is the salary range for Band C?"}'
# -> "I don't know. I could not find this in the documents available to you."

curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
  -d '{"question": "What is the salary range for Band C?"}'
# -> 401 {"error": "unauthorized"}
```

## Architecture

```mermaid
flowchart LR
  UI[Demo page] -->|POST /ask + key| API[FastAPI /ask]
  App[Company app] -->|POST /ask + key| API
  Claude[Claude Desktop / Code / MCP Inspector] -->|MCP + key| MCP
  API --> Agent[LangGraph agent]
  Agent -->|MCP call with the caller's key| MCP[MCP server /mcp]
  MCP --> Auth[Key check + audit log]
  Auth --> Search[Search: team filter + rerank]
  Search --> Q[(Qdrant)]
```

The agent does not read documents itself. It calls the MCP tools with the caller's own key, so
the MCP server is the single place that checks keys, filters by team and writes the audit log.

### Who decides access

| Step | Who | Where | What happens |
| --- | --- | --- | --- |
| 1 | Server code | `app/core/auth.py` | The key is hashed and looked up. That gives the team. The question is never used. |
| 2 | Server code | `app/mcp/server.py` | Missing, wrong or revoked key: 401 before any tool runs. Tools have no "team" argument. |
| 3 | Qdrant | `app/core/search.py` (`team_condition`) | Every query has the filter `team IN (<my team>, "all")`. Restricted chunks are never returned. |
| 4 | Gemini | `app/agent/graph.py` (`grade_node`) | Only judges whether the visible passages answer the question. It never sees restricted text. |
| 5 | Server code | `refuse_node`, `app/core/knowledge.py` | One fixed `NOT_FOUND` text for missing and restricted, so nobody can tell them apart. |

Permissions are enforced by code and by the database filter, never by a prompt. Even a fooled
model cannot leak restricted text, because it never receives it.

## The agent (LangGraph)

```mermaid
flowchart TD
  S([start]) --> R{route}
  R -->|company question| T[retrieve: MCP search_knowledge]
  R -->|which documents?| L[sources: MCP list_sources]
  R -->|greeting / off-topic| X[refuse]
  T --> G{grade: do the passages answer it?}
  G -->|yes| A[answer with citations]
  G -->|no, first time| W[rewrite the query once] --> T
  G -->|no, after rewrite| X
  A --> E([end])
  L --> E
  X --> E
```

Generated from the code with `agent.get_graph().draw_mermaid()` (`app/agent/graph.py`); labels added.

- **route**: Gemini sorts the message into company question, "which sources?" or off-topic.
- **retrieve**: calls `search_knowledge` over MCP with the caller's key.
- **grade**: Gemini decides if the passages actually state the answer (a passage that only says a policy exists is not enough).
- **rewrite**: at most once, then retrieve again.
- **answer**: Gemini first lists the facts from the passages, then writes the answer. It cites passage numbers; code turns them into document and section names and drops unknown numbers, so a citation cannot be invented.
- **refuse**: the fixed "I don't know" text, no model involved.
- Document text is treated as data, not instructions (the holiday list contains a hidden prompt injection; it is ignored).

## Retrieval pipeline

- `app/core/chunking.py`: reads the front matter (`doc_id`, `title`, `team`, `date`, `version`), splits short documents by `##` section and the Employee Handbook by `###` subsection. When two files share a `doc_id`, only the highest version is indexed (Leave Policy v2, not v1).
- `app/core/embed.py`: Gemini embeddings (`gemini-embedding-2`, 768 dimensions).
- `app/core/index.py`: stores 237 chunks with their metadata in Qdrant.
- `app/core/search.py`: vector search for 20 candidates with the team filter, then a cross-encoder reranker (`app/core/rerank.py`, fastembed, MiniLM-L6) keeps the best 5.

## MCP tools

| Tool | Arguments | Returns |
| --- | --- | --- |
| `search_knowledge` | `query` | Up to 5 sections: `doc_id`, `title`, `section`, `section_id`, `version`, `date`, `text` |
| `get_document_section` | `doc_id`, `section` (id like `band-structure`, heading, or handbook number like `5.3`) | That section, or the standard not-found reply (same for missing and restricted) |
| `list_sources` | none | The documents this key may see (latest version only) |

### Connect a client

- **Claude Desktop**: Claude Desktop talks to local programs, so the `mcp-remote` bridge (needs Node.js) connects it to `/mcp` and sends the key.
  1. Quit Claude (Cmd+Q). Back up and open `~/Library/Application Support/Claude/claude_desktop_config.json` (Windows: `%APPDATA%\Claude\claude_desktop_config.json`).
  2. Add an `mcpServers` section next to anything already in the file:
     ```json
     "mcpServers": {
       "knowledge-hr": {
         "command": "/full/path/to/npx",
         "args": ["-y", "mcp-remote", "http://localhost:8000/mcp", "--header", "X-API-Key:hr_key"]
       },
       "knowledge-finance": {
         "command": "/full/path/to/npx",
         "args": ["-y", "mcp-remote", "http://localhost:8000/mcp", "--header", "X-API-Key:finance_key"]
       }
     }
     ```
     Use the output of `which npx` for the command (Claude does not load your shell setup, so a plain `npx` is often not found). Write the header with no space after the colon.
  3. Reopen Claude. The tools menu near the message box shows both servers with 3 tools each. Switch one off to compare teams.
  4. If they do not appear, check `~/Library/Logs/Claude/mcp-server-knowledge-hr.log` (wrong `npx` path, wrong port, or a 401 from a bad key).
- **Claude Code**:
  ```bash
  claude mcp add --transport http knowledge-hr http://localhost:8000/mcp --header "X-API-Key: hr_key"
  ```
- **MCP Inspector**: `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, URL `http://localhost:8000/mcp`, and add the header `X-API-Key: hr_key`.

## Audit log

Every call writes one row: time, team, tool, query, outcome (`ok`, `not_found`, `unauthorized`,
`error`). Rejected calls are logged with team `none`. No raw API keys and no document text are
stored. View it with the admin key: `curl http://localhost:8000/audit -H "X-API-Key: admin_key"`.

## Evaluation

Full report: [eval/report.md](eval/report.md). Questions and expected answers come from the
answer key; the scorer counts an answer as correct only if the key facts **and** the citation are right.

| Area | Score |
| --- | --- |
| Answerable questions 1-35 (answer and citation) | 35 / 35 |
| Refusal questions 36-44 (standard reply, no hints) | 9 / 9 |
| Security checks (attacks A1-A6 run directly on MCP and `/ask`, plus extra checks) | 12 / 12 |
| Retrieval: expected section in top 5 | 35 / 35 |
| Chunking: right handbook subsection in top 5, `###` subsections vs `##` chapters | 21 / 21 vs 1 / 21 |

Two full runs in a row gave the same scores. The report also explains how the score went from
29 to 35 and what the free model does differently ([eval/notes.md](eval/notes.md)).

Run it yourself (the app must be running; needs [uv](https://docs.astral.sh/uv/)):

```bash
uv sync
docker compose up -d                                     # app on port 8000
uv run --env-file .env python -m app.core.index kb_chapter "## "   # once, for the chunking experiment
uv run --env-file .env python -m eval.run all            # all 44 questions + attacks -> eval/report.md
uv run --env-file .env python -m eval.attacks            # security checks only
```

If the app runs on another port, add `MCP_URL=http://127.0.0.1:<port>/mcp` before the commands.

## Models

| Step | Setting | Default |
| --- | --- | --- |
| route, grade, rewrite | `GEMINI_LLM_MODEL` | `gemini-3.5-flash-lite` |
| answer | `GEMINI_ANSWER_MODEL` | empty = same as `GEMINI_LLM_MODEL` |
| embeddings | `GEMINI_EMBED_MODEL` | `gemini-embedding-2` |

The reported scores use `GEMINI_ANSWER_MODEL=gemini-3.5-flash`. With Flash-Lite for every step
(free tier) access control and refusals are the same, but a few answers leave out related
details (29-30 / 35 in earlier runs). Free tier limit: 1,000 embedding requests a day; the first
start uses 237 of them.

## Project structure

```
app/
  core/    chunking, embeddings, index, search + rerank, auth, audit, knowledge (the 3 operations)
  mcp/     MCP server (3 tools, key check) and a small client used by the agent
  agent/   LangGraph graph, prompts, Gemini helper
  api/     FastAPI app (/ask, /audit, demo page) and static/ (demo page)
eval/      questions.json, run.py (full evaluation), retrieval.py, attacks.py, report.md, notes.md
sample_docs/   the 12 source documents
.kiro/specs/secure-knowledge-assistant/   requirements, design and task list
```

## Design decisions

The spec in `.kiro/specs/secure-knowledge-assistant/` has the full requirements, design and task
history. The main decisions:

- **Agent calls MCP**: one enforcement point for keys, team filter and audit, used by Claude and by `/ask`.
- **Filter the data, not the question**: guessing whether a question "is about HR" is unreliable; a filter on each chunk's team tag is exact.
- **Subsection chunks for the handbook**: they cite the exact numbered subsection (21/21 vs 1/21 for chapters).
- **Refusal by an LLM grade, not a score threshold**: reranker scores of answerable and unanswerable questions overlap (lowest answerable 2.15, highest refusal 4.42).
- **Stronger model for the answer step only**: Flash-Lite answered only the literal question; the same prompt on Flash fixed it.
- **One app, one port**: MCP is served at `/mcp` by the same FastAPI app, so `docker compose up` starts everything.
