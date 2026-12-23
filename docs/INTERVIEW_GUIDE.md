# TaskPilot AI 2.0 — interview notes

## 45–60 second pitch
TaskPilot AI takes a goal, selects the right workflow, plans the steps and uses permitted tools to produce an output. A reviewer checks the output and sends it back to the worker if it needs improvement. For important operations such as saving a local note, it pauses and requires human approval. I use LangGraph for the conditional workflow, Pydantic for structured responses, FastAPI for the API, and SQLite for persistent runs, memory and approvals. The demo works without any paid API, and I can connect it to Ollama for model-assisted planning and free-text tasks. I developed the project with AI coding assistance and am learning the workflow and code deeply.

## Questions and simple answers

**Is it really multi-agent?** It is a supervised workflow with separate agent roles and dynamic routes. Offline mode uses deterministic tools and rule-based checks. In real LLM free-form mode, supervisor, worker and reviewer call the model independently with different responsibilities. It is not a swarm of fully autonomous agents.

**Why LangGraph?** A fixed function chain always runs the same way. In LangGraph I can branch by state, pause for human approval, route back to the worker, or end safely. Each node returns only the state changes it owns.

**What is real tool calling?** The tool registry exposes a few allowed functions. For example, a calculator uses a restricted Python syntax parser, and a schedule tool allocates exact minutes. Tool names are selected by route, not passed unchecked from model output. Independent read-only tools can execute in parallel.

**How does the reviewer work?** For a study schedule it checks the number of days and daily minutes; for a proposal it checks required sections including measurable success criteria. For free text in LLM mode it asks a separate reviewer for structured issues and a pass/fail decision. If the draft fails it returns to the worker; after two revisions it stops as unconfirmed. Model review can still be wrong.

**How is human approval implemented?** The state is saved in SQLite at the approval gate and the graph stops. An approval request atomically changes the run to queued and approved; the graph resumes at a different entry node rather than repeating its plan. A rejection terminates it. Saving the local note requires approval, successful review and an atomic insert keyed by run ID. The approval comment is audit data, not a modification to the plan.

**What is persistent memory?** Explicit saved preferences and selected completed-run summaries are stored with a workspace owner ID. Recall uses lexical token overlap and a special explicit reference to preferences. A saved 25-minute study preference is applied only when requested and not overridden by an explicit goal constraint. This is not vector memory.

**How does it protect users?** Browser sessions use random tokens stored hashed, and accounts have salted scrypt password hashes. Every run, event, approval, memory and analytics access is scoped to the authenticated workspace. That doesn't make it enterprise-grade; public use needs broader controls.

**How does streaming work?** The API starts a bounded background worker. Each real LangGraph node update writes an event and state in one transaction. A server-sent event stream reads committed events in sequence; the UI fetches the current snapshot. This is real progress streaming, not raw LLM token streaming.

**How do you manage cost/failures?** Limit active runs, daily LLM requests, calls per run, timeouts and revision loops. On early LLM planning failure, demo fallback is explicitly labelled. Invalid worker/review output after planning cannot silently become a completed result.

**What did you measure?** 60 automated tests, 14 labelled offline cases, 12 live HTTP checks. These are small targeted regression/smoke tests. They don't establish broad LLM accuracy or scalability. For real LLM quality I would compare answers on a labelled dataset and measure task completion, grounding, revision outcomes, latency, and user ratings.

**How would you scale it?** Keep one process for SQLite now. Move state to PostgreSQL, jobs to a durable queue, inference to separate workers, memory to evaluated hybrid retrieval if needed, add per-tenant controls, monitoring and load testing.

**How is it different from NexusRAG?** NexusRAG focuses on retrieval, grounding and citations. TaskPilot focuses on task orchestration, permitted tools, human approval, persistence and revisions. The next LLM gateway project will focus on provider routing and budgets.

## Demo sequence (3–5 minutes)
1. Run the 3-day SQL example with 20 minutes/day; approve and inspect exact time totals.
2. Run the RAG proposal, watch the reviewer ask for success criteria and see revision count 1.
3. Run calculator or translation and inspect tool JSON.
4. Save a note; reject it first, approve another; show analytics and persisted note.
5. Open Memory, save a 25-minute study preference, ask a goal to use it.
6. Optionally demonstrate a real Ollama free-text goal after personally checking it locally.

Be clear about AI-assisted development. Read app/graph.py, app/tools.py, app/store.py and the tests, and practise changing a small feature yourself. Do not claim independently hand-writing every file or verifying a deployment you did not run.
