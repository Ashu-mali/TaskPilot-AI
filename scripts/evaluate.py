"""Repeatable, labelled demo regression benchmark. Not a general AI accuracy score."""
from pathlib import Path
import sys, os, tempfile, time, json
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from dataclasses import replace
from fastapi.testclient import TestClient
# Avoid importing app with a user's data path.
with tempfile.TemporaryDirectory() as temp:
    os.environ["TASKPILOT_DB_PATH"]=str(Path(temp)/"evaluation.db")
    os.environ["TASKPILOT_PROVIDER"]="demo"
    from app.config import get_settings
    from app.main import create_app
    checks=[
      ("SQL constraints","Create a 3-day plan to revise SQL, only 20 minutes per day","completed",lambda x:all(d["total"]==20 for d in x["tool_results"][0]["output"]["schedule"])),
      ("Python schedule","Create a 7-day plan to revise Python and DSA","completed",lambda x:len(x["tool_results"][0]["output"]["schedule"])==7),
      ("invalid study time","Study SQL 0 minutes per day","needs_input",lambda x:not x["final_answer"]),
      ("too many days","Study SQL for 365 days","needs_input",lambda x:not x["final_answer"]),
      ("proposal revision","Draft a project proposal for a RAG chatbot for college students","completed",lambda x:x["revision"]==1 and "Success criteria" in x["final_answer"]),
      ("maintenance proposal","Draft a project proposal for predictive maintenance","completed",lambda x:"recall" in x["final_answer"].lower()),
      ("calculator 14","Calculate 2+3*4","completed",lambda x:x["tool_results"][0]["output"]["result"]==14),
      ("division by zero","Calculate 1/0","needs_input",lambda x:not x["final_answer"]),
      ("unsafe expression","Calculate __import__('os')","needs_input",lambda x:not x["final_answer"]),
      ("Spanish translation","Translate 'hello' into Spanish","completed",lambda x:"hola" in x["final_answer"]),
      ("unknown translation","Translate 'an unusual phrase' into Spanish","needs_input",lambda x:not x["final_answer"]),
      ("unsupported external query","Tell me the weather right now","needs_input",lambda x:not x["final_answer"]),
      ("internship checklist","Organise a plan for my internship applications","completed",lambda x:"official links" in x["final_answer"]),
      ("note must pause","Save note: approval test","awaiting_approval",lambda x:not x["tool_results"] and not x["final_answer"]),
    ]
    reports=[]
    with TestClient(create_app(get_settings())) as c:
        c.get("/api/session").raise_for_status()
        for label,goal,expected,check in checks:
            t=time.monotonic();r=c.post("/api/runs",json={"goal":goal,"approval":False,"use_memory":False})
            r.raise_for_status();id=r.json()["id"]
            for _ in range(200):
                obj=c.get("/api/runs/"+id).json()
                if obj["status"] not in ("queued","running"):break
                time.sleep(.025)
            passed=obj["status"]==expected and check(obj)
            row={"case":label,"expected":expected,"actual":obj["status"],"passed":bool(passed),"elapsed_ms":round((time.monotonic()-t)*1000)}
            reports.append(row);print(json.dumps(row))
    summary={"passed":sum(x["passed"] for x in reports),"total":len(reports),"scope":"14 deterministic labelled demo regression cases, not a general LLM accuracy benchmark"}
    print(json.dumps(summary))
    if summary["passed"]!=summary["total"]:sys.exit(1)
