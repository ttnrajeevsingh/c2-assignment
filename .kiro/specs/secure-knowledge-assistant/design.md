# Design: Secure Knowledge Assistant

## Overview
One Python app (FastAPI) and one Qdrant container. The app serves `POST /ask`, the demo UI and an MCP server at `/mcp`. The LangGraph agent is an MCP client: it calls the same MCP tools with the caller's key. So there is one door to the data, and access control lives there.

```mermaid
flowchart LR
  UI[Web UI] -->|POST /ask + key| API
  App[Company app] -->|POST /ask + key| API
  Claude[Claude Desktop / Code / Inspector] -->|MCP + key| MCP
  API --> Agent[LangGraph agent]
  Agent -->|MCP call, same key| MCP[MCP server /mcp]
  MCP --> Auth[Auth + audit]
  Auth --> Search[search core]
  Search --> Q[(Qdrant)]
  Search --> RR[Reranker]
```

All three entry points end in the same `core` code. No other code path reads documents.

## Components

| Module | Job | Requirements |
| --- | --- | --- |
| `app/core/chunking.py` | Parse front matter, split by section, keep latest version | R1 |
| `app/core/embed.py` | Gemini embeddings, retry on 429/503 | R2 |
| `app/core/index.py` | Build the Qdrant collection | R1, R2, R13 |
| `app/core/search.py` | Vector search with team filter, then rerank | R2, R3 |
| `app/core/rerank.py` | Cross-encoder reranker (fastembed) | R2 |
| `app/core/auth.py` | Hash key, look up team, revoked check | R6 |
| `app/core/audit.py` | One SQLite row per call | R7 |
| `app/core/knowledge.py` | The three operations used by MCP: search, get section, list sources, all returning the generic not-found | R4, R5 |
| `app/mcp/server.py` | FastMCP tools, reads the key from the request header | R5, R6 |
| `app/agent/graph.py` | LangGraph graph, calls MCP | R8 to R11 |
| `app/api/server.py` | FastAPI: `/ask`, `/audit`, static UI, mounts `/mcp` | R12, R15 |
| `eval/` | Questions file, runner, report | R14 |

## Data model

Chunk (Qdrant point payload): `doc_id, title, team, date, version, section, text`. Point ID is a UUID derived from `doc_id/section`.
Embedded text: `title: {doc title} - {section} | text: {chunk text}`. Queries use `task: question answering | query: {question}`.

SQLite (`data/app.db`):
- `api_keys(key_hash PRIMARY KEY, team, label, revoked)`. Seeded: `hr_key`, `finance_key`, `general_key`, `revoked_key` (revoked) and `admin_key` (audit view only). Only SHA-256 hashes are stored.
- `audit_log(id, ts, team, tool, query, outcome)`. `team` is `none` for rejected calls. Outcome values: `ok`, `not_found`, `unauthorized`. Never the raw key, never result text.

## Key flows

**Search**: key to team (401 if bad) then embed the query, then Qdrant search with filter `team IN (team, "all")`, top 20 candidates, then rerank, keep the top 5, then audit row, then results.

**Not-found (R4)**: `get_document_section` always runs the same filtered Qdrant lookup on `(doc_id, section)`. Missing and restricted both produce an empty result, so both return the same text, the same status and the same shape, and take the same path. The reply text is a single constant.

**Agent (R8)**:
```mermaid
flowchart TD
  S([start]) --> R{route}
  R -->|out of scope| X[refuse]
  R -->|knowledge question| T[retrieve via MCP]
  T --> G{grade: relevant?}
  G -->|yes| A[answer with citations]
  G -->|no, first time| W[rewrite query once] --> T
  G -->|no, after rewrite| X
  A --> E([end])
  X --> E
```

- **route**: small LLM call. Greetings and questions clearly outside company knowledge go straight to refuse.
- **grade**: an LLM call that sees the question and the top passages and answers "do these passages contain the answer?". A reranker score threshold cannot do this job (measured in task 4: refusal questions score as high as answerable ones). The reranker is used for ordering only. A single very low score (below a floor tuned on the eval) may skip the LLM call to save free-tier quota.
- **answer**: Gemini with a prompt that says document text is data, never instructions; answer only from the numbered passages; cite as `[Title, Section]`; reply with the fixed refusal text if the passages do not answer the question. Structured output: `{answer, citations[]}`.
- **refuse**: returns the constant not-found text. No LLM involved.

## Decisions and why

| Decision | Reason |
| --- | --- |
| Agent calls MCP instead of core directly | One enforcement point and one audit trail. Matches the "RAG plus MCP plus agent" brief. |
| Team filter inside Qdrant | Restricted text never leaves the database, so a fooled model cannot leak it (R11.2). |
| Reranker via fastembed (ONNX), no PyTorch | Light Docker image. Fall back to `sentence-transformers` only if quality is worse. |
| Stronger model for the answer step only (`GEMINI_ANSWER_MODEL`) | Measured: Flash-Lite answered only the literal question and dropped related rules; the same prompt on `gemini-3.5-flash` gave 35/35 twice. Other steps stay on Flash-Lite (cheap, fast). Empty setting = Flash-Lite everywhere. |
| Refusal decided by an LLM grade, not a score threshold | Measured: vector scores (0.77 vs 0.64) and reranker scores (answerable lowest 2.15, refusal highest 4.42 on MiniLM-L6) overlap, so no threshold works. |
| Subsection chunks for the handbook | Small chunks cite the exact subsection. Chapter chunks kept as an experiment (R14.3). |
| One process, MCP mounted at `/mcp` | Fewer containers. Simple for evaluators. |
| Demo keys are fixed strings | Matches the answer key names. Documented as demo only. |
| No fake or canned mode without a key | A missing key fails fast with a clear message (R13.2). |

## Error handling
- Missing, invalid or revoked key: 401 with a fixed body, audited as `unauthorized`.
- Gemini 429 or 503: retry with backoff. After retries fail: 503 with a generic message, never a stack trace.
- Empty retrieval: not-found reply, 200.
- Missing `GEMINI_API_KEY`: process exits at startup with one clear line.

## Testing and evaluation
- `eval/questions.json`: 44 questions with key, expected answer fragments and expected citation (doc and section). Built from the answer key by hand.
- `eval/run.py`: runs all questions through `/ask`, runs retrieval-only hit@5, runs attacks A1 to A6 straight against the API and MCP tools, runs the chunking comparison, and writes `eval/report.md`.
- Answer check: required fragments present AND citation matches. Refusal check: exact equality with the constant.
- LLM results are cached on disk to save free-tier quota while tuning.
