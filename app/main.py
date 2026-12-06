"""FastAPI gateway serving the bounded agent API, KB/MCP inspection endpoints, and Web UI."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path as ApiPath
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.agent.models import AgentRunRequest, AgentRunResult, BudgetConfig
from app.agent.runner import BoundedAgentRunner
from app.config import Settings, get_settings
from app.kb import HackathonKnowledgeBase
from app.mcp_client import open_mcp_stdio_session


SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_kb(settings: SettingsDep) -> HackathonKnowledgeBase:
    """Provide the deterministic Knowledge Base instance."""
    return HackathonKnowledgeBase(data_dir=settings.data_dir)


KBDep = Annotated[HackathonKnowledgeBase, Depends(get_kb)]


class PresetPrompt(BaseModel):
    """Curated reviewer prompt preset."""

    id: str
    label: str
    category: str
    project_id: str
    prompt: str
    budgets: BudgetConfig
    simulate_duplicate_loop: bool = False


class HealthResponse(BaseModel):
    """Service health and active engine status."""

    status: str
    app_name: str
    mcp_transport: str
    engine_mode: str
    model_name: str
    guides_count: int
    projects_count: int


class MCPToolInfo(BaseModel):
    """Exposed MCP tool metadata."""

    name: str
    title: str | None
    description: str
    input_schema: dict[str, Any]


REVIEWER_PRESETS: list[PresetPrompt] = [
    PresetPrompt(
        id="missing-pulse",
        label="Missing before submit (PulseAI)",
        category="Readiness",
        project_id="pulse-ai",
        prompt="Check what's missing before submitting PulseAI, including open tasks and freeze deadlines.",
        budgets=BudgetConfig(max_steps=6, max_tokens=4000, max_tool_calls=8),
    ),
    PresetPrompt(
        id="setup-steps",
        label="Summarize setup steps",
        category="Docs",
        project_id="pulse-ai",
        prompt="Summarize setup steps from the project docs and free-tier deployment options.",
        budgets=BudgetConfig(max_steps=6, max_tokens=4000, max_tool_calls=8),
    ),
    PresetPrompt(
        id="deadlines",
        label="Deadlines & freeze rules",
        category="Timeline",
        project_id="pulse-ai",
        prompt="What are our upcoming hackathon deadlines, pending tasks, and code freeze rules?",
        budgets=BudgetConfig(max_steps=6, max_tokens=4000, max_tool_calls=8),
    ),
    PresetPrompt(
        id="compare-teams",
        label="Compare all 3 projects",
        category="Audit",
        project_id="greenroute",
        prompt="Compare submission readiness across pulse-ai, greenroute, and campus-copilot.",
        budgets=BudgetConfig(max_steps=6, max_tokens=4000, max_tool_calls=8),
    ),
    PresetPrompt(
        id="step-budget-test",
        label="Test strict 2-step limit",
        category="Guardrail",
        project_id="pulse-ai",
        prompt="Check what's missing before submitting PulseAI, including open tasks and deadlines.",
        budgets=BudgetConfig(max_steps=2, max_tokens=4000, max_tool_calls=8),
    ),
    PresetPrompt(
        id="duplicate-guard-test",
        label="Test duplicate-call guard",
        category="Guardrail",
        project_id="pulse-ai",
        prompt="Validate PulseAI submission and verify duplicate-call loop protection.",
        budgets=BudgetConfig(max_steps=6, max_tokens=4000, max_tool_calls=8, duplicate_call_guard=True),
        simulate_duplicate_loop=True,
    ),
]


api_router = APIRouter(prefix="/api", tags=["assistant"])


@api_router.get("/health")
async def health_check(settings: SettingsDep, kb: KBDep) -> HealthResponse:
    guides = kb.list_guides()
    projects = kb.list_projects()
    llm_enabled = bool(settings.llm_api_key)
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        mcp_transport=settings.mcp_transport,
        engine_mode="llm" if llm_enabled else "deterministic",
        model_name=settings.llm_model if llm_enabled else "deterministic-planner-v1",
        guides_count=guides["total"],
        projects_count=len(projects),
    )


@api_router.get("/presets")
async def list_presets() -> list[PresetPrompt]:
    return REVIEWER_PRESETS


@api_router.get("/projects")
async def list_projects(kb: KBDep) -> list[dict[str, Any]]:
    return kb.list_projects()


@api_router.get("/projects/{project_id}")
async def get_project_snapshot(
    project_id: Annotated[str, ApiPath(description="Project identifier")],
    kb: KBDep,
) -> dict[str, Any]:
    try:
        validation = kb.validate_submission(project_id)
        checklist = kb.get_checklist(project_id)
        return {"validation": validation, "checklist": checklist}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@api_router.get("/kb")
async def list_kb_guides(kb: KBDep) -> dict[str, Any]:
    return kb.list_guides()


@api_router.get("/kb/{doc_id}")
async def read_kb_doc(
    doc_id: Annotated[str, ApiPath(description="Document identifier")],
    kb: KBDep,
) -> dict[str, Any]:
    try:
        return kb.read_doc(doc_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@api_router.get("/mcp/tools")
async def list_mcp_tools() -> list[MCPToolInfo]:
    async with open_mcp_stdio_session() as session:
        tools = await session.list_tools()
    return [
        MCPToolInfo(
            name=t.name,
            title=t.title,
            description=t.description,
            input_schema=t.input_schema,
        )
        for t in tools
    ]


@api_router.post("/agent/run")
async def run_agent(
    request: AgentRunRequest,
    settings: SettingsDep,
) -> AgentRunResult:
    runner = BoundedAgentRunner(settings=settings)
    try:
        return await runner.run(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="Bounded Hackathon & Student Project Assistant backed by an official MCP server.",
        max_body_size=1_048_576,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    application.include_router(api_router)

    if settings.frontend_dir.exists():
        application.frontend("/", directory=settings.frontend_dir, check_dir=False)

    return application


app = create_app()
