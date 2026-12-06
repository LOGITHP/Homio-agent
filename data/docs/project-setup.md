# Project Setup & Local Deployment Guide

## Prerequisites
- Python **3.11+** (3.12 recommended)
- [`uv`](https://docs.astral.sh/uv/) package manager (or `pip`)
- Docker (optional, for containerized testing and Render deployment)

## Local Setup Steps
1. **Clone and enter the workspace**:
   ```bash
   git clone <your-repo-url>
   cd bounded-hackathon-assistant
   ```
2. **Install Python dependencies**:
   ```bash
   uv sync
   ```
3. **Configure environment variables**:
   Copy `.env.example` to `.env`. By default, the assistant runs in **Deterministic Planner** mode with zero external API keys required. To enable an external LLM provider, set `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL`.
4. **Verify the MCP server standalone (optional)**:
   ```bash
   uv run python -m app.mcp_server
   ```
5. **Start the FastAPI backend & Web UI**:
   ```bash
   uv run uvicorn app.main:app --reload --port 8000
   ```
   Then open `http://localhost:8000` in your browser.

## Running Tests
Execute the full test suite to verify MCP tool schemas, stdio protocol transport, budget guards, and API routes:
```bash
uv run pytest -v
```

## Free-Tier Deployment (Render + Docker)
- **Render Web Service**: Connect the repository using the included `render.yaml` and `Dockerfile`. Render automatically injects `$PORT`, builds the container image, and runs `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}` with `/api/health` health checks.
