# Judging Rubric & Evaluation Criteria

Judges score each hackathon project out of **100 points** across four weighted dimensions:

## 1. Technical Depth & Architecture (30 pts)
- Clean separation between **deterministic tool/data servers (MCP)** and **probabilistic agent orchestration**.
- Strict input/output validation using typed schemas (e.g., Pydantic v2).
- Real protocol compliance rather than ad-hoc string concatenation.

## 2. Bounded Reliability & Safety (25 pts)
- Explicit enforcement of `max_steps`, `max_tokens`, `max_tool_calls`, and `timeout_seconds`.
- **Duplicate-call detection** that prevents infinite retry loops on identical tool arguments.
- Graceful handling of missing records, malformed arguments, or tool failures with clear `stop_reason` reporting.

## 3. Grounding & Citation Transparency (25 pts)
- Every factual claim in the final response maps to a specific retrieved document section or tool output (`[doc_id#section]` or `[tool:name]`).
- Zero fabricated deadlines, tasks, or requirements when tools return empty or partial results.

## 4. Demo Clarity & Practicality (20 pts)
- Reviewers can immediately test realistic student prompts in a clean web interface.
- Live inspection of tool trace logs, token/step budgets, and stop reasons without reading server logs.
- Ready for free-tier cloud deployment without GPU requirements.
