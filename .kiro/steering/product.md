# Product: Secure Knowledge Assistant

Learning project (C2 level assessment, due 10 Dec 2026, individual).
Source of truth: `Assessment _ C2 Level.docx` and `test_questions_all.md` (answer key, never index it).

## What it does
Answers employee questions from company docs in `sample_docs/`.
- Cites document + section for every answer.
- Shows only content the caller's team may see (`hr`, `finance`, `general`; `all` docs are visible to everyone).
- Says the same fixed "I don't know" when the answer is missing OR restricted.
- Works as an MCP server (Claude) and as `POST /ask` (company apps).

## Hard rules
1. Access control lives in server code (filter by team in the search), never in a prompt.
2. Restricted and missing documents give an identical reply, status code and shape.
3. Audit log every call: time, team, tool, query, outcome. Never log raw API keys (store SHA-256 hashes) or restricted text.
4. Team comes from the API key, never from the question.
5. Only the latest version of a `doc_id` is searchable.
6. Missing/invalid/revoked key returns 401.

## Deliverables
Repo + README + graph diagram, `docker compose up`, evaluation report, 4-5 min recording.
