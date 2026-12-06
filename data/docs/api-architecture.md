# System Architecture Reference

## Three-Layer Design
The assistant separates deterministic knowledge access from bounded reasoning:

1. **MCP Server Layer (`app/mcp_server.py`)**:
   - Exposes read-only, deterministic tools using the official `mcp` Python SDK (`FastMCP`).
   - Tools: `list_guides`, `search_docs`, `read_doc`, `get_checklist`, `check_deadlines`, `validate_submission`.
   - Runs over `stdio` transport so the agent backend communicates via a genuine `ClientSession`.

2. **Bounded Agent Loop (`app/agent/`)**:
   - Orchestrates tool discovery, planning, execution, and citation synthesis.
   - Enforces hard stops before exceeding `max_steps`, `max_tokens`, `max_tool_calls`, or `timeout_seconds`.
   - Tracks canonical hashes of `(tool_name, args)` to block duplicate calls.
   - Produces a structured `AgentRunResult` containing `answer`, `citations`, `stop_reason`, `usage`, and `trace`.

3. **FastAPI Gateway & Web Demo UI (`app/main.py` & `frontend/`)**:
   - Exposes `/api/agent/run`, `/api/presets`, `/api/projects`, `/api/kb`, `/api/mcp/tools`, and `/api/health`.
   - Serves the single-page Reviewer Workbench UI for inspecting answers, clickable citations, budget meters, and step-by-step tool traces.
