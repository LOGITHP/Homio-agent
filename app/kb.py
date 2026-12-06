"""Deterministic Knowledge Base, Checklist, Deadline, and Submission Validator."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


TOKEN_RE = re.compile(r"[a-z0-9]+")

DOC_CATEGORIES = {
    "hackathon-rules": "rules",
    "submission-guide": "submission",
    "project-setup": "setup",
    "judging-rubric": "judging",
    "api-architecture": "architecture",
}


@dataclass(frozen=True)
class DocSection:
    """Indexed markdown section with line range for exact citations."""

    doc_id: str
    title: str
    category: str
    path: str
    heading: str
    anchor: str
    start_line: int
    end_line: int
    content: str


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "overview"


def _tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def _parse_iso(ts: str) -> datetime:
    normalized = ts.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_delta(seconds: float) -> str:
    abs_sec = int(abs(seconds))
    hours, rem = divmod(abs_sec, 3600)
    minutes = rem // 60
    if hours >= 24:
        days, rem_hours = divmod(hours, 24)
        return f"{days}d {rem_hours}h {minutes}m"
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


class HackathonKnowledgeBase:
    """Loads markdown guides, deadlines, and hackathon project records from disk."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.docs_dir = self.data_dir / "docs"
        self.projects_dir = self.data_dir / "projects"
        self.deadlines_path = self.data_dir / "deadlines.json"

    def _load_sections(self) -> list[DocSection]:
        if not self.docs_dir.exists():
            return []
        sections: list[DocSection] = []
        for md_path in sorted(self.docs_dir.glob("*.md")):
            doc_id = md_path.stem
            category = DOC_CATEGORIES.get(doc_id, "general")
            rel_path = f"data/docs/{md_path.name}"
            lines = md_path.read_text(encoding="utf-8").splitlines()
            doc_title = doc_id.replace("-", " ").title()
            for line in lines:
                if line.startswith("# "):
                    doc_title = line[2:].strip()
                    break

            current_heading = doc_title
            current_start = 1
            buffer: list[str] = []

            def flush(end_line: int) -> None:
                body = "\n".join(buffer).strip()
                if body:
                    sections.append(
                        DocSection(
                            doc_id=doc_id,
                            title=doc_title,
                            category=category,
                            path=rel_path,
                            heading=current_heading,
                            anchor=_slugify(current_heading),
                            start_line=current_start,
                            end_line=end_line,
                            content=body,
                        )
                    )

            for idx, line in enumerate(lines, start=1):
                if line.startswith("## "):
                    flush(idx - 1)
                    current_heading = line[3:].strip()
                    current_start = idx
                    buffer = [line]
                else:
                    buffer.append(line)
            flush(len(lines))
        return sections

    def list_guides(
        self,
        category: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        """List available guides/docs with section metadata."""
        sections = self._load_sections()
        grouped: dict[str, dict[str, Any]] = {}
        for sec in sections:
            if category and sec.category != category.lower().strip():
                continue
            entry = grouped.setdefault(
                sec.doc_id,
                {
                    "doc_id": sec.doc_id,
                    "title": sec.title,
                    "category": sec.category,
                    "path": sec.path,
                    "sections": [],
                },
            )
            entry["sections"].append(
                {
                    "heading": sec.heading,
                    "anchor": sec.anchor,
                    "lines": f"L{sec.start_line}-L{sec.end_line}",
                }
            )
        all_docs = list(grouped.values())
        sliced = all_docs[offset : offset + limit]
        return {
            "total": len(all_docs),
            "count": len(sliced),
            "offset": offset,
            "guides": sliced,
            "citation": f"kb:guides({len(sliced)}/{len(all_docs)})",
        }

    def search_docs(
        self,
        query: str,
        category: str | None = None,
        top_k: int = 5,
    ) -> dict[str, Any]:
        """Deterministic TF-IDF/keyword search over indexed markdown sections."""
        query_tokens = _tokenize(query)
        sections = [
            s
            for s in self._load_sections()
            if not category or s.category == category.lower().strip()
        ]
        if not query_tokens or not sections:
            return {
                "query": query,
                "total_matches": 0,
                "results": [],
            }

        # Document frequency for simple IDF weighting
        doc_freq: dict[str, int] = {}
        sec_tokens: list[list[str]] = []
        for sec in sections:
            tokens = _tokenize(f"{sec.title} {sec.heading} {sec.content}")
            sec_tokens.append(tokens)
            for tok in set(tokens):
                doc_freq[tok] = doc_freq.get(tok, 0) + 1

        total_secs = len(sections)
        scored: list[tuple[float, DocSection]] = []
        for sec, tokens in zip(sections, sec_tokens):
            if not tokens:
                continue
            token_counts: dict[str, int] = {}
            for tok in tokens:
                token_counts[tok] = token_counts.get(tok, 0) + 1

            heading_tokens = set(_tokenize(f"{sec.title} {sec.heading}"))
            score = 0.0
            matched_terms: list[str] = []
            for qt in set(query_tokens):
                tf = token_counts.get(qt, 0)
                if tf > 0:
                    matched_terms.append(qt)
                    idf = math.log((total_secs + 1) / (doc_freq.get(qt, 0) + 1)) + 1.0
                    heading_boost = 1.6 if qt in heading_tokens else 1.0
                    score += (1.0 + math.log(tf)) * idf * heading_boost

            # Exact phrase boost
            if query.strip().lower() in sec.content.lower():
                score += 2.5

            if score > 0:
                scored.append((score, sec))

        scored.sort(key=lambda item: (-item[0], item[1].doc_id, item[1].start_line))
        results = []
        for score, sec in scored[:top_k]:
            snippet_lines = [
                ln.strip()
                for ln in sec.content.splitlines()
                if ln.strip() and not ln.startswith("## ")
            ]
            excerpt = " ".join(snippet_lines)[:420]
            if len(" ".join(snippet_lines)) > 420:
                excerpt += "..."
            results.append(
                {
                    "doc_id": sec.doc_id,
                    "title": sec.title,
                    "category": sec.category,
                    "path": sec.path,
                    "heading": sec.heading,
                    "citation_id": f"{sec.doc_id}#{sec.anchor}",
                    "line_range": f"L{sec.start_line}-L{sec.end_line}",
                    "score": round(score, 3),
                    "excerpt": excerpt,
                }
            )

        return {
            "query": query,
            "total_matches": len(scored),
            "results": results,
        }

    def read_doc(self, doc_id: str, section_anchor: str | None = None) -> dict[str, Any]:
        """Read a full markdown document or a specific section by doc_id."""
        clean_id = doc_id.strip().lower()
        sections = [s for s in self._load_sections() if s.doc_id == clean_id]
        if not sections:
            available = sorted({s.doc_id for s in self._load_sections()})
            raise ValueError(
                f"Document '{doc_id}' not found. Available doc_ids: {', '.join(available)}"
            )

        if section_anchor:
            target = section_anchor.strip().lower()
            matched = [s for s in sections if s.anchor == target]
            if not matched:
                anchors = [s.anchor for s in sections]
                raise ValueError(
                    f"Section '{section_anchor}' not found in '{doc_id}'. "
                    f"Available anchors: {', '.join(anchors)}"
                )
            sec = matched[0]
            return {
                "doc_id": sec.doc_id,
                "title": sec.title,
                "path": sec.path,
                "heading": sec.heading,
                "citation_id": f"{sec.doc_id}#{sec.anchor}",
                "line_range": f"L{sec.start_line}-L{sec.end_line}",
                "content": sec.content,
            }

        md_path = self.docs_dir / f"{clean_id}.md"
        full_text = md_path.read_text(encoding="utf-8")
        line_count = len(full_text.splitlines())
        return {
            "doc_id": clean_id,
            "title": sections[0].title,
            "category": sections[0].category,
            "path": sections[0].path,
            "citation_id": f"{clean_id}#L1-L{line_count}",
            "line_range": f"L1-L{line_count}",
            "sections": [
                {"heading": s.heading, "anchor": s.anchor, "lines": f"L{s.start_line}-L{s.end_line}"}
                for s in sections
            ],
            "content": full_text,
        }

    def list_projects(self) -> list[dict[str, Any]]:
        """Return summary metadata for all hackathon projects."""
        if not self.projects_dir.exists():
            return []
        projects = []
        for path in sorted(self.projects_dir.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            checklist = data.get("checklist", [])
            done = sum(1 for item in checklist if item.get("status") == "done")
            projects.append(
                {
                    "project_id": data["project_id"],
                    "name": data["name"],
                    "track": data["track"],
                    "team_size": len(data.get("team_members", [])),
                    "checklist_done": done,
                    "checklist_total": len(checklist),
                }
            )
        return projects

    def _load_project(self, project_id: str) -> dict[str, Any]:
        clean_id = project_id.strip().lower()
        path = self.projects_dir / f"{clean_id}.json"
        if not path.exists():
            available = [p.stem for p in sorted(self.projects_dir.glob("*.json"))]
            raise ValueError(
                f"Project '{project_id}' not found. Available project_ids: {', '.join(available)}"
            )
        return json.loads(path.read_text(encoding="utf-8"))

    def get_checklist(
        self,
        project_id: str,
        status: str | None = None,
        category: str | None = None,
    ) -> dict[str, Any]:
        """Return task/submission checklist items for a project."""
        project = self._load_project(project_id)
        items = project.get("checklist", [])
        filtered = []
        for item in items:
            if status and item.get("status", "").lower() != status.lower().strip():
                continue
            if category and item.get("category", "").lower() != category.lower().strip():
                continue
            filtered.append(item)

        summary = {
            "total": len(items),
            "done": sum(1 for i in items if i["status"] == "done"),
            "pending": sum(1 for i in items if i["status"] == "pending"),
            "blocked": sum(1 for i in items if i["status"] == "blocked"),
        }
        return {
            "project_id": project["project_id"],
            "project_name": project["name"],
            "citation_id": f"project:{project['project_id']}#checklist",
            "summary": summary,
            "filtered_count": len(filtered),
            "items": filtered,
        }

    def check_deadlines(
        self,
        reference_time: str | None = None,
        category: str | None = None,
    ) -> dict[str, Any]:
        """Evaluate hackathon milestones against a deterministic reference timestamp."""
        raw = json.loads(self.deadlines_path.read_text(encoding="utf-8"))
        ref_str = reference_time or raw["default_reference_time"]
        ref_dt = _parse_iso(ref_str)

        evaluated = []
        for m in raw["milestones"]:
            if category and m["category"].lower() != category.lower().strip():
                continue
            due_dt = _parse_iso(m["due_at"])
            delta_sec = (due_dt - ref_dt).total_seconds()
            if delta_sec < 0:
                urgency = "passed"
                time_status = f"passed {_format_delta(delta_sec)} ago"
            elif delta_sec <= 6 * 3600:
                urgency = "urgent"
                time_status = f"due in {_format_delta(delta_sec)}"
            else:
                urgency = "upcoming"
                time_status = f"due in {_format_delta(delta_sec)}"

            evaluated.append(
                {
                    "id": m["id"],
                    "title": m["title"],
                    "category": m["category"],
                    "due_at": m["due_at"],
                    "hard_cutoff": m["hard_cutoff"],
                    "urgency": urgency,
                    "time_status": time_status,
                    "description": m["description"],
                }
            )

        return {
            "hackathon_name": raw["hackathon_name"],
            "reference_time": ref_dt.isoformat().replace("+00:00", "Z"),
            "citation_id": "deadlines:hacksprint-2026",
            "milestones": evaluated,
        }

    def validate_submission(self, project_id: str) -> dict[str, Any]:
        """Deterministically validate project artifacts & checklist blockers against hackathon rules."""
        project = self._load_project(project_id)
        artifacts = project.get("artifacts", {})
        team_members = project.get("team_members", [])

        checks: list[dict[str, Any]] = [
            {
                "check_id": "team_size",
                "label": "Team size within 1-4 registered students",
                "passed": 1 <= len(team_members) <= 4,
                "severity": "blocker",
                "detail": f"{len(team_members)} registered member(s).",
                "rule_citation": "hackathon-rules#team-composition-eligibility",
            },
            {
                "check_id": "public_repo",
                "label": "Public Git repository accessible",
                "passed": bool(artifacts.get("public_repo")) and bool(project.get("repo_url")),
                "severity": "blocker",
                "detail": project.get("repo_url") or "Missing repository URL.",
                "rule_citation": "submission-guide#required-submission-artifacts",
            },
            {
                "check_id": "readme_complete",
                "label": "README.md includes setup instructions & team roster",
                "passed": bool(artifacts.get("readme_present"))
                and bool(artifacts.get("readme_has_setup_and_team")),
                "severity": "blocker",
                "detail": (
                    "README complete."
                    if artifacts.get("readme_present") and artifacts.get("readme_has_setup_and_team")
                    else "README missing setup steps or team roster."
                ),
                "rule_citation": "submission-guide#required-submission-artifacts",
            },
            {
                "check_id": "env_example",
                "label": ".env.example template present without leaked secrets",
                "passed": bool(artifacts.get("env_example_present")),
                "severity": "blocker",
                "detail": (
                    ".env.example present."
                    if artifacts.get("env_example_present")
                    else "Missing .env.example template."
                ),
                "rule_citation": "submission-guide#common-disqualification-pitfalls",
            },
            {
                "check_id": "osi_license",
                "label": "OSI-approved LICENSE file present",
                "passed": bool(artifacts.get("license_present"))
                and artifacts.get("license_type") in {"MIT", "Apache-2.0", "BSD-3-Clause"},
                "severity": "blocker",
                "detail": (
                    f"License: {artifacts.get('license_type')}"
                    if artifacts.get("license_present")
                    else "No OSI license file detected."
                ),
                "rule_citation": "hackathon-rules#originality-open-source-policy",
            },
            {
                "check_id": "architecture_diagram",
                "label": "System architecture diagram included",
                "passed": bool(artifacts.get("architecture_diagram_present")),
                "severity": "warning",
                "detail": (
                    "Architecture diagram found."
                    if artifacts.get("architecture_diagram_present")
                    else "Architecture diagram missing."
                ),
                "rule_citation": "submission-guide#required-submission-artifacts",
            },
            {
                "check_id": "demo_video",
                "label": "3-minute end-to-end demo video URL attached",
                "passed": bool(artifacts.get("demo_video_present"))
                and bool(project.get("demo_video_url")),
                "severity": "blocker",
                "detail": project.get("demo_video_url") or "Missing 3-minute demo video link.",
                "rule_citation": "submission-guide#required-submission-artifacts",
            },
            {
                "check_id": "live_or_docker",
                "label": "Live demo URL or verified Docker startup",
                "passed": bool(artifacts.get("live_url_or_docker_verified")),
                "severity": "blocker",
                "detail": (
                    project.get("live_demo_url") or "Docker startup verified."
                    if artifacts.get("live_url_or_docker_verified")
                    else "No live URL or verified Docker build."
                ),
                "rule_citation": "hackathon-rules#tracks-submission-freeze",
            },
            {
                "check_id": "smoke_tests",
                "label": "Automated smoke tests passing",
                "passed": bool(artifacts.get("smoke_tests_passing")),
                "severity": "blocker",
                "detail": (
                    "Smoke tests passing."
                    if artifacts.get("smoke_tests_passing")
                    else "Smoke tests failing or not run."
                ),
                "rule_citation": "submission-guide#required-submission-artifacts",
            },
        ]

        passed_count = sum(1 for c in checks if c["passed"])
        blockers = [c for c in checks if not c["passed"] and c["severity"] == "blocker"]
        warnings = [c for c in checks if not c["passed"] and c["severity"] == "warning"]
        open_tasks = [
            item
            for item in project.get("checklist", [])
            if item.get("status") in {"pending", "blocked"}
        ]
        readiness_score = round((passed_count / len(checks)) * 100)

        return {
            "project_id": project["project_id"],
            "project_name": project["name"],
            "track": project["track"],
            "citation_id": f"submission:{project['project_id']}",
            "ready_to_submit": len(blockers) == 0,
            "readiness_score": readiness_score,
            "passed_checks": passed_count,
            "total_checks": len(checks),
            "missing_blockers": blockers,
            "warnings": warnings,
            "open_checklist_tasks": open_tasks,
            "checks": checks,
        }
