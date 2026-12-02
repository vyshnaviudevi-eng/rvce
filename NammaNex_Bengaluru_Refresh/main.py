from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Optional
from pathlib import Path
import sqlite3, hashlib, secrets, hmac, base64, json, re, time

ROOT = Path(__file__).resolve().parent
DB = ROOT / "nammanex.db"
SECRET = "CHANGE_THIS_DEMO_SECRET_BEFORE_DEPLOYMENT"

app = FastAPI(title="NammaNex Civic Services API", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
          email TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL,
          role TEXT NOT NULL DEFAULT 'citizen', created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS reports(
          id INTEGER PRIMARY KEY AUTOINCREMENT, ticket TEXT UNIQUE NOT NULL,
          user_id INTEGER, description TEXT NOT NULL, language TEXT NOT NULL,
          location TEXT NOT NULL, category TEXT NOT NULL, department TEXT NOT NULL,
          routing_reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Received',
          duplicate_of TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS status_history(
          id INTEGER PRIMARY KEY AUTOINCREMENT, report_id INTEGER NOT NULL,
          status TEXT NOT NULL, note TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(report_id) REFERENCES reports(id)
        );
        """)
init_db()

def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 180000)
    return base64.b64encode(salt).decode(), base64.b64encode(digest).decode()

def verify_password(password, salt_b64, hash_b64):
    salt=base64.b64decode(salt_b64)
    digest=hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 180000)
    return hmac.compare_digest(base64.b64encode(digest).decode(), hash_b64)

def make_token(user):
    payload={"uid":user["id"],"email":user["email"],"role":user["role"],"exp":int(time.time())+86400}
    raw=base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig=hmac.new(SECRET.encode(),raw.encode(),hashlib.sha256).hexdigest()
    return raw+"."+sig

def current_user(authorization: Optional[str]=Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401,"Please log in to continue.")
    token=authorization[7:]
    try:
        raw,sig=token.rsplit(".",1)
        expected=hmac.new(SECRET.encode(),raw.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig,expected): raise ValueError()
        payload=json.loads(base64.urlsafe_b64decode(raw+"="*(-len(raw)%4)))
        if payload["exp"] < time.time(): raise ValueError()
        with db() as c: user=c.execute("SELECT id,name,email,role FROM users WHERE id=?",(payload["uid"],)).fetchone()
        if not user: raise ValueError()
        return dict(user)
    except Exception:
        raise HTTPException(401,"Session expired. Please log in again.")

class RegisterIn(BaseModel):
    name: str=Field(min_length=2,max_length=80)
    email: str
    password: str=Field(min_length=8,max_length=128)
class LoginIn(BaseModel):
    email: str
    password: str
class ReportIn(BaseModel):
    description: str=Field(min_length=4,max_length=2000)
    language: str="English"
    location: str=Field(min_length=2,max_length=180)
class StatusIn(BaseModel):
    status: str
    note: str="Status updated by civic team"

def classify(text):
    t=text.lower()
    if any(x in t for x in ["pothole","road","footpath","ಗುಂಡಿ","ರಸ್ತೆ"]):
        return ("Roads & infrastructure","Roads / Engineering Department","The report mentions road damage or a pothole.")
    if any(x in t for x in ["garbage","waste","trash","ಕಸ","ತ್ಯಾಜ್ಯ"]):
        return ("Waste management","Waste Management Department","The report mentions garbage or waste collection.")
    if any(x in t for x in ["water","leak","pipe","ನೀರು","ಸೋರಿಕೆ"]):
        return ("Water services","Water Services Department","The report mentions a water supply issue or leak.")
    if any(x in t for x in ["streetlight","street light","lamp","ಬೆಳಕು"]):
        return ("Street lighting","Street Lighting Department","The report mentions a streetlight or lighting issue.")
    return ("General civic issue","Civic Helpdesk (review required)","No specific demo category matched; a human review is recommended.")

def norm(s):
    return re.sub(r"[^a-z0-9 ]"," ",s.lower()).strip()

@app.post("/api/register")
def register(data:RegisterIn):
    email=data.email.strip().lower()
    salt,pwh=hash_password(data.password)
    try:
        with db() as c:
            cur=c.execute("INSERT INTO users(name,email,salt,password_hash) VALUES(?,?,?,?)",
                          (data.name.strip(),email,salt,pwh))
            user={"id":cur.lastrowid,"name":data.name.strip(),"email":email,"role":"citizen"}
        return {"token":make_token(user),"user":user}
    except sqlite3.IntegrityError:
        raise HTTPException(409,"An account with this email already exists.")

@app.post("/api/login")
def login(data:LoginIn):
    with db() as c:
        row=c.execute("SELECT * FROM users WHERE email=?",(data.email.strip().lower(),)).fetchone()
    if not row or not verify_password(data.password,row["salt"],row["password_hash"]):
        raise HTTPException(401,"Email or password is incorrect.")
    user={"id":row["id"],"name":row["name"],"email":row["email"],"role":row["role"]}
    return {"token":make_token(user),"user":user}

@app.get("/api/me")
def me(user=Depends(current_user)):
    return user

@app.post("/api/reports")
def create_report(data:ReportIn,user=Depends(current_user)):
    description=data.description.strip()
    location=data.location.strip()
    language=data.language.strip() or "English"
    category,department,reason=classify(description)
    with db() as c:
        rows=c.execute("SELECT ticket,description,location FROM reports WHERE category=?",(category,)).fetchall()
        duplicate=None
        # Only flag likely duplicates at the same normalized location. Ignore common
        # words so unrelated reports do not get linked merely by sharing "near" or "there".
        stop_words={"the","there","near","is","are","a","an","to","at","in","on","of","and","my","has","have","with","for","please","issue"}
        incoming={w for w in norm(description).split() if len(w)>2 and w not in stop_words}
        for r in rows:
            existing={w for w in norm(r["description"]).split() if len(w)>2 and w not in stop_words}
            same_location=norm(r["location"])==norm(location)
            overlap=len(incoming & existing)
            likely_same=(norm(r["description"])==norm(description) or (overlap>=2 and overlap/max(1,min(len(incoming),len(existing)))>=0.6))
            if same_location and likely_same:
                duplicate=r["ticket"]
                break
        ticket="NN-"+secrets.token_hex(3).upper()
        cur=c.execute("""INSERT INTO reports(ticket,user_id,description,language,location,category,department,
                         routing_reason,duplicate_of) VALUES(?,?,?,?,?,?,?,?,?)""",
                      (ticket,user["id"],description,language,location,category,department,reason,duplicate))
        rid=cur.lastrowid
        c.execute("INSERT INTO status_history(report_id,status,note) VALUES(?,?,?)",(rid,"Received","Complaint submitted"))
        row=c.execute("SELECT * FROM reports WHERE id=?",(rid,)).fetchone()
    return {**dict(row),"duplicate_detected":bool(duplicate)}

@app.get("/api/reports")
def list_reports(user=Depends(current_user)):
    with db() as c:
        if user["role"]=="admin":
            rows=c.execute("SELECT r.*,u.name AS citizen_name FROM reports r LEFT JOIN users u ON u.id=r.user_id ORDER BY r.id DESC").fetchall()
        else:
            rows=c.execute("SELECT * FROM reports WHERE user_id=? ORDER BY id DESC",(user["id"],)).fetchall()
    return [dict(r) for r in rows]

@app.get("/api/reports/{ticket}")
def get_report(ticket:str,user=Depends(current_user)):
    with db() as c:
        row=c.execute("SELECT * FROM reports WHERE ticket=?",(ticket,)).fetchone()
        if not row: raise HTTPException(404,"Ticket not found.")
        if user["role"]!="admin" and row["user_id"]!=user["id"]: raise HTTPException(403,"This ticket belongs to another account.")
        history=c.execute("SELECT status,note,created_at FROM status_history WHERE report_id=? ORDER BY id",(row["id"],)).fetchall()
    return {"report":dict(row),"history":[dict(x) for x in history]}

@app.patch("/api/reports/{ticket}/status")
def update_status(ticket:str,data:StatusIn,user=Depends(current_user)):
    if user["role"]!="admin": raise HTTPException(403,"Only an admin can update status. For the demo, create an admin user by changing the role in the SQLite database.")
    allowed={"Received","Under review","Assigned to department","Action in progress","Resolved"}
    if data.status not in allowed: raise HTTPException(400,"Invalid status.")
    with db() as c:
        row=c.execute("SELECT id FROM reports WHERE ticket=?",(ticket,)).fetchone()
        if not row: raise HTTPException(404,"Ticket not found.")
        c.execute("UPDATE reports SET status=? WHERE id=?",(data.status,row["id"]))
        c.execute("INSERT INTO status_history(report_id,status,note) VALUES(?,?,?)",(row["id"],data.status,data.note))
    return {"ticket":ticket,"status":data.status}

@app.get("/api/health")
def health():
    return {"ok":True,"service":"NammaNex API","database":"SQLite"}

STATIC_DIR = ROOT / "static"
STATIC_DIR.mkdir(exist_ok=True)
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
