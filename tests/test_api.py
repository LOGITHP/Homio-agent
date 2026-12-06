"""API endpoint tests using FastAPI TestClient."""

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_and_metadata_endpoints() -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["guides_count"] >= 5
    assert body["projects_count"] == 3

    presets = client.get("/api/presets")
    assert presets.status_code == 200
    assert len(presets.json()) >= 5

    projects = client.get("/api/projects")
    assert projects.status_code == 200
    assert any(p["project_id"] == "pulse-ai" for p in projects.json())

    kb = client.get("/api/kb")
    assert kb.status_code == 200
    assert kb.json()["total"] >= 5


def test_mcp_tools_and_agent_run_endpoint() -> None:
    tools_resp = client.get("/api/mcp/tools")
    assert tools_resp.status_code == 200
    names = {t["name"] for t in tools_resp.json()}
    assert "validate_submission" in names
    assert "search_docs" in names

    run_resp = client.post(
        "/api/agent/run",
        json={
            "prompt": "Summarize setup steps from the project docs.",
            "project_id": "pulse-ai",
            "budgets": {"max_steps": 6, "max_tokens": 4000, "max_tool_calls": 8},
        },
    )
    assert run_resp.status_code == 200
    data = run_resp.json()
    assert data["stop_reason"] == "completed"
    assert len(data["citations"]) >= 1
    assert len(data["trace"]) >= 2


def test_frontend_index_served() -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Bounded Hackathon Assistant" in resp.text
