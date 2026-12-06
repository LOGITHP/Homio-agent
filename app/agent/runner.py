"""Bounded agent loop executing against the MCP server with trace logging."""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from app.agent.budgets import BudgetTracker, estimate_tokens
from app.agent.models import (
    AgentRunRequest,
    AgentRunResult,
    Citation,
    StopReason,
    TraceStep,
    UsageMetrics,
)
from app.agent.planner import (
    DeterministicPlanner,
    LLMPlanner,
    extract_citations,
    synthesize_grounded_answer,
)
from app.config import Settings, get_settings
from app.mcp_client import MCPToolExecutionError, MCPToolSession, open_mcp_stdio_session


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class BoundedAgentRunner:
    """Executes the bounded MCP tool-calling loop and captures structured traces."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def run(
        self,
        request: AgentRunRequest,
        mcp_session: MCPToolSession | None = None,
    ) -> AgentRunResult:
        """Run the bounded loop using an active MCP session or a fresh stdio MCP session."""
        if mcp_session is not None:
            return await self._run_with_session(request, mcp_session)

        async with open_mcp_stdio_session() as session:
            return await self._run_with_session(request, session)

    async def _run_with_session(
        self,
        request: AgentRunRequest,
        session: MCPToolSession,
    ) -> AgentRunResult:
        run_id = uuid.uuid4().hex[:12]
        tracker = BudgetTracker(request.budgets)
        trace: list[TraceStep] = []
        observations: list[dict[str, Any]] = []
        citations_by_id: dict[str, Citation] = {}

        tools = await session.list_tools()

        use_llm = (
            request.mode == "llm"
            or (request.mode == "auto" and bool(self.settings.llm_api_key))
        )
        if use_llm and not self.settings.llm_api_key:
            raise ValueError("LLM mode requested, but LLM_API_KEY is not configured.")

        engine_mode = "llm" if use_llm else "deterministic"
        model_name = self.settings.llm_model if use_llm else "deterministic-planner-v1"

        planner: DeterministicPlanner | LLMPlanner
        if use_llm:
            planner = LLMPlanner(
                settings=self.settings,
                prompt=request.prompt,
                project_id=request.project_id,
                require_citations=request.budgets.require_citations,
            )
        else:
            planner = DeterministicPlanner(
                prompt=request.prompt,
                project_id=request.project_id,
                simulate_duplicate_loop=request.simulate_duplicate_loop,
            )

        stop_reason = StopReason.COMPLETED
        stop_detail = "Assistant completed within all configured budgets."
        final_answer: str | None = None

        while True:
            pre_step_stop = tracker.check_before_step()
            if pre_step_stop is not None:
                stop_reason, stop_detail = pre_step_stop
                trace.append(
                    TraceStep(
                        step_index=tracker.steps_used + 1,
                        phase="guard",
                        status="blocked",
                        summary=stop_detail,
                        cumulative_tokens=tracker.tokens_used,
                        timestamp=_utc_now_iso(),
                    )
                )
                break

            tracker.steps_used += 1
            step_idx = tracker.steps_used
            step_t0 = time.monotonic()

            try:
                action = await asyncio.wait_for(
                    planner.next_action(observations=observations, tools=tools),
                    timeout=tracker.remaining_seconds(),
                )
            except asyncio.TimeoutError:
                stop_reason = StopReason.TIMEOUT
                stop_detail = f"Planner timed out after {request.budgets.timeout_seconds}s."
                trace.append(
                    TraceStep(
                        step_index=step_idx,
                        phase="guard",
                        status="error",
                        summary=stop_detail,
                        cumulative_tokens=tracker.tokens_used,
                        duration_ms=round((time.monotonic() - step_t0) * 1000, 2),
                        timestamp=_utc_now_iso(),
                    )
                )
                break
            except Exception as exc:
                stop_reason = StopReason.TOOL_ERROR
                stop_detail = f"Planner error: {exc}"
                trace.append(
                    TraceStep(
                        step_index=step_idx,
                        phase="plan",
                        status="error",
                        summary=stop_detail,
                        cumulative_tokens=tracker.tokens_used,
                        duration_ms=round((time.monotonic() - step_t0) * 1000, 2),
                        timestamp=_utc_now_iso(),
                    )
                )
                break

            token_stop = tracker.record_tokens(action.prompt_tokens, action.completion_tokens)
            if token_stop is not None and action.kind == "tool_call":
                stop_reason, stop_detail = token_stop
                trace.append(
                    TraceStep(
                        step_index=step_idx,
                        phase="guard",
                        status="blocked",
                        tool_name=action.tool_name,
                        arguments=action.arguments or {},
                        summary=stop_detail,
                        prompt_tokens=action.prompt_tokens,
                        completion_tokens=action.completion_tokens,
                        cumulative_tokens=tracker.tokens_used,
                        duration_ms=round((time.monotonic() - step_t0) * 1000, 2),
                        timestamp=_utc_now_iso(),
                    )
                )
                break

            if action.kind == "final":
                final_answer = action.answer or ""
                stop_reason = StopReason.COMPLETED
                stop_detail = (
                    f"Completed cleanly in {tracker.steps_used} step(s), "
                    f"{tracker.tool_calls_used} tool call(s), {tracker.tokens_used} tokens."
                )
                trace.append(
                    TraceStep(
                        step_index=step_idx,
                        phase="synthesize",
                        status="ok",
                        summary=action.rationale,
                        citations_found=list(citations_by_id.keys()),
                        prompt_tokens=action.prompt_tokens,
                        completion_tokens=action.completion_tokens,
                        cumulative_tokens=tracker.tokens_used,
                        duration_ms=round((time.monotonic() - step_t0) * 1000, 2),
                        timestamp=_utc_now_iso(),
                    )
                )
                break

            tool_name = action.tool_name or ""
            arguments = action.arguments or {}

            guard_stop = tracker.check_before_tool_call(tool_name, arguments)
            if guard_stop is not None:
                stop_reason, stop_detail = guard_stop
                trace.append(
                    TraceStep(
                        step_index=step_idx,
                        phase="guard",
                        status="blocked",
                        tool_name=tool_name,
                        arguments=arguments,
                        summary=stop_detail,
                        prompt_tokens=action.prompt_tokens,
                        completion_tokens=action.completion_tokens,
                        cumulative_tokens=tracker.tokens_used,
                        duration_ms=round((time.monotonic() - step_t0) * 1000, 2),
                        timestamp=_utc_now_iso(),
                    )
                )
                break

            tracker.tool_calls_used += 1
            try:
                tool_result = await asyncio.wait_for(
                    session.call_tool(tool_name, arguments),
                    timeout=tracker.remaining_seconds(),
                )
            except asyncio.TimeoutError:
                stop_reason = StopReason.TIMEOUT
                stop_detail = f"MCP tool '{tool_name}' timed out (limit: {request.budgets.timeout_seconds}s)."
                trace.append(
                    TraceStep(
                        step_index=step_idx,
                        phase="tool_call",
                        status="error",
                        tool_name=tool_name,
                        arguments=arguments,
                        summary=stop_detail,
                        prompt_tokens=action.prompt_tokens,
                        completion_tokens=action.completion_tokens,
                        cumulative_tokens=tracker.tokens_used,
                        duration_ms=round((time.monotonic() - step_t0) * 1000, 2),
                        timestamp=_utc_now_iso(),
                    )
                )
                break
            except (MCPToolExecutionError, Exception) as exc:
                stop_reason = StopReason.TOOL_ERROR
                stop_detail = f"MCP tool '{tool_name}' failed: {exc}"
                trace.append(
                    TraceStep(
                        step_index=step_idx,
                        phase="tool_call",
                        status="error",
                        tool_name=tool_name,
                        arguments=arguments,
                        summary=stop_detail,
                        prompt_tokens=action.prompt_tokens,
                        completion_tokens=action.completion_tokens,
                        cumulative_tokens=tracker.tokens_used,
                        duration_ms=round((time.monotonic() - step_t0) * 1000, 2),
                        timestamp=_utc_now_iso(),
                    )
                )
                break

            result_tokens = estimate_tokens(tool_result)
            post_tool_token_stop = tracker.record_tokens(result_tokens, 0)

            extracted = extract_citations(tool_name, tool_result)
            for cit in extracted:
                citations_by_id[cit.citation_id] = cit

            observations.append(
                {
                    "tool_name": tool_name,
                    "arguments": arguments,
                    "result": tool_result,
                }
            )

            if isinstance(planner, LLMPlanner):
                # Link result back into conversation for next LLM turn
                last_msg = planner.messages[-1]
                tc_id = (last_msg.get("tool_calls") or [{}])[0].get("id", f"call_{step_idx}")
                planner.append_tool_result(tc_id, tool_name, tool_result)

            trace.append(
                TraceStep(
                    step_index=step_idx,
                    phase="tool_call",
                    status="ok",
                    tool_name=tool_name,
                    arguments=arguments,
                    summary=action.rationale,
                    raw_result=tool_result,
                    citations_found=[c.citation_id for c in extracted],
                    prompt_tokens=action.prompt_tokens + result_tokens,
                    completion_tokens=action.completion_tokens,
                    cumulative_tokens=tracker.tokens_used,
                    duration_ms=round((time.monotonic() - step_t0) * 1000, 2),
                    timestamp=_utc_now_iso(),
                )
            )

            if post_tool_token_stop is not None:
                stop_reason, stop_detail = post_tool_token_stop
                trace.append(
                    TraceStep(
                        step_index=step_idx,
                        phase="guard",
                        status="blocked",
                        summary=stop_detail,
                        cumulative_tokens=tracker.tokens_used,
                        timestamp=_utc_now_iso(),
                    )
                )
                break

        if final_answer is None:
            final_answer = synthesize_grounded_answer(
                prompt=request.prompt,
                observations=observations,
                stop_reason=stop_reason,
                require_citations=request.budgets.require_citations,
            )

        total_ms = round(tracker.elapsed_seconds() * 1000, 2)
        return AgentRunResult(
            run_id=run_id,
            prompt=request.prompt,
            project_id=request.project_id,
            answer=final_answer,
            stop_reason=stop_reason,
            stop_detail=stop_detail,
            citations=list(citations_by_id.values()),
            usage=UsageMetrics(
                steps_used=tracker.steps_used,
                max_steps=request.budgets.max_steps,
                tool_calls_used=tracker.tool_calls_used,
                max_tool_calls=request.budgets.max_tool_calls,
                duplicate_calls_blocked=tracker.duplicate_calls_blocked,
                tokens_used=tracker.tokens_used,
                max_tokens=request.budgets.max_tokens,
                duration_ms=total_ms,
                engine_mode=engine_mode,
                model_name=model_name,
            ),
            trace=trace,
        )
