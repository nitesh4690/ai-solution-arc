# Project Instructions for AI Agents

This file provides instructions and context for AI coding agents working on this project.

<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:1105d646 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready              # Find available work 
bd show <id>          # View issue details
bd update <id> --claim  # Claim work
bd close <id>         # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- Use `bd remember` for persistent knowledge — do NOT use MEMORY.md files

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/core-concepts/sync-concepts.md for details and anti-patterns.

## Agent Context Profiles

The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.

- **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
- **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
- **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.

## Session Completion

This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.

1. **File issues for remaining work** - Create beads for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **Handle git/sync by active profile**:
   ```bash
   # Conservative/minimal/default: report status and proposed commands; wait for approval.
   git status

   # Team-maintainer opt-in only, unless current instructions forbid it:
   git pull --rebase
   git push
   git status
   ```
5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step

**Critical rules:**
- Explicit user or orchestrator instructions override this Beads block.
- Do not commit or push without clear authority from the active profile or the current user request.
- If a required sync or push is blocked, stop and report the exact command and error.
<!-- END BEADS INTEGRATION -->


## Build & Test

This is primarily a documentation/skills repository (architecture labs, templates, agent skills) — most lab folders contain Markdown, `.drawio` diagrams, YAML and Terraform with no build step. Root `package.json` only wraps the Draw.io MCP server:

```bash
npm install            # installs @drawio/mcp
npm run mcp:drawio      # launches the Draw.io MCP server directly (normally started by the MCP client instead)
npm test                # trivial placeholder, not a real test suite
```

One lab has an actual Python implementation with real tests — `lab-engineering-implementation/customer-churn-prediction/` (pytest + ruff, `pyproject.toml`):

```bash
cd lab-engineering-implementation/customer-churn-prediction
pip install -e . -r requirements-dev.txt
pytest                         # runs testpaths=["tests"] against src/
pytest tests/unit/test_leakage.py::test_name   # single test
ruff check .                   # lint (line-length 100, terraform/ excluded)
```

Other engineering-implementation labs under `lab-engineering-implementation/` follow the same shape when they contain code (`src/`, `tests/`, `pyproject.toml` or `requirements*.txt`) — check each lab's own directory before assuming a global build command.

## Architecture Overview

This repo delivers an end-to-end enterprise AI solution-architecture framework as four sequential lab stages plus the custom agent skills that produce/consume them:

1. **`lab-ai-algorithm-selection/`** — algorithm/model selection reports per use case (churn, pricing, RAG, anomaly detection, defect detection, invoice reconciliation, fintech advisory), produced by the `ai-algorithm-selector` skill.
2. **`lab-ai-system-designs/`** — enterprise system designs (logical, infra, security, observability, CI/CD, data governance, HA/fallback, multi-agent orchestration, FinOps, model governance/HITL views) plus multi-page `.drawio` diagrams, produced by `ai-system-design-architect`. Some use cases here include real `terraform/`, `pipelines/`, `configs/` scaffolding (e.g. `invoice-reconciliation/`, `saas-ai-platform/`).
3. **`lab-ai-business-strategy/`** — executive business cases, feasibility scoring, risk-adjusted financial models (r-ROI, EMV), TOM/ACMA/MRM governance artifacts, produced by `ai-business-strategy-roadmap` and `ai-strategy-transformation-governance`.
4. **`lab-engineering-implementation/`** — build-ready engineering plans and, where present, actual source implementations (code, tests, Terraform, CI/CD, serving configs), produced by the `ai-engineering-implementation-planner` skill and then the `ai-engineering-implementation` orchestrator skill.

Each use case generally flows top-to-bottom through these four stages: an algorithm recommendation feeds a system design, which feeds a business case and/or an engineering implementation plan, which feeds the actual implementation. Use case names are not always identical across lab folders (e.g. `invoice-reconcililation` vs `invoice-reconciliation` vs `invoice-reconciliation` — note the inconsistent spelling in `lab-ai-algorithm-selection/`), so match by content/topic rather than assuming identical directory names across labs.

### Agent skills (`.agents/skills/`)

Skills are written for Claude, Gemini CLI, Antigravity IDE and Cursor. They chain together rather than standing alone:

- `ai-algorithm-selector`, `ai-system-design-architect`, `ai-business-strategy-roadmap`, `ai-strategy-transformation-governance`, `ai-ml-observability-architect` — the four "design-stage" skills described above, each independently invokable from a problem statement.
- `enterprise-multicloud-infra-architect` — Enterprise Architect skill for the multi-cloud (AWS/Azure/GCP/hybrid) Infrastructure View: 12 critical infra domains incl. networks (IP plan, hub-spoke, interconnect, DNS, edge, segmentation), an Infrastructure Design Document, and an 8-page `.drawio` authored via the drawio MCP (`scripts/infra_drawio.py` scaffolds/validates the file).
- `ai-engineering-implementation-planner` — consumes a problem statement + algorithm recommendation + system design (and its `.drawio` file, via `scripts/drawio_inventory.py`) to produce a build-ready Engineering Implementation Plan with requirement traceability.
- `ai-engineering-implementation` — orchestrator that takes that plan and runs four role sub-skills in strict order, each with a narrow mandate and a hand-off to the next:
  1. `ai-implementation-developer` — API specs, scaffold, source code, unit tests.
  2. `ai-implementation-tester` — independent integration/E2E/AI-eval tests, derived from requirements, never from the code.
  3. `ai-implementation-devops` — CI/CD, IaC validation, release/runbooks, observability; validates/plans only, never applies or deploys without explicit approval.
  4. `ai-implementation-reviewer` — independent final review and approve/reject verdict; reviews only, never fixes.
  `scripts/plan_extract.py` turns the plan's tables into per-role work orders and checks requirement/test ID traceability into the implementation.
- `beads` — task-tracking workflow skill (see Beads section above); `bd prime` is the entry point, not this file.

### MCP integration

Root `mcp.json` and `.claude/mcp.json` configure four MCP servers: **drawio** (`@drawio/mcp`, render/view/modify `.drawio` diagrams), **github** (`@modelcontextprotocol/server-github`), **atlassian** (`@modelcontextprotocol/server-atlassian`), and **google-search**. All secrets are injected via `${env:VAR}` expansion — never hardcode tokens into these files. Note `.claude/mcp.json` and root `mcp.json` have drifted (different google-search package name/env vars); treat root `mcp.json` as current if asked to reconcile them.

## Conventions & Patterns

- Diagrams are multi-page Draw.io XML (`mxGraphModel` format), not static images — edit via the drawio MCP server or `drawio_inventory.py`, not by hand-editing XML blindly.
- Design/implementation skills are explicitly single-responsibility and sequential (planner → developer → tester → devops → reviewer); don't skip a role or let one role edit another's artifacts (e.g. tester never edits production code, reviewer never fixes findings itself).
- The top-level `README.MD` directory structure and lab numbering (`lab1`, `lab2`, …) predates the current `lab-ai-*` / `lab-engineering-implementation` folder names — prefer the actual directory listing over the README when they disagree.
