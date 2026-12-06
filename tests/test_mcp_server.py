"""Integration tests for the official MCP stdio server and client bridge."""

import pytest

from app.mcp_client import MCPToolExecutionError, open_mcp_stdio_session


@pytest.mark.asyncio
async def test_mcp_stdio_roundtrip() -> None:
    async with open_mcp_stdio_session() as session:
        tools = await session.list_tools()
        tool_names = {t.name for t in tools}
        assert tool_names == {
            "list_guides",
            "search_docs",
            "read_doc",
            "get_checklist",
            "check_deadlines",
            "validate_submission",
        }

        res = await session.call_tool("validate_submission", {"project_id": "pulse-ai"})
        assert res["project_id"] == "pulse-ai"
        assert res["ready_to_submit"] is False
        assert res["citation_id"] == "submission:pulse-ai"

        search_res = await session.call_tool("search_docs", {"query": "code freeze", "top_k": 2})
        assert search_res["total_matches"] >= 1


@pytest.mark.asyncio
async def test_mcp_stdio_error_propagates_cleanly() -> None:
    async with open_mcp_stdio_session() as session:
        with pytest.raises(MCPToolExecutionError):
            await session.call_tool("validate_submission", {"project_id": "unknown-project"})
