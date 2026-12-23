"""TaskPilot API, isolated sessions, worker pool, persistent SSE progress."""
import asyncio, json, time
from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from fastapi import FastAPI, Request, Response, HTTPException, Depends, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from .config import get_settings
from .schemas import RunRequest, Credentials, Approval, MemoryInput, WorkflowState
from .store import Store, Conflict, Quota, COOKIE, TERMINAL
from .graph import build_graph, run_workflow

STATIC=Path(__file__).resolve().parent.parent/"static"

def create_app(settings=None):
    settings=settings or get_settings()
    store=Store(settings.db_path)
    graph=build_graph(settings)
    @asynccontextmanager
    async def lifespan(app):
        store.recover()
        app.state.pool=ThreadPoolExecutor(max_workers=settings.max_active,thread_name_prefix="taskpilot")
        yield
        app.state.pool.shutdown(wait=True)
    app=FastAPI(title="TaskPilot AI",version="2.0.0",description="Durable supervised AI task workflow.",lifespan=lifespan)
    app.state.store=store
    def cookie(response,token):
        response.set_cookie(COOKIE,token,max_age=30*86400,httponly=True,secure=settings.secure_cookies,samesite="strict",path="/")
    @app.middleware("http")
    async def safety(request,call_next):
        # Same-origin browser mutations. No CORS. JSON content prevents simple cross-site posts.
        if request.method in {"POST","DELETE","PUT","PATCH"}:
            if request.headers.get("sec-fetch-site")=="cross-site":return JSONResponse(status_code=403,content={"error":"Cross-site request rejected."})
            origin=request.headers.get("origin")
            if origin:
                from urllib.parse import urlsplit
                if urlsplit(origin).netloc.lower()!=request.headers.get("host","").lower():
                    return JSONResponse(status_code=403,content={"error":"Origin not allowed."})
            if request.method in {"POST","PUT","PATCH"} and not request.headers.get("content-type","").lower().startswith("application/json"):
                return JSONResponse(status_code=415,content={"error":"Use application/json."})
            try:
                if int(request.headers.get("content-length","0"))>16000:return JSONResponse(status_code=413,content={"error":"Request too large."})
            except ValueError:return JSONResponse(status_code=400,content={"error":"Invalid Content-Length."})
        res=await call_next(request)
        res.headers["X-Content-Type-Options"]="nosniff"
        res.headers["Referrer-Policy"]="no-referrer"
        res.headers["X-Frame-Options"]="DENY"
        res.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        if request.url.path.startswith("/api/"):res.headers["Cache-Control"]="no-store"
        return res
    @app.exception_handler(RequestValidationError)
    async def validation(request,exc):
        return JSONResponse(status_code=422,content={"error":"Invalid input. Check the required fields and length limits."})
    @app.exception_handler(Conflict)
    async def conflict(request,exc):return JSONResponse(status_code=409,content={"error":str(exc)})
    @app.exception_handler(Quota)
    async def quota(request,exc):return JSONResponse(status_code=429,content={"error":str(exc)})
    def owner(request:Request):
        u=store.user(request.cookies.get(COOKIE))
        if not u:raise HTTPException(401,"Start a workspace session first.")
        return u
    def submit(run_id):
        app.state.pool.submit(run_workflow,graph,store,run_id)
    def found(u,run_id):
        run=store.get(u["id"],run_id)
        if not run:raise HTTPException(404,"Run not found.")
        return run
    @app.get("/",include_in_schema=False)
    def index():return FileResponse(STATIC/"index.html")
    @app.get("/api/health")
    def health():return {"status":"ok","version":"2.0.0","mode":"demo","llm_configured":settings.llm_configured,"provider":settings.provider}
    @app.get("/api/session")
    def session(request:Request,response:Response):
        u=store.user(request.cookies.get(COOKIE))
        if not u:
            store.throttle("guest:"+(request.client.host if request.client else "local"),limit=100,window=600)
            u,token=store.guest();cookie(response,token)
        return {"user":u,"llm_available":settings.llm_configured and bool(u["email"] or settings.guest_llm),"provider":settings.provider,"model":settings.model if settings.llm_configured else None}
    @app.post("/api/auth/register")
    def register(payload:Credentials,request:Request,response:Response,u=Depends(owner)):
        store.throttle("register:"+(request.client.host if request.client else "local"))
        u,token=store.register(u["id"],payload.email,payload.password,request.cookies.get(COOKIE));cookie(response,token);return {"user":u}
    @app.post("/api/auth/login")
    def login(payload:Credentials,request:Request,response:Response):
        store.throttle("login:"+(request.client.host if request.client else "local"))
        result=store.login(payload.email,payload.password,request.cookies.get(COOKIE))
        if not result:raise HTTPException(401,"Invalid email or password.")
        u,token=result;cookie(response,token);return {"user":u}
    @app.post("/api/auth/logout")
    def logout(request:Request,response:Response):
        store.logout(request.cookies.get(COOKIE));response.delete_cookie(COOKIE);return {"ok":True}
    @app.post("/api/runs",status_code=201)
    def create_run(payload:RunRequest,u=Depends(owner)):
        if payload.mode=="llm" and not (settings.llm_configured and (u["email"] or settings.guest_llm)):
            raise HTTPException(403,"LLM mode is not available for this workspace.")
        state=WorkflowState(goal=payload.goal,mode=payload.mode,requested_mode=payload.mode,approval_required=payload.approval,use_memory=payload.use_memory)
        ident=store.new_run(u["id"],state,settings.max_active,settings.max_llm_daily)
        submit(ident)
        return {"id":ident,"status":"queued"}
    @app.get("/api/runs")
    def runs(limit:int=Query(40,ge=1,le=50),u=Depends(owner)):return store.list_runs(u["id"],limit)
    @app.get("/api/runs/{run_id}")
    def get_run(run_id:str,u=Depends(owner)):return found(u,run_id)
    @app.post("/api/runs/{run_id}/approval")
    def approval(run_id:str,payload:Approval,u=Depends(owner)):
        state=store.approval(u["id"],run_id,payload.decision,payload.feedback,settings.max_active)
        if state is None:raise HTTPException(404,"Run not found.")
        if state.status=="queued":submit(run_id)
        return {"id":run_id,"status":state.status}
    @app.get("/api/runs/{run_id}/events")
    async def events(run_id:str,request:Request,after:int=Query(0,ge=0),u=Depends(owner)):
        found(u,run_id)
        cursor=max(after,int(request.headers.get("last-event-id","0"))) if request.headers.get("last-event-id","0").isdigit() else after
        async def stream():
            nonlocal cursor
            started=time.monotonic()
            while time.monotonic()-started<120:
                if await request.is_disconnected():return
                records=store.events(u["id"],run_id,cursor)
                for e in records:
                    cursor=e["seq"]
                    yield f"id: {cursor}\nevent: update\ndata: {json.dumps(e,ensure_ascii=False)}\n\n"
                run=store.get(u["id"],run_id)
                if not run:return
                if run["status"] in TERMINAL|{"awaiting_approval"}:
                    # Re-read once to avoid race between the previous event query and final commit.
                    if store.events(u["id"],run_id,cursor):continue
                    yield "event: settled\ndata: "+json.dumps({"status":run["status"]})+"\n\n";return
                if not records:yield ": keepalive\n\n"
                await asyncio.sleep(.25 if records else .75)
        return StreamingResponse(stream(),media_type="text/event-stream",headers={"X-Accel-Buffering":"no","Cache-Control":"no-cache, no-transform"})
    @app.get("/api/memory")
    def memories(u=Depends(owner)):return store.memories(u["id"])
    @app.post("/api/memory",status_code=201)
    def remember(payload:MemoryInput,u=Depends(owner)):return {"id":store.add_memory(u["id"],payload.text)}
    @app.delete("/api/memory/{ident}")
    def forget(ident:str,u=Depends(owner)):
        if not store.delete_memory(u["id"],ident):raise HTTPException(404,"Memory not found.")
        return {"deleted":True}
    @app.get("/api/metrics")
    def metrics(u=Depends(owner)):return store.metrics(u["id"])
    app.mount("/static",StaticFiles(directory=STATIC),name="static")
    return app

app=create_app()
