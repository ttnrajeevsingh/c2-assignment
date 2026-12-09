# Structure and style

```
app/
  core/    chunking, indexing, search, auth, audit (shared by MCP and API)
  mcp/     MCP server, 3 tools
  agent/   LangGraph graph
  api/     FastAPI /ask + static UI
eval/      runs the 44 questions + 6 attacks, writes the report
sample_docs/   data to index
```

## Code style (beginner-friendly Python)
- Write it like a careful beginner would: one step per line, clear variable names, short comments that say why.
- Use plain `for` loops and `if` statements. No nested comprehensions, no `{**a, "b": c}` unpacking tricks, no walrus, no clever one-liners.
- No type hints and no decorators unless a library needs them.
- Small functions. A function should fit on one screen and do one thing.

## Principles
- Simple, readable code. Smallest change that works.
- No abstractions, wrappers or patterns until they are really needed.
- Reuse existing code. Follow existing patterns. Do not refactor unrelated code.
- Small functions. No hypothetical future features.
- Build in this order: chunking -> embed/search -> auth + audit -> MCP -> agent -> /ask + Docker -> eval -> UI -> README.
- Do not add unit tests unless asked. The eval runner is the check.
