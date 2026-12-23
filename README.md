# TaskPilot AI 2.0

A local-first, supervised multi-agent task workspace built with **LangGraph, FastAPI, Pydantic and SQLite**. It turns a goal into a bounded task workflow with specialist tools, actual review checks, revision loops, human approval and private persistent workspace memory.

Built to demonstrate AI engineering and software reliability in an internship portfolio. This is a single-instance portfolio application, not a production enterprise agent platform.

## What changed from v1

| v1 | v2 |
|---|---|
| Fixed Planner → Worker → Reviewer sequence | Supervisor selects a route; conditional graph edges pause, execute, revise, or stop |
| Generic demo templates | Executable tools for timed schedules, project briefs, restricted arithmetic, limited phrasebook translation, action checklists, and local notes |
| Reviewer always reports success in demo | Route-specific checks, structured model review, at most two corrective revisions |
| Any guest could read run history | Private random-token guest sessions and optional registered accounts; ownership checks on runs, events, approvals, memory and metrics |
| Run history only | Explicit saved preferences plus bounded recall of relevant past completed outcomes |
| Animated timeline after response | Actual persisted node events delivered over SSE, with a polling fallback |
| Text parsing of model outputs | Pydantic JSON schemas, bounded retry and model call budget |
| Cloud LLM key required | Offline demo, key-free local Ollama, optional OpenAI-compatible provider |
| 10 tests | 60 automated checks, 14 labelled offline cases and 12 live HTTP smoke checks |

## Quick start on Windows (recommended)

You already have Docker Desktop and Ollama if you built NexusRAG. This app uses a separate port **8011** by default, so it need not stop NexusRAG.

1. Extract the ZIP to a new directory (for example `D:\TaskPilot_AI`).
2. Start Docker Desktop and wait for the engine.
3. Open Command Prompt in the extracted **TaskPilot_AI** folder (the one containing Setup.ps1 and compose.yaml).

```cmd
powershell -ExecutionPolicy Bypass -File .\Setup.ps1
```

Open **http://localhost:8011** if it doesn't open automatically. The default is offline demo mode; no API key, model download or account is required. A browser guest workspace is created automatically.

To stop without deleting data: `docker compose stop`. To start again: `docker compose up -d --wait`. A named volume persists the database. Do not use `docker compose down -v` unless you intend to erase its data.

If the port is occupied, edit `TASKPILOT_PORT` in `.env` (e.g. 8012), then rerun Setup.ps1. Failed startup? Run `docker compose logs --tail=100 taskpilot`. Setup.ps1 does not terminate other applications.

### Enable a real local model (optional)

The offline route is intentionally not an LLM. For a real model, run Ollama on the host. Your existing small model can be used:

```cmd
ollama list
ollama pull qwen2.5:3b
```

Only pull the model if it isn't already installed. Edit `.env` in the project folder:

```dotenv
TASKPILOT_PROVIDER=ollama
LLM_BASE_URL=http://host.docker.internal:11434/v1
LLM_MODEL=qwen2.5:3b
LLM_API_KEY=
TASKPILOT_GUEST_LLM=0
```

```cmd
docker compose up -d --force-recreate taskpilot
```

In TaskPilot, click the guest account button and **Register** (use a unique project password). Your current guest history stays in that registered workspace. Select **LLM mode** in the new task composer. Try "Write a short professional introduction for an AI/ML internship candidate with Python and RAG experience." This uses the model supervisor, worker and reviewer. Tool-backed routes preserve exact deterministic tool results and use the model for routing/planning; the local calculator is not replaced by an LLM.

If the model is unreachable from Docker, first try the native setup below. If the provider fails during planning, the workflow explicitly falls back to demo before any tools execute. Failure after planning is reported as failed/unconfirmed, not a fabricated result. A small model may return invalid JSON; one repair attempt is made. No paid provider is required.

### Native Windows (without Docker)

Python 3.11 or 3.12:

```cmd
powershell -ExecutionPolicy Bypass -File .\Run-Local.ps1
```

For native Ollama mode, run Ollama and then:

```cmd
powershell -ExecutionPolicy Bypass -File .\Run-Local.ps1 -Mode ollama
```

Native Python uses its own database in `data/`; Docker uses its named volume. They are separate workspaces. The demo mode is the fastest way to validate the app. Register to access real LLM mode unless the operator explicitly allows guests.

### Optional OpenAI-compatible cloud provider

Set `TASKPILOT_PROVIDER=openai`, a compatible `LLM_BASE_URL` (ending in /v1), `LLM_MODEL` and `LLM_API_KEY` server-side. In Docker edit .env; native mode set environment variables before launching. Never publish real keys. Cloud mode may send the goal, selected memory and draft to the provider and may incur charges; use local/demo for private data. Public deployments should remain demo-only by default. Some providers have different payload requirements; the adapter expects chat/completions and text JSON.

## Try these scenarios

| Goal | Expected behaviour |
|---|---|
| Create a 3-day plan to revise SQL, only 20 minutes per day | Every scheduled day totals exactly 20 minutes |
| Draft a project proposal for a RAG chatbot for college students | Concrete proposal; reviewer requests measurable success criteria; worker revises |
| Calculate (125 * 8) / 4 + 15 | Exact result 265 |
| Translate 'hello' into Spanish | hola from the built-in phrasebook |
| Save note: prepare for my interview tomorrow | Mandatory approval; note only saved after approval and successful review |
| Make a 365-day study plan | Needs input: supported range is 1–30 days |
| What is the weather right now? | Offline mode refuses unsupported live external data |
| Write a brief professional introduction | Enable LLM mode for free-form text generation and review |

**Memory test:** Go to Memory. Save "SQL study preference: 25 minutes per day". Run "Study SQL for 2 days and use my preferences". The retrieved preference appears in the run; the schedule uses 25 minutes if no explicit goal budget overrides it. Delete the preference using Forget.

**Approval test:** Start the note example, reject it, then check Analytics → Approved notes. No note is saved. Start another note, approve, and verify that it appears. Close/restart the app while a run is awaiting approval; its state remains available in history.

**Revisions:** A first proposal draft deliberately follows a normal draft-and-review workflow. The reviewer checks for missing success criteria, then routes the worker back to add a measurable evaluation section. The loop is bounded at two retries. An unconfirmed draft is never labelled complete.

## Architecture

```mermaid
flowchart TD
 U[Goal + mode + constraints] --> S[Supervisor: specialist route]
 S --> P[Planner: extract constraints]
 P --> G{Need human approval?}
 P -->|Unsupported or invalid| N[Needs input]
 G -->|Yes| A[Persist state / await decision]
 A -->|Reject| X[Rejected; no pending action]
 A -->|Approve| T[Resume at permitted tools]
 G -->|No| T
 T -->|Tool error| N
 T --> W[Worker: concrete draft]
 W --> R[Reviewer: route checks / model review]
 R -->|Needs correction, budget left| V[Supervisor revision]
 V --> W
 R -->|Checks pass| F[Complete / atomic note save]
 R -->|Budget exhausted| Z[Unconfirmed draft]
 F --> DB[(SQLite: runs, memory, audit, notes)]
 A --> DB
 S --> DB
 DB --> SSE[Server-sent events] --> UI[Browser workspace]
```

The graph is a real LangGraph StateGraph using Pydantic state. Nodes return partial updates. Every node update is committed to SQLite alongside an audit event. For approvals, the graph takes an END branch and the persisted state is resumed at the approval-resume node; this is an explicit application-managed persistence/resume approach, not LangGraph native checkpointer/interrupt. A background executor runs at most four queued/running tasks at once; SSE broadcasts stored events scoped to the owner. Reconnects can replay using Last-Event-ID. On restart incomplete active work is marked interrupted rather than silently replayed; waiting approvals survive and remain actionable.

### Agent roles and tools

- Supervisor selects the allowed skill/route. In real-LLM mode it validates a structured route and plan.
- Planner extracts exact day and daily-minute constraints for study, enforces supported limits, and prepares the proposed actions.
- Tools use a dedicated allowlist per route. Independent read-only tools execute concurrently in a bounded pool. The calculator parses only safe numeric AST operators; there is no eval, arbitrary code, arbitrary web search, network action or shell tool.
- Worker returns a concrete structured draft. Tool-backed output is preserved, and free-form LLM mode uses a validated Draft schema.
- Reviewer checks concrete route constraints (daily time totals, actual translation/calculation, proposal success criteria, note approval). For open text, a separate model review uses a validated Review schema. It is a heuristic judge, not proof of factual accuracy.
- Approval is configurable for read-only workflows, mandatory for notes. The approval note is recorded in the audit trail, not instructions changing the reviewed plan. Reject and create a new goal if the plan itself must change. Note storage is transactional and idempotent by run ID.
- Memory retrieves at most three relevant records using token overlap and saved preferences. This is lexical recall, not vector semantic search or unlimited memory. Run outcomes are saved only when the user enables memory.

### REST endpoints

| Method | Endpoint | Result |
|---|---|---|
| GET | /api/session | Creates or reads browser guest session |
| POST | /api/auth/register, /login, /logout | Account/session actions (paths start /api/auth/) |
| POST | /api/runs | Queue goal; returns run ID |
| GET | /api/runs | Own recent runs |
| GET | /api/runs/{id} | Own run state |
| GET | /api/runs/{id}/events | SSE replay/live event stream |
| POST | /api/runs/{id}/approval | Approve or reject exactly once |
| GET, POST | /api/memory | List/save workspace memory |
| DELETE | /api/memory/{id} | Forget own memory |
| GET | /api/metrics | Own activity and approved notes |
| GET | /api/health | Health/configuration (no keys) |

API docs: http://localhost:8011/docs (the strict CSP may prevent Swagger CDN assets on an offline/no-network page; the JSON schema is at /openapi.json). API examples: `python scripts/acceptance.py http://127.0.0.1:8011`.

## Tests and evaluation

```cmd
powershell -ExecutionPolicy Bypass -File .\Test.ps1
```

Native:

```cmd
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe scripts\evaluate.py
```

With a running local server, `.venv\Scripts\python.exe scripts\acceptance.py http://localhost:8011` performs 12 live HTTP checks in a new guest workspace, not your existing account.

Included: 60 automated tests (tool security, exact schedules, conditional routing and revision, auth, tenant isolation, durable approval resume, memory, SSE, request validation, model adapter mocks and bounded failures), 14 labelled demo regression cases, and a 12-check live HTTP script. See docs/TEST_REPORT.md for observed results and coverage limits. CI configuration exists; GitHub Actions has not been run from this environment. Optional Playwright browser smoke script is in scripts/browser_smoke.py.

## Deployment and persistence

Docker Compose is intended for one instance on your laptop. The default port is bound to loopback. Render configuration is included for a stateless public **demo-only** deployment. Create a Docker web service from your GitHub repo or a Blueprint using render.yaml; confirm available plan and settings in your Render account before deploying. Set secure cookies over HTTPS. On an ephemeral file system, SQLite sessions/history may reset on restart; use a durable disk or migrate to PostgreSQL for persistent hosted use. Do not use multiple Uvicorn workers or replicas with this SQLite/background-worker design. Public LLM mode needs a stronger usage/control policy.

### Security and limitations

- Guest tokens are random, stored as hashes and delivered in HttpOnly/SameSite cookies; account passwords use salted scrypt. Registering preserves the guest workspace. No email verification/recovery or separate roles are implemented. Local HTTP defaults to non-Secure cookie; enable TASKPILOT_SECURE_COOKIES=1 behind HTTPS.
- Scope checks, JSON request guards, fixed tool registry, input limits, bounded workers/revisions/calls, basic quotas and model failure handling are implemented. This isn't a penetration test or production security audit.
- Demo mode supports only the named routes. Study schedules support 1–30 days and 5–480 minutes/day with common explicit patterns. It is not a complete natural-language constraint solver. The built-in phrasebook is deliberately small. The proposal evaluator checks structural requirements, not truth. No web browsing, real booking, email, infrastructure changes, or external side-effect tools.
- A model can still hallucinate or accept a weak result. Live provider tests require your installed Ollama or valid provider configuration. Tests do not prove universal accuracy, speed, or multi-user scale.
- SQLite is durable locally, but there is no distributed queue, semantic vector memory, enterprise identity, or full data lifecycle management. Run and audit history remain stored in the user's workspace; memory entries can be forgotten. Back up the named volume, or delete it deliberately to reset the application.
- Observability shows actual node timings, run state, revisions, and provider-reported tokens, not fabricated benchmark scores or vendor cost estimates.
- Frontend uses plain HTML/CSS/JS (no build step) to keep local setup simple; responsive dashboard includes history, current execution, approval, tool outputs, memory and analytics.

## Files

```text
app/       config, schemas, store, tools, llm, graph and API
static/    responsive dashboard
tests/     automated backend and mocked provider tests
scripts/   evaluation, live HTTP smoke and optional browser smoke
docs/      architecture, interview talking points and verification
compose.yaml, Dockerfile, render.yaml, Setup.ps1, Run-Local.ps1, Test.ps1
.github/workflows/ci.yml
```

## Interview summary

"I upgraded TaskPilot from a linear Planner–Worker–Reviewer prototype into a supervised task workflow. LangGraph dynamically routes goals, executes allowlisted tools, persists approval states, and loops through revision when the reviewer finds missing requirements. Auth and private memory are scoped by workspace. Offline mode uses deterministic tools; optional local LLM mode adds structured model-based planning and free-form generation/review. The project was developed with AI assistance; I can demonstrate the actual workflow and explain its constraints and tests."

See docs/INTERVIEW_GUIDE.md. Do not claim real external automation, a production security audit, deployment or live model performance unless you personally verify them.
