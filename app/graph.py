"""A real conditional LangGraph workflow. State snapshots support durable human approval."""
from __future__ import annotations
import time, json
from langgraph.graph import StateGraph, START, END
from .schemas import AgentStep, Draft, Plan, Review, WorkflowState
from .tools import classify, ROUTES, execute_tools, study_constraints, arithmetic, ToolError
from .llm import ModelClient, LLMUnavailable

MAX_REVISIONS=2
PLANS={
 "study":["Extract subjects and study-time constraints","Allocate daily learning, practice and recall blocks","Check the schedule against the requested budget"],
 "proposal":["Identify the audience and concrete problem","Draft solution, MVP, stack and milestones","Review risks and add measurable acceptance criteria"],
 "calculation":["Extract and validate the arithmetic expression","Calculate using the restricted calculator","Cross-check the result"],
 "translation":["Identify the phrase and target language","Look up the phrase in the offline phrasebook","Check the result"],
 "action_plan":["Turn the goal into actionable steps","Arrange tasks into a practical checklist","Check scope and next actions"],
 "note":["Extract exactly the requested note","Request explicit approval","Save the approved note in this workspace"],
 "general":["Clarify the requested deliverable","Produce a relevant text-only result","Review against the goal and revise if required"],
 "unsupported":["Identify missing capabilities","Ask the user for a supported goal or LLM mode"],
}
def build_graph(settings):
    def upd(s,agent,title,content,t,items=None,**changes):
        step=AgentStep(agent=agent,title=title,content=content,items=items or [],duration_ms=round((time.perf_counter()-t)*1000),attempt=changes.get("revision",s.revision))
        return {"steps":[*s.steps,step],**changes}
    def supervisor(s):
        t=time.perf_counter()
        kind=classify(s.goal);plan=PLANS[kind];mode=s.mode;note=s.note
        calls=s.llm_calls;tokens=s.tokens
        if mode=="llm":
            client=ModelClient(settings,calls,tokens)
            try:
                # Explicit note/calculation routes cannot be changed by an LLM.
                proposed=client.ask(Plan,"You are a supervisor assigning a text-only task to a specialist. Choose the appropriate route and a concrete 3–6 step plan. Use general for free-form text, unsupported only for requests needing external actions you cannot perform. Do not invent tool capabilities.",{"goal":s.goal,"memory":s.memory,"allowed_routes":list(ROUTES)})
                if kind not in {"note","calculation","study"}:
                    kind=proposed.kind if proposed.kind!="note" else "general"
                    if kind=="translation":kind="general" # real model may translate broader text
                    if kind=="unsupported" and classify(s.goal)=="translation":kind="general"
                plan=PLANS[kind] if kind=="note" else proposed.steps
            except LLMUnavailable:
                mode="demo";note="The configured model failed during planning. Safely restarted in offline demo mode before tool execution."
                kind=classify(s.goal);plan=PLANS[kind]
            calls,tokens=client.calls,client.tokens
        if mode=="demo" and kind=="general":kind="unsupported";plan=PLANS[kind]
        names=ROUTES[kind]
        return upd(s,"Supervisor","Route selected",f"Specialist route: {kind.replace('_',' ')}. "+("Tools: "+", ".join(names) if names else "No executable tools assigned."),t,kind=kind,mode=mode,note=note,plan=plan,selected_tools=names,llm_calls=calls,tokens=tokens,approval_required=s.approval_required or kind=="note")
    def planner(s):
        t=time.perf_counter()
        note="Plan prepared from the goal and permitted tools."
        if s.kind=="unsupported":
            return upd(s,"Planner","More information needed","Offline demo supports study schedules, project proposals, arithmetic, limited phrasebook translation, action checklists and local notes. Rephrase your goal or enable LLM mode.",t,s.plan,status="needs_input",note="Goal is outside the supported task scope.")
        if s.kind=="study":
            try:
                d,m,source,_=study_constraints(s.goal,s.memory)
                note=f"Study constraints: {d} days, {m} minutes per day ({source})."
            except ToolError as e:
                return upd(s,"Planner","Invalid study constraints",str(e),t,s.plan,status="needs_input",note=str(e))
        if s.kind=="note":
            text=s.goal.split(":",1)[-1].strip() if ":" in s.goal else ""
            if not text or len(text)>800:
                return upd(s,"Planner","Note text required","Provide 'Save note: your text' (up to 800 characters).",t,s.plan,status="needs_input",note="Invalid note.")
            note="The proposed local note is exactly:\n"+text
        if s.memory:note+=f"\nRecalled {len(s.memory)} relevant workspace memories. User instructions take precedence."
        return upd(s,"Planner","Execution plan",note,t,s.plan)
    def gate(s):
        t=time.perf_counter()
        if s.approval_required and not s.approved:
            return upd(s,"Approval","Waiting for human decision","Review the plan and tools. Approve to continue, or reject without executing the pending action.",t,status="awaiting_approval")
        return upd(s,"Approval","Approval policy checked","Approved by user." if s.approved else "No approval required for these read-only actions.",t)
    def resume_node(s):
        t=time.perf_counter()
        return upd(s,"Approval","Approved — resuming","Plan approved. Executing the permitted tools."+(" User note recorded: "+s.feedback if s.feedback else ""),t,resume=False)
    def tool_node(s):
        t=time.perf_counter()
        results=execute_tools(s.kind,s.selected_tools,s.goal,s.memory)
        lines=[f"{r.tool}: {'completed' if r.ok else r.error} ({r.duration_ms} ms)" for r in results]
        if any(not r.ok for r in results):
            return upd(s,"Tools","Tool needs input","\n".join(lines),t,tool_results=results,status="needs_input",note="One or more tools could not finish. Change the goal and try again.")
        return upd(s,"Tools","Tool execution", "\n".join(lines) or "Text-only task. No external operations.",t,tool_results=results)
    def canonical(s):
        result={r.tool:r.output for r in s.tool_results if r.ok}
        if s.kind=="study":
            d=result["study_schedule"]
            schedule="\n".join(f"Day {x['day']} — {x['focus']}\n  Learn {x['learn']} min · Practice {x['practice']} min · Recall {x['recall']} min = {x['total']} min" for x in d["schedule"])
            return Draft(title=f"{d['days']}-day study schedule",sections={"Daily budget":f"{d['minutes']} minutes per day ({d['budget_source']}).","Schedule":schedule,"Study tips":"\n".join("- "+x for x in result["study_guidance"]["tips"])})
        if s.kind=="proposal":
            d=result["project_brief"]
            sections={"Problem":d["problem"],"Target users":d["audience"],"Proposed solution":d["solution"],"MVP features":"\n".join("- "+x for x in d["mvp"]),"Technology":d["stack"],"Milestones":"\n".join("- "+x for x in d["milestones"]),"Risks and mitigations":"\n".join("- "+x for x in result["risk_checklist"]["risks"])}
            # The reviewer enforces measurable acceptance criteria; a legitimate second-pass improvement.
            if s.revision:sections["Success criteria"]=d["metric"]
            return Draft(title="Project proposal: "+d["topic"][:150],sections=sections)
        if s.kind=="calculation":
            d=result["calculator"]
            return Draft(title="Calculation",sections={"Result":f"{d['expression']} = {d['result']}"})
        if s.kind=="translation":
            d=result["phrasebook"]
            return Draft(title=f"{d['language'].title()} translation",sections={"Translation":d["translation"],"Source":d["source"]})
        if s.kind=="action_plan":
            d=result["action_checklist"]
            return Draft(title="Action checklist",sections={"Tasks":"\n".join(f"{i}. {x}" for i,x in enumerate(d["tasks"],1)),"Scope":d["scope"]})
        if s.kind=="note":
            d=result["note_preview"]
            return Draft(title="Workspace note",sections={"Note":d["text"],"Scope":d["scope"]})
        raise ValueError("No canonical draft route.")
    def worker(s):
        t=time.perf_counter()
        calls,tokens=s.llm_calls,s.tokens
        # Tool-backed routes keep exact deterministic outputs; LLM mode enhances open text tasks.
        if s.kind=="general":
            client=ModelClient(settings,calls,tokens)
            try:
                draft=client.ask(Draft,"You are the worker. Produce a concrete text deliverable, not merely instructions for it. Respect stated constraints. If asked to perform an external action, state it cannot be executed here. Use the previous draft and review issues to improve it when provided.",{"goal":s.goal,"plan":s.plan,"memory":s.memory,"previous_draft":s.draft.model_dump() if s.draft else None,"issues":s.review.issues if s.review else []})
            except LLMUnavailable as e:
                return upd(s,"Worker","Model unavailable",str(e),t,status="failed",note=str(e),llm_calls=client.calls,tokens=client.tokens)
            calls,tokens=client.calls,client.tokens
        else:draft=canonical(s)
        return upd(s,"Worker","Revised draft" if s.revision else "Draft prepared",draft.render(),t,draft=draft,llm_calls=calls,tokens=tokens)
    def reviewer(s):
        t=time.perf_counter()
        issues=[];calls,tokens=s.llm_calls,s.tokens
        if not s.draft:issues.append("Missing draft.")
        elif s.kind=="study":
            try:
                days,minutes,_,_=study_constraints(s.goal,s.memory)
                data=next(r.output for r in s.tool_results if r.tool=="study_schedule")
                rows=data["schedule"]
                if len(rows)!=days:issues.append("Wrong number of days.")
                for row in rows:
                    if row["total"]!=minutes or sum(row[k] for k in ("learn","practice","recall"))!=minutes:issues.append(f"Day {row['day']} exceeds or misses the time budget.")
                if s.draft.render()!=canonical(s).render():issues.append("Draft differs from verified schedule.")
            except (KeyError,StopIteration,ToolError):issues.append("Schedule evidence is incomplete.")
        elif s.kind=="proposal":
            for heading in ("Problem","Target users","Proposed solution","MVP features","Technology","Milestones","Risks and mitigations","Success criteria"):
                if heading not in s.draft.sections:issues.append(f"Add a concrete {heading.lower()} section.")
        elif s.kind=="calculation":
            d=s.tool_results[0].output
            if arithmetic(d["expression"])!=d["result"] or s.draft.render()!=canonical(s).render():issues.append("Calculation mismatch.")
        elif s.kind in {"translation","action_plan","note"}:
            if s.draft.render()!=canonical(s).render():issues.append("Draft differs from tool result.")
            if s.kind=="note" and not s.approved:issues.append("Human approval is required for note saving.")
        if s.kind=="general" and s.draft:
            client=ModelClient(settings,calls,tokens)
            try:
                critique=client.ask(Review,"You are an independent reviewer. Check the deliverable against the original goal and constraints. Mark passed=false with specific issues if incomplete or claims unsupported external work. Do not blindly approve.",{"goal":s.goal,"draft":s.draft.model_dump()})
                issues.extend(critique.issues)
                if not critique.passed and not critique.issues:issues.append("Reviewer did not confirm the deliverable.")
            except LLMUnavailable as e:
                return upd(s,"Reviewer","Verification unavailable",str(e),t,status="needs_revision",note="Could not confirm the draft. It is not marked complete.",llm_calls=client.calls,tokens=client.tokens)
            calls,tokens=client.calls,client.tokens
        review=Review(passed=not issues,issues=issues[:8],summary="Required checks passed." if not issues else "Draft needs correction: "+"; ".join(issues[:8]))
        return upd(s,"Reviewer","Checks passed" if review.passed else "Revision requested",review.summary,t,review=review,llm_calls=calls,tokens=tokens)
    def revise(s):
        t=time.perf_counter()
        return upd(s,"Supervisor","Routing back to worker","Reviewer identified a gap. The worker will address the listed issues.",t,s.review.issues if s.review else [],revision=s.revision+1)
    def finish(s):
        t=time.perf_counter()
        if not s.review or not s.review.passed or not s.draft:
            return upd(s,"Supervisor","Review limit reached","The draft could not be verified within the revision budget.",t,status="needs_revision",note="Draft remains unconfirmed.")
        artifact=s.tool_results[0].output["text"] if s.kind=="note" and s.approved else ""
        return upd(s,"Supervisor","Completed","Verified workflow result is ready." if s.kind!="general" else "Model review passed; content may still need human verification.",t,status="completed",final_answer=s.draft.render(),artifact_text=artifact)
    graph=StateGraph(WorkflowState)
    for name,fn in [("supervisor",supervisor),("planner",planner),("gate",gate),("resume_approval",resume_node),("tools",tool_node),("worker",worker),("reviewer",reviewer),("revise",revise),("finish",finish)]:graph.add_node(name,fn)
    graph.add_conditional_edges(START,lambda s:"resume_approval" if s.resume and s.approved else "supervisor",{"resume_approval":"resume_approval","supervisor":"supervisor"})
    graph.add_edge("supervisor","planner")
    graph.add_conditional_edges("planner",lambda s:"stop" if s.status=="needs_input" else "gate",{"stop":END,"gate":"gate"})
    graph.add_conditional_edges("gate",lambda s:"pause" if s.status=="awaiting_approval" else "tools",{"pause":END,"tools":"tools"})
    graph.add_edge("resume_approval","tools")
    graph.add_conditional_edges("tools",lambda s:"stop" if s.status=="needs_input" else "worker",{"stop":END,"worker":"worker"})
    graph.add_conditional_edges("worker",lambda s:"stop" if s.status=="failed" else "reviewer",{"stop":END,"reviewer":"reviewer"})
    graph.add_conditional_edges("reviewer",lambda s:"stop" if s.status=="needs_revision" else ("finish" if s.review and s.review.passed or s.revision>=MAX_REVISIONS else "revise"),{"stop":END,"finish":"finish","revise":"revise"})
    graph.add_edge("revise","worker");graph.add_edge("finish",END)
    return graph.compile()

def run_workflow(graph,store,run_id):
    """Stream actual node updates to persistent state and event log."""
    started=store.start(run_id)
    if not started:return
    owner,state=started
    try:
        if not state.resume and state.use_memory:state.memory=store.recall(owner,state.goal)
        for chunk in graph.stream(state,config={"recursion_limit":30},stream_mode="updates"):
            for node,delta in chunk.items():
                if not delta:continue
                state=WorkflowState.model_validate({**state.model_dump(),**delta})
                store.persist(run_id,state,node)
    except Exception:
        # Never publish traceback, provider configuration or secret to the browser.
        import logging
        logging.getLogger(__name__).exception("Workflow %s failed",run_id)
        state.status="failed";state.note="Workflow stopped safely. See server logs; start a new run."
        try:store.persist(run_id,state,"failed")
        except Exception:pass
