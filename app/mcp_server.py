"""Official MCP Python SDK server exposing deterministic hackathon KB & readiness tools."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from app.config import get_settings
from app.kb import HackathonKnowledgeBase


READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


def create_mcp_server(data_dir: Path | None = None) -> MCPServer:
    """Create and configure the Hackathon Knowledge Base MCP server."""
    settings = get_settings()
    kb = HackathonKnowledgeBase(data_dir=data_dir or settings.data_dir)

    server = MCPServer(
        name="hackathon_kb_mcp",
        title="Hackathon Knowledge Base & Readiness MCP Server",
        description=(
            "Deterministic read-only tools for inspecting hackathon docs, checklists, "
            "deadlines, and project submission readiness."
        ),
        version="0.1.0",
    )

    @server.tool(
        name="list_guides",
        title="List Project Guides",
        description=(
            "List available project docs, setup guides, hackathon rules, and judging rubrics "
            "with section anchors and line ranges."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_guides(
        category: Annotated[
            Literal["rules", "submission", "setup", "judging", "architecture"] | None,
            Field(description="Optional category filter."),
        ] = None,
        limit: Annotated[
            int,
            Field(description="Maximum number of guides to return.", ge=1, le=50),
        ] = 20,
        offset: Annotated[
            int,
            Field(description="Number of guides to skip for pagination.", ge=0),
        ] = 0,
    ) -> dict[str, Any]:
        return kb.list_guides(category=category, limit=limit, offset=offset)

    @server.tool(
        name="search_docs",
        title="Search Documentation & Knowledge Base",
        description=(
            "Search project docs, setup steps, rules, and rubrics by keyword or phrase. "
            "Returns ranked sections with citation IDs and line ranges."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def search_docs(
        query: Annotated[
            str,
            Field(description="Search query (e.g. 'setup steps', 'license', 'demo video').", min_length=1, max_length=200),
        ],
        category: Annotated[
            Literal["rules", "submission", "setup", "judging", "architecture"] | None,
            Field(description="Optional category filter."),
        ] = None,
        top_k: Annotated[
            int,
            Field(description="Maximum ranked sections to return.", ge=1, le=10),
        ] = 5,
    ) -> dict[str, Any]:
        return kb.search_docs(query=query, category=category, top_k=top_k)

    @server.tool(
        name="read_doc",
        title="Read Document Section",
        description=(
            "Read the full markdown content of a guide by doc_id, or a specific section by anchor."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def read_doc(
        doc_id: Annotated[
            str,
            Field(description="Document ID such as 'project-setup', 'submission-guide', or 'hackathon-rules'.", min_length=1),
        ],
        section_anchor: Annotated[
            str | None,
            Field(description="Optional section anchor slug from list_guides or search_docs."),
        ] = None,
    ) -> dict[str, Any]:
        return kb.read_doc(doc_id=doc_id, section_anchor=section_anchor)

    @server.tool(
        name="get_checklist",
        title="Get Project Task Checklist",
        description=(
            "Retrieve a hackathon team's task and submission checklist, optionally filtered by status or category."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_checklist(
        project_id: Annotated[
            str,
            Field(description="Project ID such as 'pulse-ai', 'greenroute', or 'campus-copilot'.", min_length=1),
        ],
        status: Annotated[
            Literal["done", "pending", "blocked"] | None,
            Field(description="Optional checklist item status filter."),
        ] = None,
        category: Annotated[
            Literal["technical", "submission", "admin", "deployment"] | None,
            Field(description="Optional checklist category filter."),
        ] = None,
    ) -> dict[str, Any]:
        return kb.get_checklist(project_id=project_id, status=status, category=category)

    @server.tool(
        name="check_deadlines",
        title="Check Hackathon Deadlines",
        description=(
            "Check hackathon milestones, freeze cutoffs, and remaining time against a reference UTC timestamp."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def check_deadlines(
        reference_time: Annotated[
            str | None,
            Field(description="Optional ISO-8601 UTC timestamp (defaults to hackathon simulation clock)."),
        ] = None,
        category: Annotated[
            Literal["registration", "checkpoint", "submission", "judging"] | None,
            Field(description="Optional milestone category filter."),
        ] = None,
    ) -> dict[str, Any]:
        return kb.check_deadlines(reference_time=reference_time, category=category)

    @server.tool(
        name="validate_submission",
        title="Validate Project Submission Readiness",
        description=(
            "Deterministically validate a project's required submission artifacts, blockers, warnings, "
            "open tasks, and overall readiness score against hackathon rules."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def validate_submission(
        project_id: Annotated[
            str,
            Field(description="Project ID such as 'pulse-ai', 'greenroute', or 'campus-copilot'.", min_length=1),
        ],
    ) -> dict[str, Any]:
        return kb.validate_submission(project_id=project_id)

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Hackathon KB MCP Server.")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http", "sse"],
        default="stdio",
        help="MCP transport to serve.",
    )
    args = parser.parse_args()
    server = create_mcp_server()
    server.run(transport=args.transport)


if __name__ == "__main__":
    main()
