# CLAUDE.md — Instructions for Claude Code sessions

AI email spam detection: a supervised ML classifier decides the **binary** label (`legitimate` / `spam`, where
spam includes phishing); LLM agents investigate and explain suspicious or uncertain emails and flag likely
phishing as a finding (never a label); FastAPI + PostgreSQL store results; a React dashboard presents them.
The goal and deliverables come from `Project Proposal-1.pdf` via PRD.md.

## Before changing anything

1. Read **PRD.md**, **ARCHITECTURE.md**, and the document for the workstream you are touching:

   | Directory | Owner | Read |
   |---|---|---|
   | `ml/`, `data/`, `artifacts/` | Dev 1 | ML.md |
   | `agents/` | Dev 2 | AGENTS.md |
   | `backend/`, infra, CI | Dev 3 | API.md |
   | `frontend/` | Dev 4 | DASHBOARD.md |
   | `contracts/` | per-schema owner (ARCHITECTURE §4) | ARCHITECTURE.md |

2. Find the task ID in TASKS.md and work only on that task's scope.

## Rules

1. Respect ownership boundaries. Don't rewrite another workstream's implementation. If you need a change there, describe it and stop, or open a PR for the owner to review.
2. Changes to `contracts/`, the DB schema, the API shape or env vars need a PR reviewed by every consumer. Update the OpenAPI snapshot deliberately.
3. When architecture or behaviour changes, update the matching doc in the same PR.
4. Write tests alongside implementation. Run the relevant suite (TESTING.md §1) before saying work is done, and report the actual result, including failures.
5. Never hardcode secrets. All configuration comes from env vars via `pydantic-settings` (Python) or `VITE_*` (frontend). Add new vars to `.env.example`.
6. Keep ML experiments reproducible: config file + seed + data/split hashes + git SHA for every run. Never read the test split outside `ml.scripts.final_test` (one logged exception: the agent gold sampler, PRD D-17).
7. Prompts live only in `agents/prompts/*.md`, versioned and immutable once released. Never put prompts in route handlers or anywhere outside `agents/`.
8. Use typed contracts everywhere: Pydantic on the Python side, generated OpenAPI types on the frontend.
9. **Never fabricate evaluation metrics.** Never present placeholder or mock numbers as project results. Mock data must carry `is_placeholder: true` and a visible MOCK label. If a number doesn't exist yet, say "not yet measured".
10. Don't claim agents improve classification unless TESTING.md §6.2 shows it.
11. Prefer simple implementations. No queues, microservices, Kubernetes, feature stores or MLOps platforms unless the team decides otherwise in PRD §7.
12. Clearly report assumptions you made, decisions you deferred, and unresolved issues at the end of each task. Don't make silent architectural decisions: add them to PRD §7 or §9 as *Proposed*.

## Architecture rules (summary of ARCHITECTURE.md)

- `backend → {ml, agents} → contracts`. `ml` and `agents` have no DB or HTTP code. `agents` doesn't import `ml` internals.
- Agents never set or override the stored label. The ML model never generates natural-language explanations.
- Email content is untrusted: wrap it as data in prompts, render it as plain text in the UI, never log bodies.
- Every evidence quote must pass the substring grounding check (AGENTS.md §5).
- No business logic in React components. Keep it in `frontend/src/lib/` and `frontend/src/api/hooks.ts`.
- Route handlers are thin: validation → service → response.

## Conventions

- Python 3.12, `uv`, ruff (lint + format), mypy (strict for `contracts`, `agents`, `backend`), pytest. Type-hint all public functions.
- TypeScript strict, ESLint + Prettier, Vitest, Playwright.
- Branches: `<area>-<task-id>-<slug>` (e.g. `agents-ag-1-grounding`). Small PRs that reference the task ID.
- LLM provider is Google Gemini via the `google-genai` SDK, imported only in `agents/src/agents/llm.py`. Don't guess SDK method names; check the current docs.

## Definition of done

Code + tests + passing suite + docs updated + env vars documented + any new assumptions listed in the PR description.
