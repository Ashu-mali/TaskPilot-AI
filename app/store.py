"""SQLite storage with transactions, scoped workspaces, audit events and durable approval."""
from __future__ import annotations
import hashlib, json, secrets, sqlite3, time, re, hmac
from contextlib import contextmanager
from pathlib import Path
from .schemas import WorkflowState

TERMINAL={"completed","needs_input","needs_revision","rejected","failed"}
COOKIE="taskpilot_session"

class Conflict(Exception): pass
class Quota(Exception): pass

def hash_password(password, salt=None):
    salt=salt or secrets.token_hex(16)
    value=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1,dklen=32).hex()
    return salt+":"+value

def check_password(password, encoded):
    return hmac.compare_digest(hash_password(password,encoded.split(":")[0]),encoded)

def digest(token): return hashlib.sha256(token.encode()).hexdigest()
def now(): return time.time()

class Store:
    def __init__(self,path):
        self.path=path
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript("""
            CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,password TEXT,created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,owner TEXT NOT NULL REFERENCES users(id),expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,owner TEXT NOT NULL REFERENCES users(id),status TEXT NOT NULL,state TEXT NOT NULL,created REAL NOT NULL,updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS runs_owner ON runs(owner,created DESC);
            CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,kind TEXT NOT NULL,data TEXT NOT NULL,created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS events_run ON events(run_id,seq);
            CREATE TABLE IF NOT EXISTS memories(id TEXT PRIMARY KEY,owner TEXT NOT NULL REFERENCES users(id),kind TEXT NOT NULL,text TEXT NOT NULL,created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS memory_owner ON memories(owner,created DESC);
            CREATE TABLE IF NOT EXISTS artifacts(run_id TEXT PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,owner TEXT NOT NULL,text TEXT NOT NULL,created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS login_attempts(bucket TEXT PRIMARY KEY,start REAL NOT NULL,count INTEGER NOT NULL);
            """)
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path,timeout=10)
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=10000")
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()
    def _session(self,c,owner):
        token=secrets.token_urlsafe(32)
        c.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(token),owner,now()+30*86400))
        return token
    def guest(self):
        owner=secrets.token_hex(16)
        with self.connect() as c:
            c.execute("INSERT INTO users VALUES(?,?,?,?)",(owner,None,None,now()))
            return {"id":owner,"email":None},self._session(c,owner)
    def user(self,token):
        if not token or len(token)>128:return None
        with self.connect() as c:
            row=c.execute("SELECT u.id,u.email FROM users u JOIN sessions s ON u.id=s.owner WHERE s.token=? AND s.expires>?",(digest(token),now())).fetchone()
        return dict(row) if row else None
    def register(self,owner,email,password,old_token):
        encoded=hash_password(password)
        try:
            with self.connect() as c:
                c.execute("BEGIN IMMEDIATE")
                changed=c.execute("UPDATE users SET email=?,password=? WHERE id=? AND email IS NULL",(email,encoded,owner)).rowcount
                if not changed: raise Conflict("Sign out before creating another account.")
                c.execute("DELETE FROM sessions WHERE owner=?",(owner,))
                return {"id":owner,"email":email},self._session(c,owner)
        except sqlite3.IntegrityError:
            raise Conflict("An account with this email already exists.")
    def login(self,email,password,old_token=None):
        with self.connect() as c:
            row=c.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
            # Perform comparable hashing for unknown users.
            encoded=row["password"] if row else "0"*32+":"+"0"*64
            valid=check_password(password,encoded)
            if not row or not valid:return None
            if old_token:c.execute("DELETE FROM sessions WHERE token=?",(digest(old_token),))
            return {"id":row["id"],"email":row["email"]},self._session(c,row["id"])
    def logout(self,token):
        if token:
            with self.connect() as c:c.execute("DELETE FROM sessions WHERE token=?",(digest(token),))
    def throttle(self,bucket,limit=12,window=600):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            t=now()
            c.execute("DELETE FROM login_attempts WHERE start<?",(t-86400,))
            row=c.execute("SELECT * FROM login_attempts WHERE bucket=?",(bucket,)).fetchone()
            if not row or row["start"]+window<t:
                c.execute("INSERT OR REPLACE INTO login_attempts VALUES(?,?,1)",(bucket,t));return
            if row["count"]>=limit:raise Quota("Too many requests. Try again later.")
            c.execute("UPDATE login_attempts SET count=count+1 WHERE bucket=?",(bucket,))
    def _event(self,c,run_id,kind,data):
        c.execute("INSERT INTO events(run_id,kind,data,created) VALUES(?,?,?,?)",(run_id,kind,json.dumps(data,ensure_ascii=False),now()))
    def _snapshot(self,row):
        return {"id":row["id"],"status":row["status"],"created_at":row["created"],"updated_at":row["updated"],**json.loads(row["state"])}
    def new_run(self,owner,state,max_active,max_llm_daily):
        run=secrets.token_hex(16);t=now()
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT COUNT(*) FROM runs WHERE status IN ('queued','running')").fetchone()[0]>=max_active:
                raise Quota("All workers are busy. Try again after a run finishes.")
            if c.execute("SELECT COUNT(*) FROM runs WHERE owner=? AND created>?",(owner,t-3600)).fetchone()[0]>=20:
                raise Quota("Workspace run limit reached. Try again later.")
            if c.execute("SELECT COUNT(*) FROM runs WHERE owner=? AND status='awaiting_approval'",(owner,)).fetchone()[0]>=10:
                raise Quota("Resolve an existing approval first.")
            if state.mode=="llm":
                # Count reservations, including runs that later fail or fall back.
                n=c.execute("SELECT COUNT(*) FROM runs WHERE created>? AND json_extract(state,'$.requested_mode')='llm'",(t-86400,)).fetchone()[0]
                if n>=max_llm_daily:raise Quota("Daily LLM run budget reached. Use demo mode.")
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?)",(run,owner,state.status,state.model_dump_json(),t,t))
            self._event(c,run,"queued",{"status":"queued"})
        return run
    def get(self,owner,run):
        with self.connect() as c:row=c.execute("SELECT * FROM runs WHERE owner=? AND id=?",(owner,run)).fetchone()
        return self._snapshot(row) if row else None
    def raw(self,run):
        with self.connect() as c:row=c.execute("SELECT * FROM runs WHERE id=?",(run,)).fetchone()
        return (row["owner"],WorkflowState.model_validate_json(row["state"])) if row else None
    def list_runs(self,owner,limit=40):
        with self.connect() as c:
            rows=c.execute("SELECT * FROM runs WHERE owner=? ORDER BY created DESC LIMIT ?",(owner,limit)).fetchall()
        snapshots=[self._snapshot(r) for r in rows]
        return [{k:s[k] for k in ("id","goal","status","mode","requested_mode","created_at","updated_at","revision","llm_calls","tokens")} for s in snapshots]
    def start(self,run):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE");row=c.execute("SELECT * FROM runs WHERE id=? AND status='queued'",(run,)).fetchone()
            if not row:return None
            state=WorkflowState.model_validate_json(row["state"]);state.status="running"
            c.execute("UPDATE runs SET status=?,state=?,updated=? WHERE id=?",("running",state.model_dump_json(),now(),run))
            self._event(c,run,"running",{"status":"running"})
            return row["owner"],state
    def persist(self,run,state,node):
        """State and event committed together. Only final completion can create a note."""
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT owner,status FROM runs WHERE id=?",(run,)).fetchone()
            if not row or row["status"]!="running":raise Conflict("Run is not active.")
            c.execute("UPDATE runs SET status=?,state=?,updated=? WHERE id=?",(state.status,state.model_dump_json(),now(),run))
            self._event(c,run,node,{"status":state.status,"step":state.steps[-1].model_dump() if state.steps else None})
            if state.status=="completed":
                owner=row["owner"]
                if state.artifact_text and state.approved and state.kind=="note":
                    c.execute("INSERT OR IGNORE INTO artifacts VALUES(?,?,?,?)",(run,owner,state.artifact_text,now()))
                if state.use_memory:
                    c.execute("INSERT INTO memories VALUES(?,?,?,?,?)",(secrets.token_hex(12),owner,"run",f"Goal: {state.goal}\nOutcome: {state.final_answer[:500]}",now()))
                    c.execute("DELETE FROM memories WHERE owner=? AND kind='run' AND id NOT IN (SELECT id FROM memories WHERE owner=? AND kind='run' ORDER BY created DESC LIMIT 50)",(owner,owner))
    def approval(self,owner,run,decision,feedback,max_active):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT * FROM runs WHERE owner=? AND id=?",(owner,run)).fetchone()
            if not row:return None
            if row["status"]!="awaiting_approval":raise Conflict("This run is not waiting for approval.")
            state=WorkflowState.model_validate_json(row["state"])
            if decision=="approve":
                if c.execute("SELECT COUNT(*) FROM runs WHERE status IN ('queued','running')").fetchone()[0]>=max_active:raise Quota("Workers are busy. Try again.")
                state.approved=True;state.resume=True;state.status="queued"
            else: state.status="rejected";state.note="Rejected by the user. No pending action was executed."
            state.feedback=feedback
            c.execute("UPDATE runs SET state=?,status=?,updated=? WHERE id=?",(state.model_dump_json(),state.status,now(),run))
            self._event(c,run,"approval_"+decision,{"status":state.status,"feedback":feedback})
            return state
    def events(self,owner,run,after):
        with self.connect() as c:
            rows=c.execute("SELECT e.* FROM events e JOIN runs r ON e.run_id=r.id WHERE r.owner=? AND r.id=? AND e.seq>? ORDER BY e.seq LIMIT 100",(owner,run,after)).fetchall()
        return [{"seq":r["seq"],"kind":r["kind"],"data":json.loads(r["data"]),"created":r["created"]} for r in rows]
    def recover(self):
        # Single-process deployment. Interrupted runs are never blindly replayed.
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            for r in c.execute("SELECT * FROM runs WHERE status IN ('queued','running')").fetchall():
                state=WorkflowState.model_validate_json(r["state"]);state.status="failed";state.note="The server restarted during this run. Start a new run."
                c.execute("UPDATE runs SET state=?,status='failed',updated=? WHERE id=?",(state.model_dump_json(),now(),r["id"]))
                self._event(c,r["id"],"interrupted",{"status":"failed"})
    def memories(self,owner):
        with self.connect() as c: return [dict(r) for r in c.execute("SELECT id,kind,text,created FROM memories WHERE owner=? ORDER BY created DESC LIMIT 100",(owner,))]
    def add_memory(self,owner,text):
        ident=secrets.token_hex(12)
        with self.connect() as c:
            if c.execute("SELECT COUNT(*) FROM memories WHERE owner=? AND kind='preference'",(owner,)).fetchone()[0]>=50:raise Quota("Remove an old preference first.")
            c.execute("INSERT INTO memories VALUES(?,?,?,?,?)",(ident,owner,"preference",text,now()))
        return ident
    def delete_memory(self,owner,ident):
        with self.connect() as c:return c.execute("DELETE FROM memories WHERE owner=? AND id=?",(owner,ident)).rowcount>0
    def recall(self,owner,goal):
        words=lambda x:set(re.findall(r"[a-z0-9]+",x.lower()))-{"the","a","an","to","for","my","and","i","use","make","create","plan"}
        q=words(goal);rank=[]
        for m in self.memories(owner):
            common=len(q&words(m["text"]))
            if common or ("preferences" in goal.lower() and m["kind"]=="preference"):
                rank.append((common+2*(m["kind"]=="preference"),m["created"],m["text"]))
        return [x[2][:700] for x in sorted(rank,reverse=True)[:3]]
    def metrics(self,owner):
        with self.connect() as c:
            rows=c.execute("SELECT status,state,created,updated FROM runs WHERE owner=?",(owner,)).fetchall()
            notes=c.execute("SELECT run_id,text,created FROM artifacts WHERE owner=? ORDER BY created DESC",(owner,)).fetchall()
        states=[WorkflowState.model_validate_json(r["state"]) for r in rows]
        durations=sorted(round((r["updated"]-r["created"])*1000) for r in rows if r["status"] in TERMINAL)
        # Includes approval wait; node timings are separate.
        return {"total":len(rows),"completed":sum(s.status=="completed" for s in states),"awaiting_approval":sum(s.status=="awaiting_approval" for s in states),"revisions":sum(s.revision for s in states),"llm_calls":sum(s.llm_calls for s in states),"tokens":sum(s.tokens for s in states),"median_wall_ms":durations[len(durations)//2] if durations else None,"artifacts":[dict(n) for n in notes]}
