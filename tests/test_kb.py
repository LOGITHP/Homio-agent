"""Unit tests for the deterministic Knowledge Base & Validators."""

from pathlib import Path
import pytest

from app.kb import HackathonKnowledgeBase


DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_list_and_search_docs() -> None:
    kb = HackathonKnowledgeBase(DATA_DIR)
    guides = kb.list_guides()
    assert guides["total"] >= 5

    hits = kb.search_docs("demo video license", top_k=3)
    assert hits["total_matches"] > 0
    assert hits["results"][0]["citation_id"]
    assert hits["results"][0]["line_range"].startswith("L")


def test_read_doc_and_missing_doc_error() -> None:
    kb = HackathonKnowledgeBase(DATA_DIR)
    doc = kb.read_doc("project-setup")
    assert "uv sync" in doc["content"]
    assert doc["citation_id"].startswith("project-setup#")

    with pytest.raises(ValueError, match="not found"):
        kb.read_doc("nonexistent-doc")


def test_validate_submission_scores() -> None:
    kb = HackathonKnowledgeBase(DATA_DIR)

    green = kb.validate_submission("greenroute")
    assert green["ready_to_submit"] is True
    assert green["readiness_score"] == 100
    assert green["missing_blockers"] == []

    pulse = kb.validate_submission("pulse-ai")
    assert pulse["ready_to_submit"] is False
    blocker_ids = {b["check_id"] for b in pulse["missing_blockers"]}
    assert blocker_ids == {"env_example", "demo_video"}

    campus = kb.validate_submission("campus-copilot")
    assert campus["ready_to_submit"] is False
    assert campus["readiness_score"] < pulse["readiness_score"]


def test_check_deadlines_deterministic() -> None:
    kb = HackathonKnowledgeBase(DATA_DIR)
    res = kb.check_deadlines(reference_time="2026-12-06T14:00:00Z")
    by_id = {m["id"]: m for m in res["milestones"]}
    assert by_id["team-lock"]["urgency"] == "passed"
    assert by_id["code-freeze"]["urgency"] == "urgent"
    assert by_id["live-expo"]["urgency"] == "upcoming"
