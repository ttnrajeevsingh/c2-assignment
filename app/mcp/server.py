"""MCP server with three tools: search_knowledge, get_document_section, list_sources.
It is served by the main app at /mcp (see app/api/server.py).

Security, in two layers:
1. Before any MCP request runs, check_api_key() rejects a missing, wrong or revoked
   key with HTTP 401.
2. Inside each tool, the team is looked up again from the key in the request header.
   Tools never accept a team as an argument, so a caller cannot choose their team.
"""

from mcp.server.mcpserver import Context, MCPServer
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from app.core import knowledge
from app.core.audit import log_call
from app.core.auth import get_document_team, read_api_key

mcp = MCPServer(name="secure-knowledge-assistant")


def team_from_request(ctx):
    return get_document_team(read_api_key(ctx.headers))


def outcome_of(result):
    if result["found"]:
        return "ok"
    return "not_found"


# Note: the type hints (query: str, -> dict) are needed here. The MCP library reads
# them to tell clients what arguments each tool takes.

@mcp.tool()
def search_knowledge(query: str, ctx: Context) -> dict:
    """Search the company documents you are allowed to see.
    Returns up to 5 matching sections. Each result has doc_id, title, section,
    section_id, version, date and text. Cite the title and section in your answer."""
    team = team_from_request(ctx)
    result = knowledge.search_knowledge(team, query)
    log_call(team, "search_knowledge", query, outcome_of(result))
    return result


@mcp.tool()
def get_document_section(doc_id: str, section: str, ctx: Context) -> dict:
    """Read one full section of a document.
    doc_id comes from search_knowledge or list_sources. section can be the section_id
    (for example 'band-structure'), the heading, or a handbook number such as '5.3'."""
    team = team_from_request(ctx)
    result = knowledge.get_document_section(team, doc_id, section)
    log_call(team, "get_document_section", doc_id + " / " + section, outcome_of(result))
    return result


@mcp.tool()
def list_sources(ctx: Context) -> dict:
    """List the documents you are allowed to see (latest version of each)."""
    team = team_from_request(ctx)
    result = knowledge.list_sources(team)
    log_call(team, "list_sources", "", "ok")
    return result


def check_api_key(app):
    """Wrap the MCP web app: every request to /mcp needs a valid key, otherwise 401.
    This is plain ASGI: 'scope' describes the request, 'receive' and 'send' move data."""

    async def app_with_key_check(scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/mcp"):
            headers = Headers(scope=scope)
            if get_document_team(read_api_key(headers)) is None:
                log_call(None, "mcp", "", "unauthorized")
                response = JSONResponse({"error": "unauthorized"}, status_code=401)
                await response(scope, receive, send)
                return
        await app(scope, receive, send)

    return app_with_key_check


def create_mcp_app():
    """The MCP web app at /mcp, protected by the key check.
    stateless + JSON: every request stands alone, which is simple for the agent and tests."""
    mcp_app = mcp.streamable_http_app(stateless_http=True, json_response=True,
                                      streamable_http_path="/mcp")
    return check_api_key(mcp_app)
