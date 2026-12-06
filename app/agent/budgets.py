"""Budget enforcement, token estimation, and duplicate-call guards."""

from __future__ import annotations

import hashlib
import json
import math
import time
from typing import Any

from app.agent.models import BudgetConfig, StopReason


def estimate_tokens(payload: Any) -> int:
    """Deterministic ~4 chars/token estimator for prompt & tool payloads."""
    if payload is None:
        return 0
    if isinstance(payload, str):
        text = payload
    else:
        text = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return max(1, math.ceil(len(text) / 4))


def canonical_call_signature(tool_name: str, arguments: dict[str, Any]) -> str:
    """Return a stable SHA-256 signature for (tool_name, canonical_arguments)."""
    canonical = json.dumps(
        {"tool": tool_name, "args": arguments or {}},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class BudgetTracker:
    """Stateful guard enforcing step, token, tool-call, timeout, and duplicate bounds."""

    def __init__(self, config: BudgetConfig) -> None:
        self.config = config
        self.started_at = time.monotonic()
        self.steps_used = 0
        self.tool_calls_used = 0
        self.tokens_used = 0
        self.duplicate_calls_blocked = 0
        self._seen_signatures: set[str] = set()

    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.started_at

    def remaining_seconds(self) -> float:
        return max(0.05, self.config.timeout_seconds - self.elapsed_seconds())

    def check_before_step(self) -> tuple[StopReason, str] | None:
        """Check wall-clock, step count, and token budget before executing the next step."""
        if self.elapsed_seconds() >= self.config.timeout_seconds:
            return (
                StopReason.TIMEOUT,
                f"Execution timed out after {self.elapsed_seconds():.2f}s (limit: {self.config.timeout_seconds}s).",
            )
        if self.steps_used >= self.config.max_steps:
            return (
                StopReason.MAX_STEPS_REACHED,
                f"Reached step budget limit ({self.steps_used}/{self.config.max_steps} steps).",
            )
        if self.tokens_used >= self.config.max_tokens:
            return (
                StopReason.MAX_TOKENS_REACHED,
                f"Reached token budget limit ({self.tokens_used}/{self.config.max_tokens} tokens).",
            )
        return None

    def check_before_tool_call(
        self,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> tuple[StopReason, str] | None:
        """Check tool-call budget and duplicate-call guard before invoking an MCP tool."""
        if self.tool_calls_used >= self.config.max_tool_calls:
            return (
                StopReason.MAX_TOOL_CALLS_REACHED,
                f"Reached tool call limit ({self.tool_calls_used}/{self.config.max_tool_calls} calls).",
            )

        if self.config.duplicate_call_guard:
            sig = canonical_call_signature(tool_name, arguments)
            if sig in self._seen_signatures:
                self.duplicate_calls_blocked += 1
                return (
                    StopReason.DUPLICATE_CALL_GUARD,
                    f"Blocked duplicate tool call '{tool_name}' with identical arguments {json.dumps(arguments, sort_keys=True)}.",
                )
            self._seen_signatures.add(sig)

        return None

    def record_tokens(self, prompt_tokens: int, completion_tokens: int) -> tuple[StopReason, str] | None:
        """Accumulate tokens and report if the token budget has been exceeded."""
        self.tokens_used += max(0, prompt_tokens) + max(0, completion_tokens)
        if self.tokens_used >= self.config.max_tokens:
            return (
                StopReason.MAX_TOKENS_REACHED,
                f"Token budget reached ({self.tokens_used}/{self.config.max_tokens} tokens).",
            )
        return None
