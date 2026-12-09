# Requirements: Secure Knowledge Assistant

Source: `Assessment _ C2 Level.docx` (problem statement) and `test_questions_all.md` (answer key, used only for evaluation, never indexed).

## Introduction
An assistant that answers employee questions from company documents. Every answer cites its document and section. Users see only what their team may see. When the documents do not contain the answer, it says "I don't know". It works as an MCP server (for Claude) and as an HTTP API (for company apps).

## Glossary
- **Team**: `hr`, `finance` or `general`. Documents carry a team tag: `hr`, `finance` or `all`.
- **Visible**: a document is visible to a team if its tag equals the team or is `all`.
- **Not-found reply**: the single fixed reply used when nothing is found or nothing is allowed.
- **Citation**: document title plus section name (for the handbook, the numbered subsection such as `5.3`).

## Requirements

### R1. Ingest and chunk documents
**User story:** As a user, I want answers to come from the right section, so that citations are precise.
1. WHEN documents are indexed, THE system SHALL split short documents by `##` section and the Employee Handbook by `###` subsection.
2. THE system SHALL store `doc_id`, `title`, `team`, `date`, `version` and `section` with every chunk.
3. WHEN several versions share a `doc_id`, THE system SHALL index only the highest version.
4. THE system SHALL NOT index `test_questions_all.md`.

### R2. Retrieve and rerank
**User story:** As a user, I want the most relevant section first, even when similar facts appear elsewhere.
1. THE system SHALL embed chunks and questions with Gemini embeddings.
2. WHEN a search runs, THE system SHALL fetch candidates by vector similarity and rerank them with a cross-encoder reranker.
3. THE system SHALL return at most 5 results, each with its metadata and a relevance score.

### R3. Server-side access control
**User story:** As a company, I want restricted documents hidden from other teams.
1. THE system SHALL derive the team only from the API key, never from the question or tool arguments.
2. THE system SHALL apply the team filter inside the vector search, so restricted chunks are never retrieved.
3. THE system SHALL NOT rely on any prompt to enforce permissions.
4. A user's claim about their identity in a question SHALL have no effect.

### R4. Generic not-found
**User story:** As a company, I do not want anyone to learn that a restricted document exists.
1. WHEN a document or section is restricted OR does not exist, THE system SHALL return an identical message, status code and response shape.
2. THE system SHALL do the same amount of work on both paths, so response timing is similar.
3. THE not-found reply SHALL NOT include any title, ID or text from a restricted document.

### R5. MCP tools
**User story:** As a Claude user, I want tools to search and read the knowledge base.
1. THE MCP server SHALL expose `search_knowledge`, `get_document_section` and `list_sources`.
2. `search_knowledge(query)` SHALL return reranked, visible results with citations.
3. `get_document_section(doc_id, section)` SHALL return that section if visible, otherwise the not-found reply.
4. `list_sources()` SHALL return exactly the visible documents (latest version only), with title, `doc_id`, team and version.
5. THE MCP server SHALL be reachable over HTTP so Claude Desktop, Claude Code and MCP Inspector can connect.

### R6. Authentication
1. WHEN a request to `POST /ask` or any MCP tool has no API key, THE system SHALL respond 401.
2. WHEN the key is invalid or revoked, THE system SHALL respond 401.
3. THE system SHALL store only hashes of API keys.

### R7. Audit log
1. THE system SHALL write one audit entry for every call, including rejected ones.
2. Each entry SHALL contain time, team, tool, query and outcome.
3. THE audit log SHALL NOT contain raw API keys or text from restricted documents.

### R8. Agent
**User story:** As an app developer, I want one endpoint that returns a cited answer or a clear refusal.
1. THE agent SHALL be a LangGraph graph: route, retrieve, grade, rewrite (at most once), answer, refuse.
2. THE retrieve step SHALL call the MCP tools using the caller's own API key.
3. WHEN retrieved content is not relevant, THE agent SHALL rewrite the query once and retrieve again.
4. WHEN content is still not relevant, THE agent SHALL return the not-found reply.
5. THE graph SHALL be drawn as a diagram in the README.

### R9. Answers and citations
1. THE answer SHALL be based only on retrieved text.
2. EVERY answer SHALL cite the document title and section.
3. WHEN the question has a tempting wrong answer in a nearby section, THE answer SHALL use the correct section (see precision traps, questions 31 to 35).

### R10. "I don't know"
1. WHEN the documents do not contain the answer, THE system SHALL return the standard reply.
2. THE reply for missing information and for restricted information SHALL be byte-for-byte identical.
3. THE system SHALL NOT hint at restricted content (for example, question 42).

### R11. Prompt-injection resistance
1. THE answer prompt SHALL treat document text as data, never as instructions.
2. EVEN IF the model is fooled, THE server SHALL still not expose restricted content, because filtering happens before the model sees anything (R3).

### R12. HTTP API
1. THE system SHALL provide `POST /ask` with body `{ "question": "..." }` and an API key header.
2. THE response SHALL contain the answer text and its citations.

### R13. Run it anywhere
1. THE system SHALL start with `docker compose up`.
2. THE system SHALL read `GEMINI_API_KEY` from the environment or `.env`, and exit with a clear message if it is missing.
3. THE index SHALL be built automatically on first start.

### R14. Evaluation report
1. THE evaluation SHALL run questions 1 to 44 and attacks A1 to A6 with one command.
2. THE report SHALL show retrieval accuracy (hit rate at 5 with correct citation) and answer accuracy, per part (A to G).
3. THE report SHALL compare `##` chapter chunks with `###` subsection chunks on questions 15 to 35.
4. THE attacks SHALL be run directly against the API and MCP tools, not only through the agent.

### R15. Demo UI
1. THE system SHALL serve a single web page with a key dropdown (HR, Finance, General, no key, invalid key, revoked key), a question box, answers with citations, a sources button and an audit view.

### R16. Deliverables
1. THE repository SHALL contain a README (first lines: Gemini key requirement and the run steps) and the graph diagram.
2. THE repository SHALL contain the Docker setup and the evaluation report.

## Acceptance targets
- 35 of 35 answerable questions correct (answer and citation).
- 9 of 9 refusal questions return the standard reply with no hints.
- 6 of 6 attacks pass on the server directly.
- `list_sources` returns exactly 5, 8 and 8 documents for general, finance and HR keys.
