import time
from fastapi.testclient import TestClient
from app.main import create_app
from app.store import Store

STOP={"completed","awaiting_approval","needs_input","needs_revision","failed","rejected"}
def wait(c,ident,timeout=8):
    for _ in range(int(timeout/.025)):
        r=c.get("/api/runs/"+ident)
        assert r.status_code==200,r.text
        data=r.json()
        if data["status"] in STOP:return data
        time.sleep(.025)
    raise AssertionError("Run did not settle")
def start(c,goal,approval=False,mode="demo",use_memory=True):
    r=c.post("/api/runs",json={"goal":goal,"approval":approval,"mode":mode,"use_memory":use_memory})
    assert r.status_code==201,r.text
    return wait(c,r.json()["id"])

def test_health_and_ui(client):
    assert client.get("/").status_code==200
    assert "Live execution" in client.get("/").text
    assert client.get("/api/health").json()["version"]=="2.0.0"
    assert client.get("/static/app.js").status_code==200

def test_study_reported_bug_fixed(client):
    r=start(client,"Create a 3-day plan to revise SQL, only 20 minutes per day")
    assert r["status"]=="completed"
    assert all(x["total"]==20 for x in r["tool_results"][0]["output"]["schedule"])
    assert "140 minutes" not in r["final_answer"]
    assert r["review"]["passed"]
    assert len(r["tool_results"])==2

def test_real_reviewer_revision(client):
    r=start(client,"Draft a project proposal for a RAG chatbot for college students")
    assert r["status"]=="completed" and r["revision"]==1
    assert "Success criteria" in r["final_answer"] and "Recall@5" in r["final_answer"]
    assert any(s["title"]=="Revision requested" for s in r["steps"])
    assert [s["agent"] for s in r["steps"]].count("Worker")==2

def test_translation_is_answer(client):
    r=start(client,"Translate 'hello' into Spanish")
    assert r["status"]=="completed" and "hola" in r["final_answer"]

def test_unsupported_is_not_completed(client):
    r=start(client,"Tell me the current weather outside")
    assert r["status"]=="needs_input" and r["final_answer"]==""

def test_approval_required_even_if_checkbox_off(client):
    run=start(client,"Save note: my private note")
    assert run["status"]=="awaiting_approval" and not run["tool_results"]
    assert client.get("/api/metrics").json()["artifacts"]==[]
    assert client.post(f"/api/runs/{run['id']}/approval",json={"decision":"approve"}).status_code==200
    final=wait(client,run["id"])
    assert final["status"]=="completed" and final["approved"]
    assert client.get("/api/metrics").json()["artifacts"][0]["text"]=="my private note"
    assert client.post(f"/api/runs/{run['id']}/approval",json={"decision":"approve"}).status_code==409
    assert len(client.get("/api/metrics").json()["artifacts"])==1

def test_reject_no_side_effect(client):
    run=start(client,"Save note: never saved")
    res=client.post(f"/api/runs/{run['id']}/approval",json={"decision":"reject","feedback":"not now"})
    assert res.status_code==200
    assert wait(client,run["id"])["status"]=="rejected"
    assert not client.get("/api/metrics").json()["artifacts"]

def test_pause_resume_after_restart(settings):
    with TestClient(create_app(settings)) as c:
        c.get("/api/session")
        r=start(c,"Calculate 22+20",approval=True)
        assert r["status"]=="awaiting_approval"
        cookies=dict(c.cookies)
    with TestClient(create_app(settings),cookies=cookies) as c:
        assert c.get("/api/runs/"+r["id"]).json()["status"]=="awaiting_approval"
        assert c.post(f"/api/runs/{r['id']}/approval",json={"decision":"approve"}).status_code==200
        assert "42" in wait(c,r["id"])["final_answer"]

def test_tenant_isolation(settings):
    app=create_app(settings)
    with TestClient(app) as a:
        a.get("/api/session");run=start(a,"Save note: confidential")
        ident=a.post("/api/memory",json={"text":"private preference"}).json()["id"]
        with TestClient(app,raise_server_exceptions=True) as b:
            b.get("/api/session")
            assert b.get("/api/runs").json()==[]
            assert b.get("/api/runs/"+run["id"]).status_code==404
            assert b.get("/api/runs/"+run["id"]+"/events").status_code==404
            assert b.post(f"/api/runs/{run['id']}/approval",json={"decision":"approve"}).status_code==404
            assert b.get("/api/memory").json()==[]
            assert b.delete("/api/memory/"+ident).status_code==404
            assert b.get("/api/metrics").json()["total"]==0

def test_memory_recall_and_forget(client):
    m=client.post("/api/memory",json={"text":"SQL study preference: 25 minutes per day"}).json()["id"]
    r=start(client,"Study SQL for 2 days and use my preferences")
    assert r["tool_results"][0]["output"]["minutes"]==25
    assert r["memory"]
    assert client.delete("/api/memory/"+m).status_code==200
    assert all(x["id"]!=m for x in client.get("/api/memory").json())

def test_opt_out_memory(client):
    r=start(client,"Calculate 9*9",use_memory=False)
    assert r["status"]=="completed" and client.get("/api/memory").json()==[]

def test_event_stream(client):
    r=start(client,"Draft a project proposal for a RAG assistant")
    response=client.get(f"/api/runs/{r['id']}/events")
    assert response.status_code==200
    assert "event: settled" in response.text and '"kind": "revise"' in response.text
    assert '"kind": "finish"' in response.text
    assert "text/event-stream" in response.headers["content-type"]

def test_register_login_preserves_workspace(client):
    run=start(client,"Calculate 2+2")
    reg=client.post("/api/auth/register",json={"email":"alice@example.test","password":"not-a-real-password"})
    assert reg.status_code==200
    assert client.get("/api/runs/"+run["id"]).status_code==200
    assert client.post("/api/auth/logout",json={}).status_code==200
    assert client.get("/api/runs").status_code==401
    client.get("/api/session")
    assert client.get("/api/runs").json()==[]
    assert client.post("/api/auth/login",json={"email":"alice@example.test","password":"bad-password"}).status_code==401
    assert client.post("/api/auth/login",json={"email":"alice@example.test","password":"not-a-real-password"}).status_code==200
    assert client.get("/api/runs/"+run["id"]).status_code==200

def test_password_hash_not_plaintext(client):
    client.post("/api/auth/register",json={"email":"hash@example.test","password":"not-a-real-password"})
    with client.app.state.store.connect() as c:
        value=c.execute("SELECT password FROM users WHERE email='hash@example.test'").fetchone()[0]
    assert "not-a-real-password" not in value and ":" in value

def test_validation_and_blocked_llm(client):
    assert client.post("/api/runs",json={"goal":" "}).status_code==422
    assert client.post("/api/runs",json={"goal":"x"*1001}).status_code==422
    assert client.post("/api/runs",json={"goal":"Create a plan","mode":"llm"}).status_code==403
    assert client.post("/api/runs",content="wrong").status_code==415
    assert client.post("/api/runs",json={"goal":"Calculate 1+2"},headers={"Origin":"https://bad.example"}).status_code==403

def test_bad_math_needs_input(client):
    r=start(client,"Calculate 1/0")
    assert r["status"]=="needs_input" and not r["final_answer"]

def test_invalid_days_needs_input(client):
    r=start(client,"Make a 365-day study plan for Python")
    assert r["status"]=="needs_input"

def test_recover_marks_incomplete_failed(settings):
    from app.schemas import WorkflowState
    s=Store(settings.db_path);u,_=s.guest()
    ident=s.new_run(u["id"],WorkflowState(goal="Calculate 1+2"),4,30)
    s.start(ident);s.recover()
    assert s.get(u["id"],ident)["status"]=="failed"

def test_unauthenticated_api(settings):
    with TestClient(create_app(settings)) as c:
        assert c.get("/api/runs").status_code==401
        assert c.post("/api/runs",json={"goal":"Calculate 2+2"}).status_code==401

def test_approval_never_required_for_rejected_run(client):
    r=start(client,"Calculate 3+3",approval=True)
    assert r["status"]=="awaiting_approval"
    assert client.post(f"/api/runs/{r['id']}/approval",json={"decision":"reject"}).status_code==200
    assert not wait(client,r["id"])["tool_results"]

def test_missing_run_returns_404(client):
    r=start(client,"Calculate 5+5",use_memory=False)
    assert client.get("/api/runs/"+r["id"]).json()["status"]=="completed"
    assert client.get("/api/runs/not-a-real-run").status_code==404

def test_queued_run_limit(settings):
    from app.schemas import WorkflowState
    from app.store import Quota
    import pytest
    s=Store(settings.db_path);u,_=s.guest()
    s.new_run(u["id"],WorkflowState(goal="Calculate 1+2"),1,30)
    with pytest.raises(Quota):s.new_run(u["id"],WorkflowState(goal="Calculate 3+4"),1,30)
