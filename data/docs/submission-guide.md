# Submission Checklist & Judging Readiness Guide

## Required Submission Artifacts
Before clicking **Submit Project** on the hackathon portal, every team must verify all 8 required artifacts:
1. **Public Git Repository**: Repository URL is accessible without private invite tokens and contains the full commit history.
2. **Comprehensive README (`README.md`)**: Includes project summary, architecture overview, setup instructions, environment variables, and team member names.
3. **Environment Template (`.env.example`)**: Documents all required keys without committing real secrets or API tokens.
4. **OSI License File (`LICENSE`)**: Present at the root of the repository.
5. **Architecture Diagram**: Clear system diagram (Mermaid, PNG, or SVG) showing how the UI, backend, and MCP/data layer interact.
6. **3-Minute Demo Video**: Unlisted YouTube, Loom, or MP4 link demonstrating the live workflow end-to-end (no slide-only videos).
7. **Live Demo URL or Container Recipe**: Either a deployed Render URL OR a verified `Dockerfile` that starts cleanly on `$PORT`.
8. **Automated Smoke Tests**: At least basic healthcheck and core-logic tests passing before freeze.

## Common Disqualification Pitfalls
- **Missing `.env.example` or leaked API keys** in git history.
- **Broken startup command**: Judges spend at most 3 minutes trying to boot a local repo.
- **Unverified AI claims**: Claiming "grounded answers" without showing the retrieved citations or tool call trace.
- **Missing team roster** on the submission form matching GitHub contributors.

## Pre-Submission Verification Flow
1. Run `validate_submission` against your project ID to catch missing files or unverified URLs.
2. Run `get_checklist` with `status="pending"` or `status="blocked"` to surface unfinished team tasks.
3. Run `check_deadlines` to confirm buffer time remaining before **Code Freeze** and **Portal Submission Cutoff**.
