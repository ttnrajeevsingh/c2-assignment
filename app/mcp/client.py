"""Small helper to call our MCP tools over HTTP with an API key.
Used by the agent (with the caller's own key) and by the attack tests."""

import asyncio
import json
import os

from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

MCP_URL = os.environ.get("MCP_URL", "http://127.0.0.1:8000/mcp")


async def call_tool_async(api_key, tool_name, arguments):
    http_client = create_mcp_http_client(headers={"X-API-Key": api_key})
    transport = streamable_http_client(MCP_URL, http_client=http_client)
    async with http_client:
        async with Client(transport) as client:
            result = await client.call_tool(tool_name, arguments)
    # The tool's dict arrives as JSON text in the first content item
    return json.loads(result.content[0].text)


def call_tool(api_key, tool_name, arguments=None):
    """Call one MCP tool and return its result as a dict."""
    if arguments is None:
        arguments = {}
    return asyncio.run(call_tool_async(api_key, tool_name, arguments))
