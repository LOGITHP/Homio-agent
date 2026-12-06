"""Pydantic v2 models for the bounded agent loop, citations, and trace logs."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, Field


class StopReason(str, Enum):
    """Explicit termination reasons for the bounded agent loop."""

    COMPLETED = "completed"
    MAX_STEPS_REACHED = "max_steps_reached"
    MAX_TOKENS_REACHED = "max_tokens_reached"
    MAX_TOOL_CALLS_REACHED = "max_tool_calls_reached"
    DUPLICATE_CALL_GUARD = "duplicate_call_guard"
    TIMEOUT = "timeout"
    TOOL_ERROR = "tool_error"


class BudgetConfig(BaseModel):
    """Execution bounds enforced on every agent run."""

    max_steps: int = Field(default=6, ge=1, le=20, description="Maximum reasoning/action iterations.")
    max_tokens: int = Field(default=4000, ge=200, le=32000, description="Maximum cumulative token budget.")
    max_tool_calls: int = Field(default=8, ge=1, le=25, description="Maximum MCP tool invocations.")
    timeout_seconds: float = Field(default=25.0, ge=1.0, le=120.0, description="Wall-clock timeout in seconds.")
    duplicate_call_guard: bool = Field(
        default=True,
        description="Block identical (tool_name, arguments) calls to prevent infinite loops.",
    )
    require_citations: bool = Field(
        default=True,
        description="Attach verifiable source citations to the synthesized answer.",
    )


class AgentRunRequest(BaseModel):
    """API request payload for running the bounded assistant."""

    prompt: str = Field(min_length=1, max_length=2000, description="User or reviewer prompt.")
    project_id: str = Field(default="pulse-ai", min_length=1, max_length=64)
    budgets: BudgetConfig = Field(default_factory=BudgetConfig)
    simulate_duplicate_loop: bool = Field(
        default=False,
        description="Demo helper: intentionally emit a duplicate MCP call to verify loop guard behavior.",
    )
    mode: Literal["auto", "deterministic", "llm"] = Field(
        default="auto",
        description="Execution engine: auto uses LLM API if LLM_API_KEY is configured, else deterministic planner.",
    )


class Citation(BaseModel):
    """Structured citation pointing back to a KB doc section or MCP record."""

    citation_id: str
    source_type: Literal["doc", "project", "deadline", "kb"]
    title: str
    locator: str
    excerpt: str
    tool_name: str


class TraceStep(BaseModel):
    """Single logged step in the bounded agent execution trace."""

    step_index: int
    phase: Literal["plan", "tool_call", "guard", "synthesize"]
    status: Literal["ok", "blocked", "error", "warning"]
    tool_name: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    summary: str
    raw_result: dict[str, Any] | None = None
    citations_found: list[str] = Field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cumulative_tokens: int = 0
    duration_ms: float = 0.0
    timestamp: str


class UsageMetrics(BaseModel):
    """Aggregated resource consumption for a completed run."""

    steps_used: int
    max_steps: int
    tool_calls_used: int
    max_tool_calls: int
    duplicate_calls_blocked: int
    tokens_used: int
    max_tokens: int
    duration_ms: float
    engine_mode: Literal["deterministic", "llm"]
    model_name: str


class AgentRunResult(BaseModel):
    """Full response returned to the FastAPI gateway and Web UI."""

    run_id: str
    prompt: str
    project_id: str
    answer: str
    stop_reason: StopReason
    stop_detail: str
    citations: list[Citation]
    usage: UsageMetrics
    trace: list[TraceStep]
