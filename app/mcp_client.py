"""Async MCP client bridge communicating with app.mcp_server over stdio."""

from __future__ import annotations

import json
import os
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, AsyncIterator

from mcp import ClientSession, StdioServerParameters, stdio_client

from app.config import BASE_DIR


class MCPToolExecutionError(RuntimeError):
    """Raised when an MCP tool call fails or returns an error payload."""


@dataclass(frozen=True)
class MCPToolSpec:
    """Normalized MCP tool schema for planner/UI consumption."""

    name: str
    title: str | None
    description: str
    input_schema: dict[str, Any]


class MCPToolSession:
    """Thin wrapper around an active mcp.ClientSession."""

    def __init__(self, session: ClientSession) -> None:
        self._session = session
        self._tools_cache: list[MCPToolSpec] | None = None

    async def list_tools(self) -> list[MCPToolSpec]:
        if self._tools_cache is not None:
            return self._tools_cache
        result = await self._session.list_tools()
        specs = [
            MCPToolSpec(
                name=t.name,
                title=t.title,
                description=t.description or "",
                input_schema=t.input_schema or {"type": "object", "properties": {}},
            )
            for t in result.tools
        ]
        self._tools_cache = specs
        return specs

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        result = await self._session.call_tool(name=name, arguments=arguments or {})

        if getattr(result, "is_error", False):
            err_text = _extract_text(result.content) or f"MCP tool '{name}' returned an error."
            raise MCPToolExecutionError(err_text)

        structured = getattr(result, "structured_content", None)
        if isinstance(structured, dict):
            return structured

        text = _extract_text(result.content)
        if not text:
            return {}
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except json.JSONDecodeError:
            return {"text": text}


def _extract_text(content: list[Any] | None) -> str:
    if not content:
        return ""
    parts: list[str] = []
    for block in content:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
    return "\n".join(parts).strip()


@asynccontextmanager
async def open_mcp_stdio_session(
    working_dir: Path | None = None,
) -> AsyncIterator[MCPToolSession]:
    """Spawn `python -m app.mcp_server` over stdio and yield an initialized MCPToolSession."""
    cwd = str(working_dir or BASE_DIR)
    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("PYTHONUTF8", "1")
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{cwd}{os.pathsep}{existing_pp}" if existing_pp else cwd

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server", "--transport", "stdio"],
        env=env,
        cwd=cwd,
    )

    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            yield MCPToolSession(session)
