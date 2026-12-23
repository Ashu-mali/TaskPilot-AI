"""Small, typed, allowlisted local tools. No shell, arbitrary URLs or external writes."""
import ast, operator, re, time, math
from concurrent.futures import ThreadPoolExecutor
from .schemas import ToolResult

class ToolError(ValueError): pass
TOPICS={
 "python":["variables and types","lists, dictionaries and sets","functions and exceptions","OOP and modules","coding exercises"],
 "sql":["SELECT and filtering","GROUP BY and aggregation","JOINs","subqueries and windows","practice queries"],
 "dsa":["arrays and strings","hash maps","sorting and searching","stacks and queues","trees and graphs"],
 "machine learning":["data cleaning","train/test split","regression and classification","evaluation metrics","model validation"],
 "rag":["chunking and embeddings","BM25 and vector search","hybrid fusion and reranking","citation validation","evaluation"],
 "genai":["tokens and embeddings","LLM prompting","RAG and grounding","agents and tools","evaluation and safety"],
 "deep learning":["neurons and layers","activation and loss","backpropagation","CNNs","model validation"],
}
def classify(goal):
    g=goal.lower()
    if re.match(r"^\s*(?:save|store)\s+(?:a\s+)?note\s*:",g):return "note"
    if re.match(r"^\s*(?:calculate|compute|evaluate)\s+",g):return "calculation"
    if re.match(r"^\s*translate\s+",g):return "translation"
    if re.search(r"\b(proposal|project idea|project brief|pitch)\b",g):return "proposal"
    if re.search(r"\b(study|revise|revision|learn|exam|syllabus|practice|interview prep)\b",g):return "study"
    if re.search(r"\b(plan|organise|organize|checklist|roadmap|prepare)\b",g):return "action_plan"
    return "unsupported"

def study_constraints(goal,memories=()):
    g=goal.lower()
    day=re.search(r"\b(\d{1,4})\s*[- ]?\s*days?\b",g)
    days=int(day.group(1)) if day else 7
    if not 1<=days<=30:raise ToolError("Choose a study period between 1 and 30 days.")
    def get_minutes(s):
        m=re.search(r"\b(\d+(?:\.\d+)?)\s*(minutes?|mins?|hours?|hrs?|h)\s*(?:per|a|each)?\s*(?:day|daily)\b",s.lower())
        if not m:
            m=re.search(r"\b(?:only|just|limit(?:ed to)?|maximum|max)\s+(\d+(?:\.\d+)?)\s*(minutes?|mins?|hours?|hrs?|h)\b",s.lower())
        if not m:return None
        number=float(m.group(1))*(60 if m.group(2).startswith("h") else 1)
        if not number.is_integer():raise ToolError("Use a daily budget in whole minutes.")
        return int(number)
    minutes=get_minutes(goal)
    source="goal"
    if minutes is None and "use my preferences" in g:
        for memory in memories:
            if memory.startswith("Goal:"):continue
            minutes=get_minutes(memory)
            if minutes is not None:source="saved preference";break
    if minutes is None:minutes=60;source="default (not specified)"
    if not 5<=minutes<=480:raise ToolError("Set a study budget from 5 to 480 minutes per day.")
    labels=[]
    for label,units in TOPICS.items():
        if re.search(r"\b"+re.escape(label)+r"\b",g):
            labels.append(label)
    if re.search(r"\bml\b",g) and "machine learning" not in labels:labels.append("machine learning")
    if re.search(r"\bllms?\b",g) and "genai" not in labels:labels.append("genai")
    if labels:
        # Interleave subjects to cover multiple goals even in short schedules.
        topic_units=[f"{label.title()}: {TOPICS[label][i]}" for i in range(5) for label in labels]
    else:
        topic=re.sub(r"^.*?\b(?:revise|learn|study|practice)\s+","",goal,flags=re.I).strip(" .")
        topic=re.split(r"[,;]|\b(?:only|for\s+\d+)\b",topic,1,flags=re.I)[0].strip()
        topic=topic[:110] or "requested topic"
        topic_units=[f"{topic}: {x}" for x in ("fundamentals","worked examples","active practice","weak areas","recall test")]
    return days,minutes,source,topic_units

def study_schedule(goal,memory):
    days,budget,source,units=study_constraints(goal,memory)
    # Include all requested subjects where possible, even if days < subjects.
    slots=[[] for _ in range(days)]
    for i,unit in enumerate(units):slots[i%days].append(unit)
    rows=[]
    for i in range(days):
        subjects=slots[i] or [units[i%len(units)]]
        learn=max(1,budget//2);recall=max(1,budget//5);practice=budget-learn-recall
        rows.append({"day":i+1,"focus":"; ".join(subjects),"learn":learn,"practice":practice,"recall":recall,"total":budget})
    return {"days":days,"minutes":budget,"budget_source":source,"schedule":rows}

def guidance(goal,memory):
    return {"tips":["Test recall without notes before rereading.","Use focused practice and record mistakes.","Adjust the next session using missed questions."],"source":"Built-in study guidance (not web research)"}

def project_brief(goal,memory):
    g=goal.lower()
    topic=re.sub(r"^\s*(?:draft|write|create|make|prepare)\s+(?:a\s+)?(?:project\s+)?(?:proposal|brief)\s*(?:for|about|on)?\s*","",goal,flags=re.I).strip(" .") or goal
    audience="college students" if "college" in g or "students" in g else "intended users (confirm during discovery)"
    if "rag" in g or "document" in g or "chatbot" in g:
        problem=f"{audience.capitalize()} need quick, reliable answers from their documents instead of manually searching long files."
        solution="Build a document question-answering assistant: upload files, extract chunks, retrieve matching evidence, generate a response and show citations. Abstain when evidence is missing."
        mvp=["Document upload and text extraction","Search and retrieval","Answer with verified source references","Feedback and history"]
        stack="Python, FastAPI, local embeddings/LLM, SQLite or PostgreSQL, web UI"
        metric="Measure retrieval Recall@5 and citation support on a labelled test set; record latency and unsupported-question abstention."
    elif any(x in g for x in ("maintenance","sensor","failure")):
        problem="Equipment operators need early warnings from sensor measurements before failures occur."
        solution="Create a sensor-data pipeline, derive past-only features, train a failure-risk model, display predictions and review false alarms."
        mvp=["CSV/sensor ingestion","Time-based data split","Baseline and tree model","Risk dashboard and alert evaluation"]
        stack="Python, Pandas, scikit-learn, FastAPI, dashboard"
        metric="Track failure recall, precision, detection lead time and false alarms on chronological holdout data."
    else:
        problem=f"The proposed project ({topic[:140]}) needs a clearly defined user problem and a testable first release."
        solution=f"Build a focused version of {topic[:160]} with an input, processing or decision step, and a useful output. Validate the problem with representative users before expanding scope."
        mvp=["Collect representative input examples","Implement one end-to-end workflow","Show clear results and failure states","Record feedback"]
        stack="Python backend, appropriate data storage and a responsive web interface"
        metric="Define 10 representative acceptance scenarios, compare task completion with the baseline and record failures."
    return {"topic":topic[:180],"audience":audience,"problem":problem,"solution":solution,"mvp":mvp,"stack":stack,"milestones":["Week 1: validate requirements and build core workflow","Week 2: integrate UI and add error handling","Week 3: run acceptance tests, document limitations and prepare demo"],"metric":metric}
def risk_checklist(goal,memory):
    return {"risks":["Incorrect or incomplete inputs — validate and provide clear errors.","Scope creep — keep MVP small and measure completion.","Sensitive data — restrict access and avoid unnecessary retention.","Unverified results — use representative tests and document limitations."],"source":"Built-in engineering checklist"}

OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,ast.FloorDiv:operator.floordiv,ast.Mod:operator.mod,ast.Pow:operator.pow}
def arithmetic(expr):
    if len(expr)>100 or not re.fullmatch(r"[0-9. +*/%()\-]+",expr):raise ToolError("Use a numeric expression with +, -, *, /, %, ** or parentheses.")
    try: tree=ast.parse(expr.strip(),mode="eval")
    except SyntaxError: raise ToolError("Invalid arithmetic expression.")
    if len(list(ast.walk(tree)))>60:raise ToolError("Expression is too complex.")
    def ev(n):
        if isinstance(n,ast.Constant) and type(n.value) in (int,float): v=n.value
        elif isinstance(n,ast.UnaryOp) and type(n.op) in (ast.UAdd,ast.USub):v=ev(n.operand)*(1 if isinstance(n.op,ast.UAdd) else -1)
        elif isinstance(n,ast.BinOp) and type(n.op) in OPS:
            a,b=ev(n.left),ev(n.right)
            if isinstance(n.op,ast.Pow) and (abs(b)>10 or abs(a)>1e6):raise ToolError("Exponent or base too large.")
            v=OPS[type(n.op)](a,b)
        else:raise ToolError("Unsupported expression.")
        if not isinstance(v,(int,float)) or not math.isfinite(v) or abs(v)>1e12:raise ToolError("Result outside calculation limits.")
        return v
    try:return ev(tree.body)
    except (ZeroDivisionError,OverflowError,ValueError) as e:
        if isinstance(e,ToolError):raise
        raise ToolError("Calculation cannot be completed.") from e
def calculator(goal,memory):
    expr=re.sub(r"^\s*(calculate|compute|evaluate)\s+","",goal,flags=re.I).strip().rstrip("?").strip()
    return {"expression":expr,"result":arithmetic(expr)}
PHRASES={"spanish":{"hello":"hola","thank you":"gracias","good morning":"buenos días","goodbye":"adiós"},"french":{"hello":"bonjour","thank you":"merci","good morning":"bonjour","goodbye":"au revoir"}}
def phrasebook(goal,memory):
    m=re.fullmatch(r"\s*translate\s+['\"]?(.+?)['\"]?\s+(?:into|to)\s+(spanish|french)\s*[.!?]?",goal,re.I)
    if not m:raise ToolError("Demo translation supports a small English-to-Spanish/French phrasebook. Try Translate 'hello' into Spanish, or use LLM mode.")
    phrase,language=m.group(1).strip("'\" ").lower(),m.group(2).lower()
    result=PHRASES[language].get(phrase)
    if not result:raise ToolError("That phrase is not in the demo phrasebook. Use LLM mode for broader translation.")
    return {"phrase":phrase,"language":language,"translation":result,"source":"Built-in phrasebook"}
def action_checklist(goal,memory):
    g=goal.lower()
    if "internship" in g or "job" in g or "portfolio" in g:
        return {"tasks":["Choose 2–3 target roles and list their required skills.","Review your resume and select two matching projects.","Prepare a tailored resume and verified GitHub links.","Make a tracker with company, role, link, deadline and status.","Apply using verified official links; record the outcome.","Practise a 60-second project explanation and follow up appropriately."],"scope":"Planning only; no applications submitted."}
    return {"tasks":[f"Define the desired result for: {goal[:160]}","List required inputs and constraints, then collect missing information.","Choose a small first task and assign a deadline.","Complete each task in dependency order; record blockers.","Check the outcome against the original goal and revise remaining work."],"scope":"Action checklist, not completed external work."}
def note_preview(goal,memory):
    text=goal.split(":",1)[1].strip() if ":" in goal else ""
    if not text or len(text)>800:raise ToolError("Provide note text after 'Save note:' (1–800 characters).")
    return {"text":text,"scope":"A local workspace note; no external action."}
REGISTRY={"study_schedule":study_schedule,"study_guidance":guidance,"project_brief":project_brief,"risk_checklist":risk_checklist,"calculator":calculator,"phrasebook":phrasebook,"action_checklist":action_checklist,"note_preview":note_preview}
ROUTES={"study":["study_schedule","study_guidance"],"proposal":["project_brief","risk_checklist"],"calculation":["calculator"],"translation":["phrasebook"],"action_plan":["action_checklist"],"note":["note_preview"],"general":[],"unsupported":[]}
def execute_tools(kind,names,goal,memory):
    allow=set(ROUTES[kind])
    if len(names)>2 or len(set(names))!=len(names) or not set(names)<=allow:raise ToolError("Tool not allowed for route.")
    def run(name):
        t=time.perf_counter()
        try: return ToolResult(tool=name,ok=True,output=REGISTRY[name](goal,memory),duration_ms=round((time.perf_counter()-t)*1000))
        except ToolError as e:return ToolResult(tool=name,ok=False,error=str(e),duration_ms=round((time.perf_counter()-t)*1000))
        except Exception:return ToolResult(tool=name,ok=False,error="Tool execution failed.",duration_ms=round((time.perf_counter()-t)*1000))
    if not names:return []
    with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(run,names))
