# HackSprint 2026 — Official Rules & Eligibility

## Team Composition & Eligibility
- Teams must consist of **1 to 4 enrolled students** (undergraduate, graduate, or bootcamp).
- Cross-university teams are permitted, provided every member registers on the hackathon portal before the **Team Lock** deadline.
- Each participant may belong to **only one team** and submit **only one project**.

## Originality & Open-Source Policy
- All application code, prompts, and MCP tool integrations must be written during the 36-hour hackathon window.
- Pre-existing public libraries, frameworks (such as FastAPI, React, or the official MCP SDK), and open-weight models are allowed and encouraged.
- Any pre-built templates or starter kits used must be disclosed in the project `README.md` under an **Acknowledgements** section.
- Every repository must include an OSI-approved license file (`MIT`, `Apache-2.0`, or `BSD-3-Clause`) at the repository root.

## AI & Bounded Agent Requirements
- Projects using AI assistants or tool-calling agents must enforce **explicit execution bounds** (maximum steps, token budgets, or wall-clock timeouts) to prevent runaway loops during live judging.
- Answers that reference hackathon rules, project documentation, or submission statuses must include **verifiable source citations** (document ID, section heading, or tool record ID).
- Hardcoding or fabricating tool outputs is grounds for immediate disqualification.

## Tracks & Submission Freeze
- **Main Tracks**: Developer Tooling & Agents, Campus Life & Education, Climate & Civic Tech, Health & Accessibility.
- All code commits pushed after the **Code Freeze** timestamp will not be evaluated unless a judge requests a hotfix inspection.
- Projects must be runnable locally via `docker compose up` or `uvicorn`, or accessible via a public live demo URL.
