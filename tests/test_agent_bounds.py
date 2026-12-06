"""Tests verifying bounded agent execution, guards, and stop reasons."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.agent.models import AgentRunRequest, BudgetConfig, StopReason
from app.agent.runner import BoundedAgentRunner
from app.mcp_client import MCPToolExecutionError, MCPToolSpec, open_mcp_stdio_session


class FakeSlowOrErrorSession:
    """Mock MCPToolSession for testing timeout and error handling deterministically."""

    def __init__(self, mode: str) -> None:
        self.mode = mode

    async def list_tools(self) -> list[MCPToolSpec]:
        return [
            MCPToolSpec(
                name="validate_submission",
                title="Validate",
                description="Validate submission",
                input_schema={"type": "object", "properties": {"project_id": {"type": "string"}}},
            )
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        _ = (name, arguments)
        if self.mode == "slow":
            await asyncio.sleep(2.5)
            return {}
        raise MCPToolExecutionError("Simulated MCP backend failure")


@pytest.mark.asyncio
async def test_agent_completes_with_citations() -> None:
    runner = BoundedAgentRunner()
    async with open_mcp_stdio_session() as session:
        result = await runner.run(
            AgentRunRequest(
                prompt="Check what's missing before submitting PulseAI.",
                project_id="pulse-ai",
                budgets=BudgetConfig(max_steps=6, max_tokens=4000, max_tool_calls=8),
            ),
            mcp_session=session,
        )

    assert result.stop_reason == StopReason.COMPLETED
    assert result.usage.steps_used <= 6
    assert result.usage.tool_calls_used >= 2
    assert len(result.citations) >= 2
    assert "pulse-ai" in result.answer.lower()
    assert "[submission:pulse-ai]" in result.answer


@pytest.mark.asyncio
async def test_agent_enforces_max_steps() -> None:
    runner = BoundedAgentRunner()
    async with open_mcp_stdio_session() as session:
        result = await runner.run(
            AgentRunRequest(
                prompt="Check what's missing before submitting PulseAI.",
                project_id="pulse-ai",
                budgets=BudgetConfig(max_steps=2, max_tokens=4000, max_tool_calls=8),
            ),
            mcp_session=session,
        )

    assert result.stop_reason == StopReason.MAX_STEPS_REACHED
    assert result.usage.steps_used == 2
    assert any(step.phase == "guard" and step.status == "blocked" for step in result.trace)
    assert "max_steps_reached" in result.answer


@pytest.mark.asyncio
async def test_agent_enforces_max_tokens() -> None:
    runner = BoundedAgentRunner()
    async with open_mcp_stdio_session() as session:
        result = await runner.run(
            AgentRunRequest(
                prompt="Check what's missing before submitting PulseAI.",
                project_id="pulse-ai",
                budgets=BudgetConfig(max_steps=6, max_tokens=200, max_tool_calls=8),
            ),
            mcp_session=session,
        )

    assert result.stop_reason == StopReason.MAX_TOKENS_REACHED
    assert result.usage.tokens_used >= 200


@pytest.mark.asyncio
async def test_agent_enforces_max_tool_calls() -> None:
    runner = BoundedAgentRunner()
    async with open_mcp_stdio_session() as session:
        result = await runner.run(
            AgentRunRequest(
                prompt="Check what's missing before submitting PulseAI.",
                project_id="pulse-ai",
                budgets=BudgetConfig(max_steps=6, max_tokens=4000, max_tool_calls=1),
            ),
            mcp_session=session,
        )

    assert result.stop_reason == StopReason.MAX_TOOL_CALLS_REACHED
    assert result.usage.tool_calls_used == 1


@pytest.mark.asyncio
async def test_agent_blocks_duplicate_tool_call() -> None:
    runner = BoundedAgentRunner()
    async with open_mcp_stdio_session() as session:
        result = await runner.run(
            AgentRunRequest(
                prompt="Check PulseAI readiness.",
                project_id="pulse-ai",
                simulate_duplicate_loop=True,
                budgets=BudgetConfig(max_steps=6, max_tokens=4000, duplicate_call_guard=True),
            ),
            mcp_session=session,
        )

    assert result.stop_reason == StopReason.DUPLICATE_CALL_GUARD
    assert result.usage.duplicate_calls_blocked == 1
    assert result.usage.tool_calls_used == 1


@pytest.mark.asyncio
async def test_agent_handles_tool_error_and_timeout() -> None:
    runner = BoundedAgentRunner()

    err_res = await runner.run(
        AgentRunRequest(prompt="Check PulseAI readiness.", project_id="pulse-ai"),
        mcp_session=FakeSlowOrErrorSession("error"),  # type: ignore[arg-type]
    )
    assert err_res.stop_reason == StopReason.TOOL_ERROR
    assert any(step.status == "error" for step in err_res.trace)

    timeout_res = await runner.run(
        AgentRunRequest(
            prompt="Check PulseAI readiness.",
            project_id="pulse-ai",
            budgets=BudgetConfig(timeout_seconds=1.0),
        ),
        mcp_session=FakeSlowOrErrorSession("slow"),  # type: ignore[arg-type]
    )
    assert timeout_res.stop_reason == StopReason.TIMEOUT
