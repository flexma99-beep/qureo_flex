
import os, sys, uuid, time, hmac, hashlib, secrets, sqlite3, threading, importlib.util
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
ENGINE_DIR = ROOT / "engine"
sys.path.insert(0, str(ENGINE_DIR))
DB_PATH = os.getenv("DATABASE_PATH", str(ROOT / "flex.db"))
SECRET = os.getenv("APP_SECRET", "CHANGE_ME_TO_A_LONG_RANDOM_SECRET")
ADMIN_KEY = os.getenv("ADMIN_KEY", "")
OWNER_VIP_CODE = os.getenv("OWNER_VIP_CODE", "flexsolver01030")
FREE_LOCK = threading.Lock()
JOBS = {}
JOBS_LOCK = threading.Lock()
ENGINE = None
ENGINE_ERROR = None

def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users(
            id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt TEXT NOT NULL,
            password_hash TEXT NOT NULL, created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS vip_codes(
            code TEXT PRIMARY KEY, quota INTEGER, owner INTEGER DEFAULT 0,
            bound_user TEXT, used INTEGER DEFAULT 0, created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL, platform TEXT NOT NULL,
            status TEXT NOT NULL, progress TEXT, success INTEGER,
            vip INTEGER DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        c.execute("INSERT OR IGNORE INTO vip_codes(code,quota,owner,created_at) VALUES(?,?,1,?)",
                  (OWNER_VIP_CODE, -1, datetime.now(timezone.utc).isoformat()))

def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 240000).hex()

def make_token(uid):
    expiry = str(int(time.time()) + 60*60*24*14)
    body = f"{uid}.{expiry}"
    sig = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    return body + "." + sig

def current_user(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "سجّل الدخول أولاً")
    token = authorization[7:]
    try:
        uid, exp, sig = token.split(".")
        body = f"{uid}.{exp}"
        expected = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected) or int(exp) < int(time.time()):
            raise ValueError()
    except Exception:
        raise HTTPException(401, "انتهت الجلسة، سجّل الدخول مرة أخرى")
    with db() as c:
        row = c.execute("SELECT id,username FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        raise HTTPException(401, "الحساب غير موجود")
    return dict(row)

def admin_check(x_admin_key: Optional[str] = Header(default=None)):
    if not ADMIN_KEY or not hmac.compare_digest(x_admin_key or "", ADMIN_KEY):
        raise HTTPException(403, "غير مصرح")

def load_engine():
    global ENGINE, ENGINE_ERROR
    try:
        spec = importlib.util.spec_from_file_location("flex_bot_engine", ENGINE_DIR/"bot_engine.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ENGINE = mod
        ENGINE_ERROR = None
    except Exception as e:
        ENGINE = None
        ENGINE_ERROR = str(e)

init_db()
load_engine()

app = FastAPI(title="FLEX VIP SOLVER API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS","*").split(","),
                   allow_credentials=False, allow_methods=["*"], allow_headers=["*"])

class AuthInput(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8, max_length=128)

class RedeemInput(BaseModel):
    code: str = Field(min_length=5, max_length=80)

class JobInput(BaseModel):
    platform: str
    student_id: str = Field(min_length=2, max_length=120)
    student_password: str = Field(min_length=1, max_length=256)

@app.get("/api/health")
def health():
    return {"available": ENGINE is not None, "message": "متاحة" if ENGINE else "الخدمة غير متوفرة",
            "engine_error": ENGINE_ERROR if os.getenv("DEBUG_HEALTH") == "1" else None}

@app.post("/api/auth/register")
def register(data: AuthInput):
    username = data.username.strip().lower()
    if not username.replace("_","").isalnum():
        raise HTTPException(400, "اسم المستخدم يقبل الحروف والأرقام وشرطة سفلية فقط")
    uid = uuid.uuid4().hex
    salt = secrets.token_hex(16)
    try:
        with db() as c:
            c.execute("INSERT INTO users VALUES(?,?,?,?,?)",
                      (uid, username, salt, password_hash(data.password,salt), datetime.now(timezone.utc).isoformat()))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "اسم المستخدم مستخدم بالفعل")
    return {"token": make_token(uid), "user": {"id":uid,"username":username}}

@app.post("/api/auth/login")
def login(data: AuthInput):
    with db() as c:
        row = c.execute("SELECT * FROM users WHERE username=?", (data.username.strip().lower(),)).fetchone()
    if not row or not hmac.compare_digest(row["password_hash"], password_hash(data.password,row["salt"])):
        raise HTTPException(401, "اسم المستخدم أو كلمة المرور غير صحيحة")
    return {"token": make_token(row["id"]), "user":{"id":row["id"],"username":row["username"]}}

@app.get("/api/me")
def me(user=Depends(current_user)):
    with db() as c:
        vip = c.execute("SELECT quota,owner FROM vip_codes WHERE bound_user=? ORDER BY owner DESC LIMIT 1",(user["id"],)).fetchone()
        recent = c.execute("SELECT COUNT(*) n FROM jobs WHERE user_id=? AND success=1",(user["id"],)).fetchone()["n"]
    return {"user":user, "vip": dict(vip) if vip else None, "successful_jobs":recent}

@app.post("/api/vip/redeem")
def redeem(data: RedeemInput, user=Depends(current_user)):
    code = data.code.strip()
    with db() as c:
        row = c.execute("SELECT * FROM vip_codes WHERE code=?", (code,)).fetchone()
        if not row:
            raise HTTPException(404, "الكود غير صحيح")
        if row["bound_user"] and row["bound_user"] != user["id"]:
            raise HTTPException(409, "الكود مستخدم على حساب آخر")
        c.execute("UPDATE vip_codes SET bound_user=? WHERE code=?", (user["id"],code))
    return {"ok":True, "message":"تم تفعيل VIP", "quota":row["quota"], "owner":bool(row["owner"])}

def has_vip(uid):
    with db() as c:
        return c.execute("SELECT * FROM vip_codes WHERE bound_user=? AND (owner=1 OR quota>0)",(uid,)).fetchone()

def run_job(job_id, uid, platform, student_id, student_password, vip):
    queued = False
    if not vip:
        with db() as c:
            c.execute("UPDATE jobs SET status='queued',updated_at=? WHERE id=?",
                      (datetime.now(timezone.utc).isoformat(),job_id))
        FREE_LOCK.acquire()
        queued = True
    try:
        with JOBS_LOCK:
            JOBS[job_id] = {"status":"running","progress":"بدأ تشغيل المحرك"}
        if ENGINE is None:
            raise RuntimeError("المحرك غير محمّل")
        ENGINE.USERS[job_id] = {"running":True}
        if platform == "javascript":
            ENGINE.run_qureo_tool(job_id, 0, student_id, student_password,
                                  "javascript_ar", "javascript_final_db.json", "JavaScript")
        elif platform == "python":
            ENGINE.run_qureo_tool(job_id, 0, student_id, student_password,
                                  "python_short_ar", "max.json", "Python")
        elif platform == "spx":
            ENGINE.run_spx_tool(job_id, 0, student_id, student_password)
        else:
            raise RuntimeError("المادة غير مدعومة")
        final_text = ENGINE.PROGRESS.get(str(job_id), "انتهى التنفيذ")
        ok = ("تم إنهاء" in final_text) or ("🎉" in final_text)
        status = "completed" if ok else "failed"
        with db() as c:
            c.execute("UPDATE jobs SET status=?,progress=?,success=?,updated_at=? WHERE id=?",
                      (status,final_text,1 if ok else 0,datetime.now(timezone.utc).isoformat(),job_id))
            # VIP quota is charged only for a successful completed run.
            if ok and vip:
                code_row = c.execute("SELECT code,quota,owner FROM vip_codes WHERE bound_user=? AND owner=0 AND quota>0 ORDER BY created_at LIMIT 1",(uid,)).fetchone()
                if code_row:
                    c.execute("UPDATE vip_codes SET quota=quota-1,used=used+1 WHERE code=?",(code_row["code"],))
        with JOBS_LOCK:
            JOBS[job_id] = {"status":status,"progress":final_text}
    except Exception as e:
        msg = "الخدمة غير متوفرة" if ENGINE is None else f"تعذر إكمال العملية: {str(e)[:180]}"
        with db() as c:
            c.execute("UPDATE jobs SET status='failed',progress=?,success=0,updated_at=? WHERE id=?",
                      (msg,datetime.now(timezone.utc).isoformat(),job_id))
        with JOBS_LOCK:
            JOBS[job_id] = {"status":"failed","progress":msg}
    finally:
        ENGINE.USERS.pop(job_id, None) if ENGINE else None
        if queued:
            FREE_LOCK.release()

@app.post("/api/jobs")
def create_job(data: JobInput, user=Depends(current_user)):
    if ENGINE is None:
        raise HTTPException(503, "الخدمة غير متوفرة")
    platform = data.platform.strip().lower()
    if platform not in {"javascript","python","spx"}:
        raise HTTPException(400, "المادة غير مدعومة")
    vip_row = has_vip(user["id"])
    vip = bool(vip_row)
    if not vip:
        # Free users are serialized through one shared FIFO-like worker lock.
        pass
    job_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    with db() as c:
        c.execute("INSERT INTO jobs(id,user_id,platform,status,progress,vip,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                  (job_id,user["id"],platform,"queued" if not vip else "starting","في انتظار بدء المحرك",1 if vip else 0,now,now))
    threading.Thread(target=run_job,args=(job_id,user["id"],platform,data.student_id,data.student_password,vip),daemon=True).start()
    return {"job_id":job_id,"vip":vip,"message":"بدأ الحل بدون طابور" if vip else "تمت إضافة طلبك إلى الطابور"}

@app.get("/api/jobs/{job_id}")
def job_status(job_id: str, user=Depends(current_user)):
    with db() as c:
        row = c.execute("SELECT * FROM jobs WHERE id=? AND user_id=?",(job_id,user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "الطلب غير موجود")
    live = JOBS.get(job_id,{})
    return {"id":row["id"],"status":live.get("status",row["status"]),
            "progress":live.get("progress",row["progress"]),
            "success":row["success"],"vip":bool(row["vip"])}

@app.post("/api/admin/generate-codes", dependencies=[Depends(admin_check)])
def generate_codes():
    created = []
    batches = [(2000,1),(2000,5),(1000,10)]
    with db() as c:
        for count, quota in batches:
            for _ in range(count):
                code = "FLEX-" + secrets.token_hex(6).upper()
                c.execute("INSERT INTO vip_codes(code,quota,owner,created_at) VALUES(?,?,0,?)",
                          (code,quota,datetime.now(timezone.utc).isoformat()))
                created.append({"code":code,"quota":quota})
    return {"count":len(created),"codes":created}

@app.get("/api/admin/stats", dependencies=[Depends(admin_check)])
def stats():
    with db() as c:
        users=c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        jobs=c.execute("SELECT COUNT(*) n FROM jobs").fetchone()["n"]
        successes=c.execute("SELECT COUNT(*) n FROM jobs WHERE success=1").fetchone()["n"]
        failures=c.execute("SELECT COUNT(*) n FROM jobs WHERE success=0 AND status='failed'").fetchone()["n"]
        codes=c.execute("SELECT COUNT(*) n FROM vip_codes WHERE owner=0").fetchone()["n"]
        remaining=c.execute("SELECT COUNT(*) n FROM vip_codes WHERE owner=0 AND bound_user IS NULL").fetchone()["n"]
    return {"users":users,"jobs":jobs,"successes":successes,"failures":failures,"codes":codes,"unused_codes":remaining}

@app.get("/")
def root():
    return {"service":"FLEX VIP SOLVER API","status":"online"}
