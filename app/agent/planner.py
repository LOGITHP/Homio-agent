"""Citation extraction, deterministic multi-step planner, and optional LLM planner."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.agent.budgets import estimate_tokens
from app.agent.models import Citation, StopReason
from app.config import Settings
from app.mcp_client import MCPToolSpec


@dataclass
class PlannedAction:
    """Next step chosen by a planner."""

    kind: str  # "tool_call" | "final"
    tool_name: str | None = None
    arguments: dict[str, Any] | None = None
    answer: str | None = None
    rationale: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0


def extract_citations(tool_name: str, result: dict[str, Any]) -> list[Citation]:
    """Extract verifiable citations from an MCP tool payload."""
    citations: list[Citation] = []

    if tool_name == "search_docs":
        for hit in result.get("results", []):
            cid = hit.get("citation_id")
            if cid:
                citations.append(
                    Citation(
                        citation_id=cid,
                        source_type="doc",
                        title=f"{hit.get('title', hit.get('doc_id', 'Doc'))} — {hit.get('heading', '')}".strip(" —"),
                        locator=f"{hit.get('path', '')} ({hit.get('line_range', '')})",
                        excerpt=hit.get("excerpt", ""),
                        tool_name=tool_name,
                    )
                )
    elif tool_name == "read_doc":
        cid = result.get("citation_id")
        if cid:
            content = result.get("content", "")
            excerpt = " ".join(line.strip() for line in content.splitlines() if line.strip())[:320]
            citations.append(
                Citation(
                    citation_id=cid,
                    source_type="doc",
                    title=f"{result.get('title', 'Doc')} — {result.get('heading', 'Full Document')}",
                    locator=f"{result.get('path', '')} ({result.get('line_range', '')})",
                    excerpt=excerpt,
                    tool_name=tool_name,
                )
            )
    elif tool_name == "list_guides":
        cid = result.get("citation")
        if cid:
            titles = ", ".join(g.get("doc_id", "") for g in result.get("guides", []))
            citations.append(
                Citation(
                    citation_id=cid,
                    source_type="kb",
                    title="Knowledge Base Guide Index",
                    locator="data/docs/",
                    excerpt=f"Indexed guides: {titles}",
                    tool_name=tool_name,
                )
            )
    elif tool_name == "validate_submission":
        cid = result.get("citation_id")
        if cid:
            blockers = [b.get("label", "") for b in result.get("missing_blockers", [])]
            summary = (
                f"Score {result.get('readiness_score')}% "
                f"({result.get('passed_checks')}/{result.get('total_checks')} checks). "
                + (f"Blockers: {'; '.join(blockers)}" if blockers else "All blockers passed.")
            )
            citations.append(
                Citation(
                    citation_id=cid,
                    source_type="project",
                    title=f"{result.get('project_name', result.get('project_id'))} Submission Validation",
                    locator=f"data/projects/{result.get('project_id')}.json",
                    excerpt=summary,
                    tool_name=tool_name,
                )
            )
    elif tool_name == "get_checklist":
        cid = result.get("citation_id")
        if cid:
            s = result.get("summary", {})
            citations.append(
                Citation(
                    citation_id=cid,
                    source_type="project",
                    title=f"{result.get('project_name', result.get('project_id'))} Task Checklist",
                    locator=f"data/projects/{result.get('project_id')}.json#checklist",
                    excerpt=(
                        f"{s.get('done', 0)}/{s.get('total', 0)} done, "
                        f"{s.get('pending', 0)} pending, {s.get('blocked', 0)} blocked."
                    ),
                    tool_name=tool_name,
                )
            )
    elif tool_name == "check_deadlines":
        cid = result.get("citation_id")
        if cid:
            upcoming = [
                f"{m.get('title')} ({m.get('time_status')})"
                for m in result.get("milestones", [])
                if m.get("urgency") != "passed"
            ]
            citations.append(
                Citation(
                    citation_id=cid,
                    source_type="deadline",
                    title=f"{result.get('hackathon_name', 'Hackathon')} Deadlines",
                    locator="data/deadlines.json",
                    excerpt="; ".join(upcoming) or "All milestones passed.",
                    tool_name=tool_name,
                )
            )

    return citations


def _detect_project_mentions(prompt: str, default_project_id: str) -> list[str]:
    lower = prompt.lower()
    known = {
        "pulse-ai": ["pulse-ai", "pulseai", "pulse ai"],
        "greenroute": ["greenroute", "green route"],
        "campus-copilot": ["campus-copilot", "campuscopilot", "campus copilot"],
    }
    found: list[str] = []
    for pid, aliases in known.items():
        if any(a in lower for a in aliases):
            found.append(pid)
    return found or [default_project_id]


class DeterministicPlanner:
    """Rule-based multi-step planner that operates strictly via MCP tools with zero external keys."""

    def __init__(
        self,
        prompt: str,
        project_id: str,
        simulate_duplicate_loop: bool = False,
    ) -> None:
        self.prompt = prompt
        self.project_id = project_id
        self.simulate_duplicate_loop = simulate_duplicate_loop
        self._plan = self._build_plan()
        self._cursor = 0

    def _build_plan(self) -> list[tuple[str, dict[str, Any], str]]:
        lower = self.prompt.lower()
        targets = _detect_project_mentions(self.prompt, self.project_id)
        primary_pid = targets[0]

        if self.simulate_duplicate_loop or "duplicate" in lower or "loop guard" in lower:
            return [
                (
                    "validate_submission",
                    {"project_id": primary_pid},
                    f"Run initial submission check for '{primary_pid}'.",
                ),
                (
                    "validate_submission",
                    {"project_id": primary_pid},
                    "Simulated runaway retry with identical arguments to verify duplicate-call guard.",
                ),
                (
                    "get_checklist",
                    {"project_id": primary_pid, "status": "pending"},
                    "Fetch pending tasks after guard.",
                ),
            ]

        if "compare" in lower or len(targets) > 1 or "across projects" in lower:
            compare_ids = targets if len(targets) > 1 else ["pulse-ai", "greenroute", "campus-copilot"]
            steps: list[tuple[str, dict[str, Any], str]] = [
                (
                    "validate_submission",
                    {"project_id": pid},
                    f"Validate submission readiness for '{pid}'.",
                )
                for pid in compare_ids
            ]
            steps.append(
                (
                    "check_deadlines",
                    {"category": "submission"},
                    "Check remaining submission deadline window.",
                )
            )
            return steps

        if any(kw in lower for kw in ["missing", "ready", "readiness", "submit", "submission", "blocker", "validate"]):
            return [
                (
                    "validate_submission",
                    {"project_id": primary_pid},
                    f"Run deterministic artifact & rule validation for '{primary_pid}'.",
                ),
                (
                    "get_checklist",
                    {"project_id": primary_pid},
                    f"Inspect team checklist items and blockers for '{primary_pid}'.",
                ),
                (
                    "check_deadlines",
                    {"category": "submission"},
                    "Verify time remaining until code freeze and portal cutoff.",
                ),
                (
                    "search_docs",
                    {"query": "required submission artifacts disqualification", "category": "submission", "top_k": 2},
                    "Retrieve official submission requirements for citation backing.",
                ),
            ]

        if any(kw in lower for kw in ["setup", "install", "docker", "run", "deploy", "render", "firebase", "quickstart"]):
            return [
                (
                    "list_guides",
                    {"category": "setup"},
                    "Discover available setup and deployment guides.",
                ),
                (
                    "search_docs",
                    {"query": self.prompt[:120], "category": "setup", "top_k": 3},
                    "Search setup documentation for matching sections.",
                ),
                (
                    "read_doc",
                    {"doc_id": "project-setup"},
                    "Read complete project setup guide for exact commands.",
                ),
            ]

        if any(kw in lower for kw in ["deadline", "due", "freeze", "schedule", "time", "overdue", "when"]):
            return [
                (
                    "check_deadlines",
                    {},
                    "Check all hackathon milestones and urgency statuses.",
                ),
                (
                    "get_checklist",
                    {"project_id": primary_pid},
                    f"Inspect task due dates and pending items for '{primary_pid}'.",
                ),
                (
                    "search_docs",
                    {"query": "submission freeze", "category": "rules", "top_k": 2},
                    "Verify official freeze policy in hackathon rules.",
                ),
            ]

        if any(kw in lower for kw in ["rubric", "judg", "score", "criteria", "points"]):
            return [
                (
                    "read_doc",
                    {"doc_id": "judging-rubric"},
                    "Read full judging rubric and scoring weights.",
                ),
                (
                    "validate_submission",
                    {"project_id": primary_pid},
                    f"Check '{primary_pid}' readiness against submission expectations.",
                ),
            ]

        if any(kw in lower for kw in ["rule", "eligib", "license", "open source", "team size", "ai"]):
            return [
                (
                    "search_docs",
                    {"query": self.prompt[:120], "category": "rules", "top_k": 3},
                    "Search hackathon rules for relevant clauses.",
                ),
                (
                    "read_doc",
                    {"doc_id": "hackathon-rules"},
                    "Read official hackathon rules document to verify policy details.",
                ),
            ]

        if any(kw in lower for kw in ["architecture", "mcp", "agent", "tool", "design"]):
            return [
                (
                    "read_doc",
                    {"doc_id": "api-architecture"},
                    "Read system architecture reference.",
                ),
                (
                    "list_guides",
                    {},
                    "List all indexed guides in the knowledge base.",
                ),
            ]

        # General KB fallback: discover + search + validate current project
        return [
            (
                "list_guides",
                {},
                "Inspect available guides in the knowledge base.",
            ),
            (
                "search_docs",
                {"query": self.prompt[:120], "top_k": 3},
                "Search documentation for terms in the user prompt.",
            ),
            (
                "validate_submission",
                {"project_id": primary_pid},
                f"Check active project '{primary_pid}' submission status.",
            ),
        ]

    async def next_action(
        self,
        observations: list[dict[str, Any]],
        tools: list[MCPToolSpec],
    ) -> PlannedAction:
        _ = tools
        if self._cursor < len(self._plan):
            tool_name, args, rationale = self._plan[self._cursor]
            self._cursor += 1
            p_tok = estimate_tokens({"prompt": self.prompt, "observations_count": len(observations)})
            c_tok = estimate_tokens({"tool": tool_name, "args": args})
            return PlannedAction(
                kind="tool_call",
                tool_name=tool_name,
                arguments=args,
                rationale=rationale,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
            )

        answer = synthesize_grounded_answer(
            prompt=self.prompt,
            observations=observations,
            stop_reason=StopReason.COMPLETED,
            require_citations=True,
        )
        return PlannedAction(
            kind="final",
            answer=answer,
            rationale="All planned MCP checks completed; synthesizing citation-backed response.",
            prompt_tokens=estimate_tokens(observations),
            completion_tokens=estimate_tokens(answer),
        )


def synthesize_grounded_answer(
    prompt: str,
    observations: list[dict[str, Any]],
    stop_reason: StopReason,
    require_citations: bool = True,
) -> str:
    """Compose a factual, citation-backed Markdown summary strictly from MCP tool outputs."""
    if not observations:
        return (
            f"No MCP tool observations were collected before execution stopped (`{stop_reason.value}`). "
            "Increase `max_steps` or `max_tokens` to allow at least one tool call."
        )

    sections: list[str] = []

    if stop_reason != StopReason.COMPLETED:
        sections.append(
            f"> **Bounded Stop Notice (`{stop_reason.value}`):** Execution stopped early by safety/budget policy. "
            "The summary below reflects only the verified MCP tool outputs collected before termination."
        )

    validations = [o["result"] for o in observations if o["tool_name"] == "validate_submission"]
    checklists = [o["result"] for o in observations if o["tool_name"] == "get_checklist"]
    deadlines = [o["result"] for o in observations if o["tool_name"] == "check_deadlines"]
    doc_reads = [o["result"] for o in observations if o["tool_name"] == "read_doc"]
    doc_searches = [o["result"] for o in observations if o["tool_name"] == "search_docs"]
    guide_lists = [o["result"] for o in observations if o["tool_name"] == "list_guides"]

    if validations:
        if len(validations) > 1:
            sections.append("### Project Readiness Comparison")
            for v in validations:
                status_word = "READY" if v["ready_to_submit"] else "NOT READY"
                blockers = ", ".join(b["label"] for b in v.get("missing_blockers", [])) or "None"
                cite = f" `[{v['citation_id']}]`" if require_citations else ""
                sections.append(
                    f"- **{v['project_name']}** (`{v['project_id']}`): **{v['readiness_score']}%** "
                    f"({v['passed_checks']}/{v['total_checks']} checks — **{status_word}**). "
                    f"Blockers: {blockers}.{cite}"
                )
        else:
            v = validations[0]
            status_word = "Ready to submit" if v["ready_to_submit"] else "Not ready to submit"
            cite = f" `[{v['citation_id']}]`" if require_citations else ""
            sections.append(
                f"### Submission Readiness — {v['project_name']}\n"
                f"- **Status:** **{status_word}** (**{v['readiness_score']}%**, "
                f"{v['passed_checks']}/{v['total_checks']} checks passing){cite}"
            )
            blockers = v.get("missing_blockers", [])
            if blockers:
                sections.append("#### Missing Blockers")
                for b in blockers:
                    rule_cite = f" `[{b['rule_citation']}]`" if require_citations and b.get("rule_citation") else ""
                    sections.append(f"- **{b['label']}**: {b['detail']}{rule_cite}")
            warnings = v.get("warnings", [])
            if warnings:
                sections.append("#### Warnings")
                for w in warnings:
                    rule_cite = f" `[{w['rule_citation']}]`" if require_citations and w.get("rule_citation") else ""
                    sections.append(f"- **{w['label']}**: {w['detail']}{rule_cite}")

    if checklists:
        for ch in checklists:
            s = ch.get("summary", {})
            cite = f" `[{ch['citation_id']}]`" if require_citations else ""
            sections.append(
                f"### Team Checklist — {ch.get('project_name', ch.get('project_id'))}{cite}\n"
                f"- Progress: **{s.get('done', 0)}/{s.get('total', 0)} done** "
                f"({s.get('pending', 0)} pending, {s.get('blocked', 0)} blocked)"
            )
            open_items = [i for i in ch.get("items", []) if i.get("status") != "done"]
            for item in open_items:
                sections.append(
                    f"- `[{item['id']}]` **{item['status'].upper()}** ({item['priority']}): "
                    f"{item['title']} — Owner: *{item['owner']}* (due `{item['due_at']}`)"
                )

    if deadlines:
        dl = deadlines[0]
        cite = f" `[{dl['citation_id']}]`" if require_citations else ""
        sections.append(
            f"### Hackathon Deadlines (`{dl['reference_time']}`){cite}"
        )
        for m in dl.get("milestones", []):
            cutoff = " [HARD CUTOFF]" if m.get("hard_cutoff") else ""
            sections.append(
                f"- **{m['title']}**{cutoff}: **{m['time_status']}** (`{m['due_at']}`) — {m['description']}"
            )

    if doc_reads:
        for doc in doc_reads:
            cite = f" `[{doc['citation_id']}]`" if require_citations else ""
            sections.append(f"### Reference: {doc.get('title')}{cite}")
            # Extract bullet/numbered highlights cleanly
            lines = [
                ln.strip()
                for ln in doc.get("content", "").splitlines()
                if ln.strip() and not ln.startswith("# ")
            ]
            # Keep concise grounded summary lines
            preview = "\n".join(lines[:18])
            sections.append(preview)

    if doc_searches and not doc_reads:
        hits = doc_searches[0].get("results", [])
        if hits:
            sections.append("### Relevant Documentation Matches")
            for hit in hits:
                cite = f" `[{hit['citation_id']}]`" if require_citations else ""
                sections.append(
                    f"- **{hit['title']} — {hit['heading']}** ({hit['line_range']}): "
                    f"{hit['excerpt']}{cite}"
                )

    if guide_lists and not doc_reads and not doc_searches:
        gl = guide_lists[0]
        cite = f" `[{gl['citation']}]`" if require_citations else ""
        sections.append(f"### Available Knowledge Base Guides{cite}")
        for g in gl.get("guides", []):
            sections.append(f"- `{g['doc_id']}` ({g['category']}): **{g['title']}** — `{g['path']}`")

    if not sections:
        sections.append(
            f"Completed {len(observations)} MCP tool call(s) for prompt: \"{prompt}\"."
        )

    return "\n\n".join(sections)


class LLMPlanner:
    """OpenAI-compatible Chat Completions planner using live MCP tool JSON schemas."""

    def __init__(
        self,
        settings: Settings,
        prompt: str,
        project_id: str,
        require_citations: bool = True,
    ) -> None:
        self.settings = settings
        self.prompt = prompt
        self.project_id = project_id
        self.require_citations = require_citations
        self.messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    "You are a bounded Hackathon & Student Project Assistant connected to an MCP server. "
                    f"Active project_id is '{project_id}'. "
                    "Always verify facts using the provided MCP tools before answering. "
                    "Never repeat identical tool calls with the same arguments. "
                    "In your final answer, cite every factual claim using the returned citation IDs in brackets "
                    "(e.g. [submission:pulse-ai], [submission-guide#required-submission-artifacts])."
                ),
            },
            {"role": "user", "content": prompt},
        ]

    def append_tool_result(
        self,
        tool_call_id: str,
        tool_name: str,
        result: dict[str, Any],
    ) -> None:
        self.messages.append(
            {
                "role": "tool",
                "tool_call_id": tool_call_id,
                "name": tool_name,
                "content": json.dumps(result, ensure_ascii=False),
            }
        )

    async def next_action(
        self,
        observations: list[dict[str, Any]],
        tools: list[MCPToolSpec],
    ) -> PlannedAction:
        _ = observations
        openai_tools = [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.input_schema,
                },
            }
            for t in tools
        ]

        url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.llm_model,
            "messages": self.messages,
            "tools": openai_tools,
            "tool_choice": "auto",
            "temperature": 0.1,
        }

        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()

        usage = data.get("usage", {})
        p_tok = int(usage.get("prompt_tokens") or estimate_tokens(self.messages))
        c_tok = int(usage.get("completion_tokens") or 50)

        choice = data["choices"][0]["message"]
        tool_calls = choice.get("tool_calls") or []
        if tool_calls:
            tc = tool_calls[0]
            # Keep only the executed tool call in history so the next turn stays protocol-valid.
            assistant_msg = dict(choice)
            assistant_msg["tool_calls"] = [tc]
            self.messages.append(assistant_msg)

            fn = tc["function"]
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError:
                parsed_args = {}
            return PlannedAction(
                kind="tool_call",
                tool_name=fn["name"],
                arguments=parsed_args,
                rationale=f"LLM selected tool '{fn['name']}' (call_id={tc.get('id', 'n/a')}).",
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
            )

        content = choice.get("content") or ""
        return PlannedAction(
            kind="final",
            answer=content,
            rationale="LLM produced final citation-backed answer.",
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
        )
