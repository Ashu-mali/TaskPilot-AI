"""Live acceptance against a running TaskPilot instance; uses isolated guest sessions.
Run: python scripts/acceptance.py http://127.0.0.1:8011
Creates disposable demo history in a new guest workspace, not in the user's workspace.
"""
import httpx,time,sys,json
BASE=sys.argv[1] if len(sys.argv)>1 else "http://127.0.0.1:8011"
def wait(c,ident):
    for _ in range(100):
        r=c.get(f"/api/runs/{ident}");r.raise_for_status();d=r.json()
        if d["status"] not in ("running","queued"):return d
        time.sleep(.15)
    raise RuntimeError("Timed out")
def run(c,goal,approval=False):
    r=c.post("/api/runs",json={"goal":goal,"approval":approval,"mode":"demo","use_memory":False})
    r.raise_for_status();return wait(c,r.json()["id"])
def test(name,condition):
    print(json.dumps({"test":name,"passed":bool(condition)},ensure_ascii=False))
    if not condition:raise AssertionError(name)
with httpx.Client(base_url=BASE,timeout=15,trust_env=False) as c,httpx.Client(base_url=BASE,timeout=15,trust_env=False) as other:
    c.get("/api/session").raise_for_status();other.get("/api/session").raise_for_status()
    test("UI and assets",c.get("/").status_code==200 and c.get("/static/app.js").status_code==200)
    r=run(c,"Create a 3-day plan to revise SQL, only 20 minutes per day")
    test("study time budget",r["status"]=="completed" and all(x["total"]==20 for x in r["tool_results"][0]["output"]["schedule"]))
    r=run(c,"Draft a project proposal for a RAG chatbot for college students")
    test("review correction",r["status"]=="completed" and r["revision"]==1 and "Success criteria" in r["final_answer"])
    test("SSE audit events", '"kind": "revise"' in c.get(f"/api/runs/{r['id']}/events").text)
    r=run(c,"Translate 'hello' into Spanish")
    test("translation deliverable","hola" in r["final_answer"])
    r=run(c,"Calculate (125 * 8) / 4 + 15")
    test("calculator deliverable","265" in r["final_answer"])
    r=run(c,"Save note: disposable acceptance test note")
    test("approval pending",r["status"]=="awaiting_approval" and not c.get("/api/metrics").json()["artifacts"])
    test("tenant isolation",other.get("/api/runs/"+r["id"]).status_code==404 and other.get("/api/runs").json()==[])
    c.post(f"/api/runs/{r['id']}/approval",json={"decision":"approve"}).raise_for_status()
    result=wait(c,r["id"])
    test("approve and persist note",result["status"]=="completed" and len(c.get("/api/metrics").json()["artifacts"])==1)
    r=run(c,"Save note: should not be stored")
    c.post(f"/api/runs/{r['id']}/approval",json={"decision":"reject"}).raise_for_status()
    test("reject with no side effect",wait(c,r["id"])["status"]=="rejected" and len(c.get("/api/metrics").json()["artifacts"])==1)
    r=run(c,"Find current weather outside")
    test("unsupported request abstains",r["status"]=="needs_input" and not r["final_answer"])
    test("workspace preference",c.post("/api/memory",json={"text":"Study SQL 25 minutes per day"}).status_code==201 and len(c.get("/api/memory").json())==1)
print("12/12 live HTTP checks passed.")
