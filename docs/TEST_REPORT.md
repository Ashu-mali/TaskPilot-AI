# TaskPilot AI 2.0 — verification report

## Observed validation (workspace environment)
- Python 3.12.16; FastAPI 0.141.1; Pydantic 2.14.4; LangGraph 1.3.5; httpx 0.29.0; pytest 9.2.0.
- 60/60 automated pytest tests passed. One Starlette TestClient dependency deprecation warning; no test failures.
- 14/14 labelled deterministic demo regression cases passed using scripts/evaluate.py.
- 12/12 HTTP smoke checks passed against a running Uvicorn process using scripts/acceptance.py. This includes serving the index and JavaScript, exact time budget, correction loop, SSE audit events, translations, arithmetic, approval, cross-workspace access rejection, note storage, rejection and memory.
- JavaScript syntax passed node --check.
- The uploaded v1 ZIP was reviewed; v2 is a separate project folder and does not modify its data.

## What was not verified
- No real Ollama or cloud-provider inference was available in this execution environment. The optional LLM path was exercised with successful, malformed, failed, and non-converging mocked responses. A real small model may vary in quality and compatibility.
- Docker daemon and Render hosting were not tested here. Docker/Render configurations and Windows scripts are supplied for the owner's environment.
- Graphical browser automation was attempted but the installed chromium launcher points to a missing executable. The page and assets were served and JS was syntax-checked; full visual/interactive browser QA remains for the user's laptop. The optional Playwright smoke script is included.
- This is a single-process portfolio app. No production performance benchmark, penetration test, high-availability simulation, or general LLM accuracy benchmark was performed.

## Repeat
Use Test.ps1, scripts/evaluate.py and scripts/acceptance.py as documented. The labelled cases are narrow regression checks, not representative accuracy estimates.
