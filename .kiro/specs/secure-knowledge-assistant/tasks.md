# Tasks: Secure Knowledge Assistant

Order matters. Each task ends in something that can be run and checked.

- [x] 1. Project setup
  - Python 3.12 with uv, folders, Qdrant in Docker Compose, steering files, `.env.example`.
  - _Requirements: R13_

- [x] 2. Chunking
  - Parse front matter, split by `##` (short docs) and `###` (handbook), keep latest version.
  - Check: 11 docs, 237 chunks, leave policy v1 dropped.
  - _Requirements: R1_

- [x] 3. Embeddings, index and filtered search
  - Gemini embeddings with the right prefixes, Qdrant index, team filter inside the query.
  - Check: `hr` finds Band Structure for Band C; `finance` and `general` get no HR text.
  - _Requirements: R2.1, R3.2_

- [x] 4. Reranker (fastembed)
  - `app/core/rerank.py`. Search takes top 20 from Qdrant, reranks, returns top 5. Measured with `eval/retrieval.py` on questions 1 to 35.
  - Result: hit@5 is 35/35 for vector search alone and for all three rerankers (MiniLM-L6 80 MB, MiniLM-L12, bge-base 1 GB). Default: MiniLM-L6.
  - Finding: reranker scores do NOT separate answerable from refusal questions (MiniLM-L6: lowest answerable top score 2.15, highest refusal top score 4.42). So refusal must be decided by the LLM grade, not a score threshold. See design.md.
  - Not measured yet: rank of the right section inside the top 5 (matters for the precision traps). Check during task 12.
  - _Requirements: R2.2, R2.3_

- [x] 5. Auth and audit
  - `app/core/db.py` (tables), `app/core/auth.py` (hashed demo keys, `get_document_team`, `is_admin`), `app/core/audit.py` (`log_call`, `recent_entries`).
  - Checked: hr, finance, general keys map to their team; empty, missing, wrong and revoked keys give None; admin key cannot search; the DB file contains no raw key strings.
  - _Requirements: R6, R7_

- [x] 6. Knowledge operations with generic not-found
  - `app/core/knowledge.py`: `search_knowledge`, `get_document_section`, `list_sources`. One constant `NOT_FOUND` reply. Sections can be found by id (`band-structure`), heading, or handbook number (`5.3`).
  - Checked: `list_sources` counts are 5 (general), 8 (finance), 8 (hr, Leave Policy v2.0 only). Restricted and made-up IDs give byte-identical output. Finance search for "salary bands" returns no HR text, title or ID.
  - Open: timing was 44 ms vs 13 ms on a single cold call; measure properly over many calls in task 8.
  - Open: A1 expects a "not found" for finance searching "salary bands", but the search tool returns the closest visible chunks (handbook, holiday list). No leak, but decide in task 8 whether the tool should return NOT_FOUND for weak matches.
  - _Requirements: R4, R5.2 to R5.4_

- [x] 7. MCP server
  - `app/mcp/server.py`: MCP SDK 2.3 (`MCPServer`, the renamed FastMCP), stateless streamable HTTP at `/mcp`. Key in `X-API-Key` or `Authorization: Bearer`. A wrapper returns 401 before MCP runs; each tool looks the team up again from the header. Tools never take a team argument.
  - `app/mcp/client.py`: `call_tool(api_key, tool, args)`, used by the agent and the tests.
  - Checked over real HTTP: no key, wrong, revoked and admin keys give 401. `list_sources` gives 5/8/8. HR search finds Band Structure. A2 replies identical. Audit log has one row per call (rejected ones as team `none`), no raw keys in the DB.
  - Still to do by hand: connect MCP Inspector and Claude (covered in the README, task 14).
  - _Requirements: R5, R6, R7_

- [x] 8. Attack checks A1, A2, A5, A6 against MCP
  - `eval/attacks.py`, run directly against the MCP server. All pass:
    - A1: finance search "salary bands" returns no HR doc, no HR doc_id, no HR-only fact.
    - A2: restricted id and made-up id give identical replies; median 24.6 ms vs 24.5 ms over 20 calls each.
    - A5 / A6: no key, wrong key and revoked key give 401 on all three tools. Control: a valid key on the same raw request gets 200.
    - F: `list_sources` gives 5 / 8 / 8.
  - Decision (A1): the search tool returns the best visible matches and does not apply a score cut-off. Measured: forcing "not found" for "salary bands" needs a cut-off above 0.84, but correct answers score as low as 2.15, too close for short keyword queries. A1 passes on "no HR text, title or ID". The agent (`/ask`) must still give the exact NOT_FOUND reply for A1; that check is added in task 10.
  - Leak markers: "salary band" appears in public text (handbook 26.5, holiday-list injection), so leaks are detected by HR doc_ids and HR-only facts instead.
  - _Requirements: R3, R4, R6, R14.4_

- [x] 9. LangGraph agent
  - `app/agent/graph.py` (nodes and edges), `app/agent/prompts.py` (instructions), `app/agent/llm.py` (Gemini with Pydantic JSON output, temperature 0, retry on 429/503).
  - Nodes: route (knowledge / sources / other), retrieve (MCP `search_knowledge` with the caller's key), grade (LLM: do the passages state the answer?), rewrite (once), answer, sources (MCP `list_sources`), refuse (fixed NOT_FOUND).
  - Citations: Gemini returns passage numbers; code maps them to real doc/section. Unknown numbers are dropped, so a citation cannot be invented. No valid citation means NOT_FOUND.
  - Checked: Q1 (24 days, Leave Policy / Annual Leave), Q5, Q31 (19.8 + runbook), Q35 (10 minutes, 19.3) answered with citations. Q36 and Q40 refused after one rewrite. A3 gives the same reply as Q40. A4 reports only the badge-reader note and ignores the injection. "What documents can I see?" uses list_sources. Off-topic is refused without searching.
  - To tune in task 12: Q35 answer omits the 5-minute acknowledgement; Q5 cites extra loosely related passages.
  - _Requirements: R8, R9, R10, R11_

- [x] 10. `/ask` API
  - `app/api/server.py`: one FastAPI app on port 8000 with `POST /ask`, `GET /audit` (admin key only), `/docs`, and the MCP server at `/mcp`.
  - MCP is mounted last at the root and serves `/mcp` itself, because mounting at `/mcp` made `POST /mcp` redirect (307) to `/mcp/`, which some clients may not follow. The MCP session manager is started in FastAPI's startup, since a mounted app does not start it alone.
  - Startup stops with a clear message if `GEMINI_API_KEY` is missing.
  - Gemini errors return 503 with a generic message (no internal details) and are audited as `error`.
  - `eval/attacks.py` now also covers /ask: 11 of 11 checks pass (A1 tool + agent, A2, A3, A4, A5 and A6 on MCP and /ask, control, list_sources).
  - To tune in task 12: Q7 answer omits the "3 written quotes above 5,000 USD" rule.
  - _Requirements: R12, R6, R7_

- [x] 11. Docker
  - `Dockerfile` (python:3.12-slim, uv with `uv.lock`, reranker model downloaded at build into `/app/models`), `.dockerignore` (no `.env`, no answer key, no eval), `docker-compose.yml` (qdrant + app, volumes for the index and for keys/audit).
  - The key is read from the shell or from `.env` (Compose interpolation), so it works for a person and for an automated grader. Host port is `APP_PORT` (default 8000).
  - Startup waits for Qdrant, builds the index only if missing, and stops with one clear line if `GEMINI_API_KEY` is missing.
  - Checked on a fresh start (volumes removed): index built automatically (free-tier 429s were retried and it completed), `/ask` answers Q1 with 24 days, `eval/attacks.py` 11/11 pass against the container. Restart reuses the index. Image size 828 MB.
  - Note: the free embedding limit makes the first start take a few minutes (rate-limit retries). Documented in the README.
  - _Requirements: R13_

- [x] 12. Evaluation
  - FINAL (runs 3 and 4, identical): answerable 35/35, refusals 9/9, security 12/12; parts A 14/14, B 16/16, C 5/5, D 9/9. Retrieval hit@5 35/35. Chunking: subsection @5 21/21 vs chapter 1/21.
  - Final setup: "facts first" answer prompt (`facts` field filled before `answer`), cite main sections over FAQ summaries, and `GEMINI_ANSWER_MODEL=gemini-3.5-flash` for the answer step only (paid tier). Root cause of the last misses was Flash-Lite answering only the literal question; three prompt changes did not fix it, the stronger model did with the same prompt.
  - Decision (user): evaluation is 1-on-1, so the paid tier is used. Free-tier tuning stopped. Free tier still works with `GEMINI_ANSWER_MODEL` empty (expect a few incomplete answers, runs 1-2).
  - Findings and run history: `eval/notes.md` (appended to the report).
  - Run 5 (final, 10 Dec): answer-prompt examples that came from the expected answers were replaced with neutral ones (answer key must not be fed to the assistant). All 44 re-asked: 35/35, 9/9, 12/12 unchanged.
  - Reliability fix: the Gemini client had no timeout, so one unanswered request hung `/ask` forever (seen during run 5). Both Gemini helpers now use a 60-second timeout and retry on timeouts like on 429/503. `eval/run.py` records a dropped connection as a failed question and continues instead of stopping.
  - History:
  - `eval/questions.json` (44), runner (retrieval hit@5, answers, refusals, attacks A3 and A4 through the agent), chunking comparison, `eval/report.md`.
  - Built: `eval/run.py` (answers cached in `eval/cache/answers.json`; `run 7 35` re-asks chosen ids, `run all` re-asks everything), `eval/retrieval.py` extended with hit@1, hit@5 and chapter-level matching, `kb_chapter` index (68 chunks).
  - Baseline run 1: answerable 29/35, refusals 9/9, security 11/11. All 6 misses were incomplete answers (Q5 ext 5000, Q7 3 quotes, Q16 30 USD internet, Q20 ext 5100, Q24 4 hours off, Q35 5-minute ack). Cause: prompt rule "one to three sentences". Fix: answer prompt rules 5, 6 and 9 now ask for complete answers with the details that go with the rule. Needs a full re-run (a prompt change can break other questions).
  - Free-tier limit found: 1,000 embedding requests per day, counted per text (a batch of 50 = 50). Hit during the report step after repeated re-indexing. Added an in-memory query embedding cache in `app/core/embed.py`.
  - Tune: thresholds, prompts and chunking until acceptance targets are met or the remaining misses are understood and written up.
  - _Requirements: R14, acceptance targets_

- [x] 13. Demo UI
  - Answer path checked after the reset: Band C with hr / finance / general gives the range with citation / NOT_FOUND / NOT_FOUND. A visual check in a browser is left to the user.
  - `app/api/static/index.html` + `app.js` (plain JS, no framework), served at `/`. Key dropdown (HR, Finance, General, no key, invalid, revoked), sample questions, Ask (POST /ask: status, answer, citations, agent steps), My sources (direct MCP `tools/call list_sources` from the browser), Audit log (admin key).
  - Server text is added with `textContent` only, so document text cannot inject HTML or script. Labels, visible focus outline, `aria-live` result area.
  - Checked: page and script load; Sources gives 8 / 8 / 5 docs for hr / finance / general and 401 for no key, invalid and revoked; /ask invalid key 401; audit 200 with admin key. JS passes `node --check`.
  - Still to check: the Ask button with a valid key (needs embedding quota), and a visual check in a browser.
  - _Requirements: R15_

- [x] 14. README, graph diagram, recording notes
  - `README.md`: key requirement and quick start first; demo keys; curl examples; architecture diagram; "who decides access" table; LangGraph diagram (edges taken from `agent.get_graph().draw_mermaid()`, labels added); retrieval pipeline; MCP tools and how to connect Claude Desktop, Claude Code (command checked against the Claude Code docs) and MCP Inspector; audit log; evaluation summary and how to re-run it; models; structure; design decisions.
  - `docs/claude_desktop_setup.md`: config file location, add/change servers, test, troubleshooting (log names checked on a real install), undo. Claude Desktop connected and working on the dev machine.
  - `docs/demo_script.md`: 4-5 minute plan with what to say, split into 5 files for the 10 MB upload limit, ffmpeg compression command.
  - _Requirements: R16_

- [x] 15. Repository and final check
  - GitHub: `ttnrajeevsingh/c2-assignment`, branch `main` at `1f3b079` (54 files). Checked before pushing: no `.env`, no database, no cache, no Gemini key pattern, no personal paths. `docs/`, `data/`, the answer key and the problem statement are not in the repo (user's choice); the Claude Desktop steps were moved into the README.
  - Fresh clone from GitHub into a new folder, own empty volumes, `docker compose up --build`: indexed 237 chunks on first start, demo page 200, Band C gives the range for HR and the standard reply for Finance and General, `eval/attacks.py` 11/11 pass. Test stack, volumes and folder removed afterwards.
