# Homio Agent

**Homio Agent** is a bounded AI assistant built for students and hackathon teams to inspect project documentation, track task checklists, verify submission deadlines, and validate project readiness through a structured **Model Context Protocol (MCP)** server—with strict step/token/tool-call budgets, duplicate-call loop prevention, structured trace logging, and citation-backed answers.

> **Demo Video (1m 34s with Voiceover & Closed Captions):** [Watch Homio Agent Demo on Google Drive](https://drive.google.com/file/d/1UIQwLqjw8XdrBsz-JkXKdTkL9Czcd7Y7/view?usp=drivesdk)

---

## Table of Contents

- [Demo Video](#demo-video)
- [Project Overview](#project-overview)
- [Problem Statement](#problem-statement)
- [Solution](#solution)
- [Key Features](#key-features)
- [System Architecture](#system-architecture)
- [Technology Stack](#technology-stack)
- [Project Directory Structure](#project-directory-structure)
- [Core Modules](#core-modules)
- [Knowledge Base & Data Model](#knowledge-base--data-model)
- [MCP Server Tools](#mcp-server-tools)
- [API Documentation](#api-documentation)
- [Installation and Setup](#installation-and-setup)
- [Environment Variables](#environment-variables)
- [Running the Application](#running-the-application)
- [Docker Configuration](#docker-configuration)
- [Deployment (Render)](#deployment-render)
- [Security and Reliability](#security-and-reliability)
- [Testing](#testing)
- [Limitations](#limitations)
- [Future Enhancements](#future-enhancements)
- [License](#license)

---

## Demo Video

Watch the end-to-end walkthrough (live Chrome UI, MCP `stdio` tool traces, clickable citations, `max_steps_reached`, and `duplicate_call_guard` with voiceover audio and closed captions):

- **[Watch Homio Agent Demo Video (Google Drive)](https://drive.google.com/file/d/1UIQwLqjw8XdrBsz-JkXKdTkL9Czcd7Y7/view?usp=drivesdk)**

---

## Project Overview

Homio Agent separates **deterministic data access and validation** (an MCP server using the official `mcp` Python SDK) from **bounded agent orchestration** (a Python execution loop enforcing hard runtime limits). A FastAPI backend exposes REST endpoints and serves a zero-build single-page Reviewer Workbench UI for inspecting responses, clickable source citations, budget consumption meters, and raw MCP tool-call traces.

---

## Problem Statement

Student teams and hackathon participants frequently lose time or miss submission requirements due to fragmented Markdown guides, scattered task checklists, and tight freeze deadlines. Conventional unconstrained LLM agents introduce additional risks during live demos and reviews:
- **Runaway loops** repeating identical tool calls or exceeding token budgets.
- **Ungrounded responses** fabricating deadlines, setup commands, or submission statuses.
- **Opaque execution** where reviewers cannot verify which tools ran or why an agent stopped.

---

## Solution

Homio Agent enforces an explicit **MCP Server + Bounded Agent Loop** boundary:
1. All knowledge retrieval, checklist filtering, deadline calculation, and submission artifact validation execute deterministically inside `app/mcp_server.py` over `stdio`.
2. Every agent invocation runs inside `BoundedAgentRunner` (`app/agent/runner.py`) with configurable `max_steps`, `max_tokens`, `max_tool_calls`, `timeout_seconds`, and a SHA-256 `duplicate_call_guard`.
3. Every retrieved record or Markdown section carries a structured `citation_id` (such as `[submission:pulse-ai]` or `[submission-guide#required-submission-artifacts]`), rendered as interactive source references in the web UI.
4. Out of the box, Homio Agent operates in **Deterministic Planner** mode with zero external API keys required, while supporting any OpenAI-compatible Chat Completions endpoint when `LLM_API_KEY` is configured.

---

## Key Features

| Feature | Status | Description |
|---|---|---|
| Official MCP Python SDK Server | Fully Implemented | Exposes 6 read-only tools via `mcp.server.MCPServer` over `stdio` (`app/mcp_server.py`). |
| Bounded Execution & Guards | Fully Implemented | Enforces `max_steps`, `max_tokens`, `max_tool_calls`, `timeout_seconds`, and `duplicate_call_guard` (`app/agent/budgets.py`). |
| Explicit Stop Reasons | Fully Implemented | Terminates cleanly with `completed`, `max_steps_reached`, `max_tokens_reached`, `max_tool_calls_reached`, `duplicate_call_guard`, `timeout`, or `tool_error`. |
| Citation-Backed Synthesis | Fully Implemented | Extracts file/line locators and record citations (`extract_citations`) and embeds clickable `[citation_id]` links in answers. |
| Deterministic Key-Free Planner | Fully Implemented | Multi-step rule-based planner (`DeterministicPlanner`) requiring no external LLM credentials. |
| OpenAI-Compatible LLM Planner | Implemented (Optional Config) | Calls `/chat/completions` with live MCP tool schemas when `LLM_API_KEY` is supplied (`LLMPlanner`). |
| Reviewer Workbench Web UI | Fully Implemented | Single-page HTML/CSS/JS workbench with preset prompts, budget controls, citation highlighting, trace inspector, and live MCP/KB explorer (`frontend/`). |
| Docker & Render Free-Tier Blueprint | Fully Implemented | Multi-stage `Dockerfile` and `render.yaml` configured for `$PORT` and `/api/health` checks. |

---

## System Architecture

Homio Agent uses a modular **three-layer client–server + subprocess MCP** architecture:

### Complete Architecture Diagram

```mermaid
flowchart TD
    User["Student / Reviewer Browser"] -->|"HTTP GET / & POST /api/*"| FastAPI["FastAPI Gateway (app/main.py)"]
    FastAPI -->|"Serves static SPA"| Frontend["Web Workbench UI (frontend/)"]
    FastAPI -->|"Direct read-only endpoints (/api/kb, /api/projects)"| KB["HackathonKnowledgeBase (app/kb.py)"]
    FastAPI -->|"Delegates prompt + BudgetConfig"| Runner["BoundedAgentRunner (app/agent/runner.py)"]

    subgraph AgentLayer["Bounded Agent Loop (app/agent/)"]
        Runner --> Guard["BudgetTracker & DuplicateCallGuard (budgets.py)"]
        Runner --> Planner{"Engine Mode"}
        Planner -->|"auto / deterministic"| Det["DeterministicPlanner (planner.py)"]
        Planner -->|"llm + LLM_API_KEY"| LLM["LLMPlanner -> OpenAI-Compatible API"]
    end

    Runner <-->|"MCP Protocol over stdio (ClientSession)"| MCPClient["MCPToolSession (app/mcp_client.py)"]
    MCPClient <-->|"stdin / stdout JSON-RPC"| MCPServer["MCPServer: hackathon_kb_mcp (app/mcp_server.py)"]
    MCPServer --> KB
    KB --> Docs["Markdown Guides (data/docs/*.md)"]
    KB --> Projects["Project Workspaces (data/projects/*.json)"]
    KB --> Deadlines["Hackathon Milestones (data/deadlines.json)"]
```

### Bounded Agent Execution Sequence

```mermaid
sequenceDiagram
    autonumber
    participant UI as Web Workbench UI
    participant API as FastAPI Gateway
    participant Runner as BoundedAgentRunner
    participant Guard as BudgetTracker
    participant MCP as MCPServer (stdio)

    UI->>API: POST /api/agent/run
    API->>Runner: run(AgentRunRequest)
    Runner->>MCP: open_mcp_stdio_session() and list_tools()
    MCP-->>Runner: 6 MCPToolSpec definitions

    loop While within max_steps, max_tokens, timeout_seconds
        Runner->>Guard: check_before_step()
        alt Budget exceeded
            Guard-->>Runner: StopReason (max_steps_reached / max_tokens_reached / timeout)
        else Within step and token bounds
            Runner->>Runner: planner.next_action(observations, tools)
            alt Action is tool_call
                Runner->>Guard: check_before_tool_call(tool_name, args)
                alt Duplicate SHA-256 signature or max_tool_calls
                    Guard-->>Runner: StopReason (duplicate_call_guard / max_tool_calls_reached)
                else Allowed
                    Runner->>MCP: call_tool(tool_name, args)
                    MCP-->>Runner: Structured JSON + citation_id
                    Runner->>Runner: extract_citations() and append TraceStep
                end
            else Action is final
                Runner-->>API: AgentRunResult (completed)
            end
        end
    end

    API-->>UI: JSON response (answer, stop_reason, citations, usage, trace)
```

---

## Technology Stack

| Category | Technology | Purpose in Repository |
|---|---|---|
| Language | Python 3.12 (`>=3.11`) | Core backend, MCP server, agent loop, and test suite. |
| Package Manager | `uv` | Dependency resolution, lockfile (`uv.lock`), and isolated execution. |
| Web Framework | FastAPI (`>=0.115.0`) + Uvicorn | REST API routing, Pydantic validation, CORS, and static SPA hosting (`app.frontend`). |
| MCP SDK | `mcp` (`>=1.2.0`, tested on `2.3.0`) | Official `MCPServer` (`stdio` server) and `ClientSession` / `stdio_client`. |
| Validation & Config | Pydantic v2 + `pydantic-settings` | Typed tool schemas, API contracts, and `.env` configuration (`app/config.py`). |
| HTTP Client | `httpx` (`>=0.27.0`) | Async POST requests to OpenAI-compatible `/chat/completions` when `LLM_API_KEY` is set. |
| Frontend | Vanilla HTML5, CSS3, ES6 JavaScript | Zero-build Reviewer Workbench UI (`frontend/index.html`, `styles.css`, `app.js`). |
| Testing | `pytest` + `pytest-asyncio` | Unit and integration tests for KB, MCP stdio, budget guards, and FastAPI routes. |
| Container & Hosting | Docker + Render (`render.yaml`) | Multi-stage slim container deployment on Render free tier. |

---

## Project Directory Structure

```text
.
├── app/
│   ├── __init__.py
│   ├── config.py              # Pydantic BaseSettings configuration
│   ├── kb.py                  # Markdown indexing, TF-IDF search, checklists, deadlines, validator
│   ├── main.py                # FastAPI app, API router, reviewer presets, static frontend mount
│   ├── mcp_client.py          # Async stdio_client + ClientSession wrapper
│   ├── mcp_server.py          # Official MCPServer exposing 6 read-only hackathon tools
│   └── agent/
│       ├── __init__.py
│       ├── budgets.py         # Token estimator, SHA-256 duplicate-call guard, BudgetTracker
│       ├── models.py          # StopReason, BudgetConfig, TraceStep, Citation, AgentRunResult
│       ├── planner.py         # DeterministicPlanner, LLMPlanner, citation extraction & synthesis
│       └── runner.py          # BoundedAgentRunner orchestrating the step/tool loop
├── data/
│   ├── deadlines.json         # HackSprint 2026 milestones & simulation clock
│   ├── docs/                  # Markdown guides (rules, submission, setup, rubric, architecture)
│   └── projects/              # Sample project workspaces (pulse-ai, greenroute, campus-copilot)
├── frontend/
│   ├── index.html             # Reviewer Workbench & MCP/KB Explorer SPA
│   ├── styles.css             # Responsive workbench styling
│   └── app.js                 # Safe Markdown rendering, clickable citations, trace/meter UI
├── tests/
│   ├── test_agent_bounds.py   # Budget, duplicate-guard, timeout, and error-handling tests
│   ├── test_api.py            # FastAPI TestClient integration tests
│   ├── test_kb.py             # Knowledge base & validator unit tests
│   └── test_mcp_server.py     # Live MCP stdio round-trip tests
├── .dockerignore
├── .env.example
├── .gitignore
├── Dockerfile
├── LICENSE
├── pyproject.toml
├── render.yaml
└── uv.lock
```

---

## Core Modules

- **[app/kb.py](app/kb.py) (`HackathonKnowledgeBase`)**: Parses Markdown files in `data/docs/` into `DocSection` records with `doc_id`, `anchor`, `start_line`, and `end_line`. Implements TF-IDF/keyword scoring with heading and phrase boosts (`search_docs`), ISO-8601 deadline evaluation (`check_deadlines`), checklist filtering (`get_checklist`), and a 9-point deterministic submission audit (`validate_submission`).
- **[app/mcp_server.py](app/mcp_server.py) (`create_mcp_server`)**: Registers the 6 read-only tools on `MCPServer("hackathon_kb_mcp")` with Pydantic `Field` constraints and `ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)`.
- **[app/mcp_client.py](app/mcp_client.py) (`open_mcp_stdio_session`)**: Launches `sys.executable -m app.mcp_server --transport stdio`, initializes `ClientSession`, caches `MCPToolSpec` definitions, and translates MCP `is_error` responses into `MCPToolExecutionError`.
- **[app/agent/budgets.py](app/agent/budgets.py) (`BudgetTracker`)**: Tracks elapsed wall-clock time, step count, tool-call count, estimated/reported tokens (`ceil(len / 4)` fallback), and canonical SHA-256 call signatures to prevent duplicate invocations.
- **[app/agent/runner.py](app/agent/runner.py) (`BoundedAgentRunner`)**: Executes the bounded loop, records a `TraceStep` for every plan, tool call, guard trigger, and synthesis step, and generates a partial citation-backed summary if terminated early by a budget guard.

---

## Knowledge Base & Data Model

Homio Agent uses file-backed JSON and Markdown storage under `data/` (no external database is required):

| Data Source | Path | Schema / Structure |
|---|---|---|
| Documentation Guides | `data/docs/*.md` | Standard Markdown split by `## ` headings into indexed sections (`doc_id#anchor`, `L<start>-L<end>`). |
| Hackathon Milestones | [data/deadlines.json](data/deadlines.json) | Contains `hackathon_name`, `default_reference_time` (`2026-12-06T14:00:00Z`), and `milestones[]` (`id`, `title`, `category`, `due_at`, `hard_cutoff`, `description`). |
| Project Workspaces | `data/projects/*.json` | Contains `project_id`, `name`, `track`, `team_members[]`, `repo_url`, `live_demo_url`, `demo_video_url`, `artifacts{}`, and `checklist[]` (`id`, `title`, `category`, `status`, `priority`, `owner`, `due_at`). |

Included sample projects for evaluation:
- `pulse-ai`: 78% readiness (`env_example` and `demo_video` blockers open).
- `greenroute`: 100% readiness (all 9 submission checks passing).
- `campus-copilot`: Early-stage workspace with multiple missing artifacts and blocked tests.

---

## MCP Server Tools

All tools are read-only and exposed over `stdio` by [app/mcp_server.py](app/mcp_server.py):

| Tool Name | Parameters | Returns |
|---|---|---|
| `list_guides` | `category?`, `limit` (`1..50`), `offset` (`>=0`) | Paginated guide list with section anchors and line ranges. |
| `search_docs` | `query` (`1..200` chars), `category?`, `top_k` (`1..10`) | Ranked section excerpts with `citation_id`, `line_range`, and `score`. |
| `read_doc` | `doc_id`, `section_anchor?` | Full Markdown document or targeted section with citation metadata. |
| `get_checklist` | `project_id`, `status?` (`done\|pending\|blocked`), `category?` | Filtered checklist items and completion summary counts. |
| `check_deadlines` | `reference_time?` (ISO-8601 UTC), `category?` | Milestones annotated with `urgency` (`passed\|urgent\|upcoming`) and `time_status`. |
| `validate_submission` | `project_id` | 9-check compliance report, `readiness_score`, `missing_blockers`, `warnings`, and `open_checklist_tasks`. |

---

## API Documentation

Base URL (local): `http://localhost:8000` (interactive OpenAPI docs available at `/docs`). No authentication is required in the demo configuration.

| Method | Endpoint | Purpose | Status Codes |
|---|---|---|---|
| `GET` | `/api/health` | Service status, active engine mode (`deterministic` or `llm`), model name, guide/project counts. | `200` |
| `GET` | `/api/presets` | Returns 6 curated reviewer prompt presets including 2-step and duplicate-guard demos. | `200` |
| `GET` | `/api/projects` | Lists available hackathon project summaries. | `200` |
| `GET` | `/api/projects/{project_id}` | Returns combined `validate_submission` and `get_checklist` snapshot. | `200`, `404` |
| `GET` | `/api/kb` | Lists indexed Markdown guides and section metadata. | `200` |
| `GET` | `/api/kb/{doc_id}` | Returns full content and section index for a Markdown guide. | `200`, `404` |
| `GET` | `/api/mcp/tools` | Queries the live MCP server over `stdio` and returns registered tool JSON schemas. | `200` |
| `POST` | `/api/agent/run` | Runs the bounded agent loop and returns `AgentRunResult` (`answer`, `stop_reason`, `citations`, `usage`, `trace`). | `200`, `400`, `422` |

### `POST /api/agent/run` Request Example

```json
{
  "prompt": "Check what's missing before submitting PulseAI, including open tasks and freeze deadlines.",
  "project_id": "pulse-ai",
  "simulate_duplicate_loop": false,
  "mode": "auto",
  "budgets": {
    "max_steps": 6,
    "max_tokens": 4000,
    "max_tool_calls": 8,
    "timeout_seconds": 25.0,
    "duplicate_call_guard": true,
    "require_citations": true
  }
}
```

---

## Installation and Setup

### Prerequisites

- **Python 3.11+** (tested on Python 3.12.8)
- **[uv](https://docs.astral.sh/uv/)** package manager
- **Docker** (optional, for containerized runs and Render deployment)

### Setup Commands

```bash
# 1. Clone the repository
git clone https://github.com/<your-username>/Homio-agent.git
cd Homio-agent

# 2. Install dependencies from pyproject.toml / uv.lock
uv sync

# 3. Copy the environment template (optional for zero-key deterministic mode)
cp .env.example .env
```

---

## Environment Variables

Configured via `.env` and [app/config.py](app/config.py):

| Variable | Purpose | Default | Required |
|---|---|---|---|
| `PORT` | HTTP port bound by Uvicorn in container/Render deployments | `8000` | No |
| `MCP_TRANSPORT` | Transport used to connect to `app.mcp_server` | `stdio` | No |
| `LLM_API_KEY` | Bearer token for an OpenAI-compatible Chat Completions endpoint (blank = Deterministic Planner mode) | `None` | No |
| `LLM_BASE_URL` | Base URL for OpenAI-compatible `/chat/completions` | `https://api.openai.com/v1` | No |
| `LLM_MODEL` | Model identifier used when `LLM_API_KEY` is set | `gpt-4o-mini` | No |
| `LLM_TIMEOUT_SECONDS` | Per-request timeout for external LLM calls | `20.0` | No |
| `DEFAULT_MAX_STEPS` | Default step budget per run (`1..20`) | `6` | No |
| `DEFAULT_MAX_TOKENS` | Default token budget per run (`200..32000`) | `4000` | No |
| `DEFAULT_MAX_TOOL_CALLS` | Default MCP tool-call budget (`1..25`) | `8` | No |
| `DEFAULT_TIMEOUT_SECONDS` | Default wall-clock budget per run (`1..120`) | `25.0` | No |

---

## Running the Application

### Start the FastAPI Backend & Web UI

```bash
uv run uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000` in your browser to use the **Agent Workbench** and **MCP & KB Explorer**.

### Run the MCP Server Standalone (Optional)

```bash
uv run python -m app.mcp_server --transport stdio
```

---

## Docker Configuration

The repository includes a two-stage [Dockerfile](Dockerfile) based on `python:3.12-slim`:
- Installs production dependencies cleanly using `uv sync --frozen --no-dev --no-install-project`.
- Runs as a non-root user (`appuser`, UID `10001`).
- Exposes port `8000` and honors Render's injected `$PORT`.
- Includes a `HEALTHCHECK` polling `/api/health`.

Build and run locally:

```bash
docker build -t homio-agent .
docker run -p 8000:8000 homio-agent
```

---

## Deployment (Render)

[render.yaml](render.yaml) is preconfigured for Render's **Free** Docker web service tier:

```yaml
services:
  - type: web
    name: homio-agent
    runtime: docker
    plan: free
    healthCheckPath: /api/health
```

### Deploy Steps

1. Push this repository to GitHub.
2. In the Render Dashboard, choose **New + → Blueprint** (or **Web Service**) and connect your GitHub repository.
3. Render detects `render.yaml` and `Dockerfile`, builds the image, injects `$PORT`, and verifies `/api/health`.
4. Leave `LLM_API_KEY` unset for zero-key Deterministic Planner operation, or add it in Render's Environment tab to enable live LLM tool calling.

---

## Security and Reliability

### Implemented Protections

- **Read-Only MCP Tools**: All 6 MCP tools are annotated with `read_only_hint=True` and `destructive_hint=False`; no filesystem mutations or shell execution are exposed to the agent.
- **Schema Validation**: Tool inputs, API requests (`AgentRunRequest`), and budget ranges are strictly validated by Pydantic v2.
- **Request Body Limit**: FastAPI enforces `max_body_size=1_048_576` (1 MB) on incoming HTTP requests.
- **Execution Bounds**: `BudgetTracker` prevents infinite loops via `max_steps`, `max_tokens`, `max_tool_calls`, `timeout_seconds`, and SHA-256 `duplicate_call_guard`.
- **Safe Frontend Rendering**: `frontend/app.js` escapes HTML (`escapeHtml`) before transforming Markdown inline formatting and citation buttons.
- **Non-Root Container**: `Dockerfile` runs under `appuser` (UID `10001`) with `.env` excluded via `.dockerignore` and `.gitignore`.

### Recommendations for Multi-Tenant Production

- Add API authentication and per-IP rate limiting in front of `POST /api/agent/run` if enabling a paid `LLM_API_KEY` on a public URL.
- Restrict `allow_origins` in `app/main.py` from `["*"]` to your deployed domain origin.

---

## Testing

Run the complete `pytest` suite (`15` tests across 4 modules):

```bash
uv run pytest -v
```

| Test File | Coverage |
|---|---|
| [tests/test_kb.py](tests/test_kb.py) | Guide listing, TF-IDF search + line citations, missing-doc error handling, project readiness scores, deterministic deadline urgency. |
| [tests/test_mcp_server.py](tests/test_mcp_server.py) | Live `stdio` MCP client-server `list_tools()`, `call_tool()`, and `MCPToolExecutionError` propagation. |
| [tests/test_agent_bounds.py](tests/test_agent_bounds.py) | Normal citation-backed completion plus forced `max_steps_reached`, `max_tokens_reached`, `max_tool_calls_reached`, `duplicate_call_guard`, `tool_error`, and `timeout` stop reasons. |
| [tests/test_api.py](tests/test_api.py) | FastAPI `TestClient` checks for `/api/health`, `/api/presets`, `/api/projects`, `/api/kb`, `/api/mcp/tools`, `/api/agent/run`, and `/`. |

*Note: External `LLMPlanner` HTTP calls to third-party APIs are not exercised in automated offline tests because `LLM_API_KEY` is unset by default.*

---

## Limitations

- **File-Backed Sample Store**: Project workspaces and deadlines are stored as JSON/Markdown under `data/` rather than a persistent database, so edits are not persisted via UI forms.
- **Subprocess-Per-Run MCP Session**: Each `/api/agent/run` invocation spawns a fresh `stdio` MCP subprocess (`~150–300 ms` startup overhead) to guarantee run isolation.
- **Deterministic Reference Clock**: `check_deadlines` defaults to `default_reference_time` (`2026-12-06T14:00:00Z`) unless a `reference_time` argument is passed, keeping demo and test outputs reproducible.

---

## Future Enhancements

- Support uploading or editing custom project repositories/checklists directly from the Web UI.
- Add Server-Sent Events (SSE) streaming for real-time trace step updates as each MCP tool executes.
- Persist run traces and evaluation metrics to SQLite or PostgreSQL for team audit history.

---

## License

MIT License — see [LICENSE](LICENSE).
