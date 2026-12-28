"""Local accounts and private investigation records for the full application."""
import json
from typing import Literal, Optional
import hashlib
from urllib.parse import quote
import hmac
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response, Form, UploadFile
from pydantic import BaseModel, Field, SecretStr

router = APIRouter(prefix='/api/workspace')
DATABASE = Path(__file__).resolve().parent/'data'/'workspace.sqlite3'
COOKIE = 'ot_session'


@contextmanager
def database():
    conn = sqlite3.connect(DATABASE, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                name TEXT PRIMARY KEY COLLATE NOCASE, salt BLOB, digest BLOB, role TEXT);
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY, name TEXT, expires INTEGER);
            CREATE TABLE IF NOT EXISTS reports (
                case_id INTEGER PRIMARY KEY REFERENCES cases(id),
                pdf BLOB NOT NULL, generated_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS cases (
                id INTEGER PRIMARY KEY, owner TEXT, name TEXT, region TEXT,
                observed TEXT, description TEXT, patch TEXT, age INTEGER, radius INTEGER);
            CREATE TABLE IF NOT EXISTS evidence (
                id INTEGER PRIMARY KEY, case_id INTEGER REFERENCES cases(id), author TEXT,
                note TEXT, filename TEXT, content BLOB, digest TEXT,
                created TEXT DEFAULT CURRENT_TIMESTAMP, reviewed_by TEXT);
            CREATE TABLE IF NOT EXISTS archive (
                id INTEGER PRIMARY KEY, owner TEXT NOT NULL, title TEXT, kind TEXT,
                result TEXT, pdf BLOB NOT NULL, generated_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY, owner TEXT NOT NULL, case_id INTEGER, title TEXT,
                updated TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS turns (
                id INTEGER PRIMARY KEY, chat_id INTEGER REFERENCES chats(id), question TEXT, answer TEXT);
            CREATE INDEX IF NOT EXISTS turns_chat ON turns(chat_id,id);
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY, case_id INTEGER REFERENCES cases(id), kind TEXT,
                message TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, seen INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS profiles (
                name TEXT PRIMARY KEY, active INTEGER DEFAULT 1, display TEXT DEFAULT '',
                muted TEXT DEFAULT '[]');
            CREATE TABLE IF NOT EXISTS assignments (
                case_id INTEGER PRIMARY KEY REFERENCES cases(id), investigator TEXT,
                status TEXT DEFAULT 'New');
            CREATE TABLE IF NOT EXISTS activity (
                id INTEGER PRIMARY KEY, actor TEXT, action TEXT, detail TEXT,
                created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS receipts (
                name TEXT, alert_id INTEGER, PRIMARY KEY(name,alert_id));
            CREATE TRIGGER IF NOT EXISTS report_notice AFTER INSERT ON reports
            BEGIN
                INSERT INTO alerts(case_id,kind,message) VALUES (NEW.case_id,'Report','PDF generated');
            END;
            """)
            # Safe additive migrations for evidence verification status & officer note
            ev_cols = {r['name'] for r in conn.execute("PRAGMA table_info(evidence)").fetchall()}
            if 'review_status' not in ev_cols:
                conn.execute("ALTER TABLE evidence ADD COLUMN review_status TEXT DEFAULT 'pending'")
            if 'review_note' not in ev_cols:
                conn.execute("ALTER TABLE evidence ADD COLUMN review_note TEXT DEFAULT ''")
            yield conn
    finally:
        conn.close()


def token(request):
    return hashlib.sha256(request.cookies.get(COOKIE,'').encode()).hexdigest()


def log(conn, name, action, detail=''):
    conn.execute('INSERT INTO activity(actor,action,detail) VALUES (?,?,?)',(name,action,detail))


def current(conn, request):
    row = conn.execute("""SELECT users.name, users.role, COALESCE(p.display,'') AS display,
        COALESCE(p.muted,'[]') AS muted FROM sessions JOIN users ON users.name=sessions.name
        LEFT JOIN profiles p ON p.name=users.name
        WHERE token=? AND expires>? AND COALESCE(p.active,1)=1""",
        (token(request), time.time())).fetchone()
    if row:
        return dict(dict(row), muted=json.loads(row['muted']))


ACCESS = """FROM cases c LEFT JOIN assignments a ON c.id=a.case_id
            LEFT JOIN reports r ON c.id=r.case_id
            WHERE (c.owner=:name OR a.investigator=:name OR :role='admin')"""


def workspace(conn, request):
    user = current(conn, request)
    cases = []
    unread = 0
    if user:
        cases = [dict(row) for row in conn.execute(
            """SELECT c.*,a.investigator,COALESCE(a.status,'New') AS status,r.generated_at """
            + ACCESS + ' ORDER BY c.id DESC',user)]
        if user['role']=='admin':
            unread = sum(row['kind'] not in user['muted'] for row in conn.execute(
                """SELECT kind FROM alerts WHERE seen=0 AND NOT EXISTS
                (SELECT 1 FROM receipts WHERE name=? AND alert_id=alerts.id)""",(user['name'],)))
    archive = [dict(r) for r in conn.execute("""SELECT id,owner,title,kind,generated_at FROM archive
        WHERE owner=:name OR :role='admin' ORDER BY id DESC""",user)] if user else []
    return dict(user=user, cases=cases, archive=archive, unread=unread, setup=not conn.execute('SELECT 1 FROM users LIMIT 1').fetchone())


@router.get('')
def state(request: Request):
    with database() as conn:
        return workspace(conn,request)


class Login(BaseModel):
    name: str = Field(min_length=3,max_length=40,pattern=r'^[a-zA-Z0-9_.@-]+$')
    password: SecretStr


@router.post('/auth/{action}')
def authenticate(action: str, login: Login, request: Request, response: Response):
    password = login.password.get_secret_value()
    if not 8 <= len(password) <= 128:
        raise HTTPException(422,'Use 8 to 128 characters for the password.')
    if action not in ('setup','signup','login'):
        raise HTTPException(400,'Unknown account action.')
    with database() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT * FROM users WHERE name=?',(login.name,)).fetchone()
        salt = row['salt'] if row else secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac('sha256',password.encode(),salt,600000)
        if action=='login':
            if not row or not hmac.compare_digest(row['digest'],digest):
                raise HTTPException(401,'Incorrect username or password.')
            name = row['name']
            if conn.execute('SELECT 1 FROM profiles WHERE name=? AND active=0',(name,)).fetchone():
                raise HTTPException(403,'Account deactivated. Contact an administrator.')
        else:
            first = not conn.execute('SELECT 1 FROM users LIMIT 1').fetchone()
            if first != (action=='setup'):
                raise HTTPException(409,'Account setup changed. Refresh this page.')
            if row:
                raise HTTPException(409,'Username already taken.')
            name = login.name
            conn.execute('INSERT INTO users VALUES (?,?,?,?)',
                         (name,salt,digest,'admin' if first else 'user'))
        conn.execute('DELETE FROM sessions WHERE expires<=? OR token=?',(time.time(),token(request)))
        log(conn,name,'Signed in' if action=='login' else 'Account created',action)
        key = secrets.token_urlsafe(32)
        conn.execute('INSERT INTO sessions VALUES (?,?,?)',
                     (hashlib.sha256(key.encode()).hexdigest(),name,time.time()+28800))
        response.set_cookie(COOKIE,key,httponly=True,samesite='strict',max_age=28800)
        role = conn.execute('SELECT role FROM users WHERE name=?',(name,)).fetchone()['role']
        return {'ok':True,'role':role}


@router.post('/logout')
def logout(request: Request, response: Response):
    with database() as conn:
        user = current(conn,request)
        if user:
            log(conn,user['name'],'Signed out')
        conn.execute('DELETE FROM sessions WHERE token=?',(token(request),))
    response.delete_cookie(COOKIE)
    return {'ok':True}


class Investigation(BaseModel):
    name: str = Field(min_length=1,max_length=100)
    region: str = Field(min_length=1,max_length=100)
    observed: datetime
    description: str = Field(default='',max_length=500)
    patch: str = Field(pattern='^[A-L]$')
    age: int = Field(ge=1,le=3)
    radius: int = Field(ge=1,le=25)


@router.post('/cases')
def create_case(record: Investigation, request: Request):
    with database() as conn:
        user = current(conn,request)
        if not user:
            raise HTTPException(401,'Sign in to save your investigation.')
        if not record.name.strip() or not record.region.strip():
            raise HTTPException(422,'Enter a name and region.')
        observed=record.observed
        if observed.tzinfo:
            observed=observed.astimezone(timezone.utc).replace(tzinfo=None)
        cur=conn.execute('INSERT INTO cases(owner,name,region,observed,description,patch,age,radius) VALUES(?,?,?,?,?,?,?,?)',
            (user['name'],record.name.strip(),record.region.strip(),observed.isoformat(timespec='minutes'),
             record.description.strip(),record.patch,record.age,record.radius))
        case_id = cur.lastrowid
        log(conn,user['name'],'Saved investigation',f'Case #{case_id}')
        notify(conn, case_id, 'Investigation', f"{user['name']} saved a new investigation")
        from investigation import ARCHIVE, rank, read_local_tracks
        try:
            scene = json.loads((ARCHIVE/f'GULF-{record.patch}-{record.age:02d}H.json').read_text())
            tracks = rank(read_local_tracks(), scene['source'], record.radius)
            flags = [r for r in tracks if r['flags']]
            if flags:
                reasons = sorted({flag for r in flags for flag in r['flags']})
                notify(conn, case_id, 'AIS', f"{len(flags)} of {len(tracks)} historical tracks flagged. " + ' · '.join(reasons))
        except (OSError, ValueError, KeyError):
            notify(conn, case_id, 'AIS', 'Historical AIS check unavailable. Review the case data.')
        return dict(id=case_id)


def notify(conn, case_id, kind, message):
    conn.execute('INSERT INTO alerts(case_id,kind,message) VALUES (?,?,?)', (case_id,kind,message))


def require_user(conn, request, admin=False):
    user = current(conn,request)
    if not user:
        raise HTTPException(401,'Sign in to continue.')
    if admin and user['role'] != 'admin':
        raise HTTPException(403,'Administrator access required.')
    return user


def case_access(conn, request, case_id):
    user = require_user(conn,request)
    if not conn.execute('SELECT 1 '+ACCESS+' AND c.id=:id',dict(user,id=case_id)).fetchone():
        raise HTTPException(404,'Investigation unavailable.')
    return user


@router.get('/alerts')
def alerts(request: Request):
    with database() as conn:
        user = require_user(conn,request,True)
        return [dict(r) for r in conn.execute("""
            SELECT a.id,a.kind,a.message,a.case_id,a.created,
            COALESCE(c.name, 'Live Ocean Monitor') AS name,
            (a.seen OR x.alert_id IS NOT NULL) AS seen FROM alerts a
            LEFT JOIN cases c ON a.case_id=c.id LEFT JOIN receipts x ON x.alert_id=a.id AND x.name=?
            ORDER BY a.id DESC""",(user['name'],))]


@router.post('/alerts/{item_id}/read')
def read_alert(item_id: int, request: Request):
    with database() as conn:
        user = require_user(conn,request,True)
        if not conn.execute('SELECT 1 FROM alerts WHERE id=?',(item_id,)).fetchone():
            raise HTTPException(404,'Alert unavailable.')
        conn.execute('INSERT OR IGNORE INTO receipts VALUES (?,?)',(user['name'],item_id))
        return {'ok':True}


@router.get('/cases/{case_id}/evidence')
def evidence_list(case_id: int, request: Request):
    with database() as conn:
        case_access(conn,request,case_id)
        return [dict(r) for r in conn.execute("""SELECT id,author,created,note,filename,digest,reviewed_by,
            COALESCE(review_status, CASE WHEN reviewed_by IS NOT NULL THEN 'reviewed' ELSE 'pending' END) AS review_status,
            COALESCE(review_note, '') AS review_note
            FROM evidence WHERE case_id=? ORDER BY id DESC""",(case_id,))]


@router.post('/cases/{case_id}/evidence')
def add_evidence(case_id: int, request: Request, note: str = Form('',max_length=1000),
                 file: UploadFile = None):
    with database() as conn:
        user = case_access(conn,request,case_id)
        note = note.strip()
        if not note and not file:
            raise HTTPException(422,'Add a note or a supporting file.')
        filename = content = digest = None
        if file:
            filename = Path((file.filename or '').replace('\\','/')).name
            if Path(filename).suffix.lower() not in ('.png','.jpg','.jpeg','.pdf','.csv','.txt','.json','.geojson'):
                raise HTTPException(422,'Choose a supported file type.')
            content = file.file.read(10*1024*1024+1)
            if not content or len(content)>10*1024*1024:
                raise HTTPException(422,'Choose a nonempty file up to 10 MB.')
            digest = hashlib.sha256(content).hexdigest()
        item = conn.execute("""INSERT INTO evidence(case_id,author,note,filename,content,digest)
            VALUES (?,?,?,?,?,?)""",(case_id,user['name'],note,filename,content,digest))
        log(conn,user['name'],'Uploaded evidence' if file else 'Added note',f'Case #{case_id}')
        notify(conn,case_id,'Evidence',f"{user['name']} added {filename or 'a note'}")
        return {'id':item.lastrowid}


@router.get('/cases/{case_id}/evidence/{item_id}')
def evidence_file(case_id: int, item_id: int, request: Request):
    with database() as conn:
        case_access(conn,request,case_id)
        row = conn.execute('SELECT filename,content FROM evidence WHERE id=? AND case_id=?',
                           (item_id,case_id)).fetchone()
        if not row or not row['filename']:
            raise HTTPException(404,'File unavailable.')
        return Response(row['content'],media_type='application/octet-stream',headers={
            'Content-Disposition':"attachment; filename*=UTF-8''"+quote(row['filename'],safe=''),
            'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})


class EvidenceReview(BaseModel):
    status: Literal['reviewed','accepted','disputed'] = 'reviewed'
    note: str = Field(default='',max_length=500)


@router.post('/cases/{case_id}/evidence/{item_id}/review')
def review_evidence(case_id: int, item_id: int, request: Request, body: Optional[EvidenceReview] = None):
    with database() as conn:
        user = require_user(conn,request,True)
        status = body.status if body else 'reviewed'
        note = body.note.strip() if body else ''
        if not conn.execute(
            'UPDATE evidence SET reviewed_by=?, review_status=?, review_note=? WHERE id=? AND case_id=?',
            (user['name'],status,note,item_id,case_id)
        ).rowcount:
            raise HTTPException(404,'Evidence unavailable.')
        log(conn,user['name'],f'Marked evidence {status}',f'Case #{case_id} · Evidence #{item_id}')
        return {'ok':True,'review_status':status}


class UserChange(BaseModel):
    role: Literal['admin','user','officer','analyst']
    active: bool


class CaseChange(BaseModel):
    status: Literal['New','Under Review','Investigating','Resolved','Closed']
    investigator: Optional[str] = None


class Preferences(BaseModel):
    display: str = Field(max_length=60)
    muted: list[Literal['Investigation','AIS','Evidence','Report','LiveDetection','CoastalRisk','DarkVessel','HighRiskCandidate']]


class PasswordChange(BaseModel):
    previous: SecretStr
    replacement: SecretStr


@router.get('/admin/users')
def users(request: Request):
    with database() as conn:
        require_user(conn,request,True)
        return [dict(r) for r in conn.execute("""SELECT u.name,u.role,COALESCE(p.active,1) AS active,
            p.display FROM users u LEFT JOIN profiles p ON p.name=u.name ORDER BY u.name""")]


@router.post('/admin/users/{name}')
def update_user(name: str, change: UserChange, request: Request):
    with database() as conn:
        conn.execute('BEGIN IMMEDIATE')
        admin = require_user(conn,request,True)
        target = conn.execute('SELECT name FROM users WHERE name=?',(name,)).fetchone()
        if not target:
            raise HTTPException(404,'Account unavailable.')
        name = target['name']
        if name == admin['name']:
            raise HTTPException(409,'You cannot change your own role or access.')
        conn.execute('UPDATE users SET role=? WHERE name=?',(change.role,name))
        conn.execute("""INSERT INTO profiles(name,active) VALUES (?,?)
            ON CONFLICT(name) DO UPDATE SET active=excluded.active""",(name,change.active))
        conn.execute('DELETE FROM sessions WHERE name=?',(name,))
        if not change.active:
            conn.execute('UPDATE assignments SET investigator=NULL WHERE investigator=?',(name,))
        log(conn,admin['name'],'Changed account',f"{name} · {change.role} · {'active' if change.active else 'inactive'}")
        return {'ok':True}


@router.post('/admin/cases/{case_id}')
def manage_case(case_id: int, change: CaseChange, request: Request):
    with database() as conn:
        conn.execute('BEGIN IMMEDIATE')
        admin = require_user(conn,request,True)
        if not conn.execute('SELECT 1 FROM cases WHERE id=?',(case_id,)).fetchone():
            raise HTTPException(404,'Investigation unavailable.')
        name = change.investigator
        if name is not None:
            row = conn.execute("""SELECT u.name FROM users u LEFT JOIN profiles p ON u.name=p.name
                WHERE u.name=? AND COALESCE(p.active,1)=1""",(name,)).fetchone()
            if not row:
                raise HTTPException(422,'Select an active investigator.')
            name = row['name']
        conn.execute('INSERT OR REPLACE INTO assignments(case_id,investigator,status) VALUES (?,?,?)',
                     (case_id,name,change.status))
        detail = f"{change.status} · {name or 'Unassigned'}"
        log(conn,admin['name'],'Updated investigation',f'Case #{case_id} · {detail}')
        notify(conn,case_id,'Investigation',detail)
        return {'ok':True}


@router.get('/admin/activity')
def activity(request: Request, before: int = 0, actor: Optional[str] = None, limit: int = 20):
    with database() as conn:
        require_user(conn,request,True)
        lim = max(1, min(int(limit), 100))
        if actor:
            return [dict(r) for r in conn.execute(
                """SELECT * FROM activity WHERE actor=? AND (?=0 OR id<?)
                ORDER BY id DESC LIMIT ?""",
                (actor, before, before, lim),
            )]
        return [dict(r) for r in conn.execute(
            """SELECT * FROM activity WHERE ?=0 OR id<?
            ORDER BY id DESC LIMIT ?""",
            (before, before, lim),
        )]


@router.get('/admin/activity/users')
def activity_users(request: Request):
    with database() as conn:
        require_user(conn,request,True)
        return [dict(r) for r in conn.execute(
            """SELECT actor AS name, COUNT(*) AS count, MAX(created) AS last_active
            FROM activity WHERE actor IS NOT NULL AND actor<>''
            GROUP BY actor ORDER BY last_active DESC"""
        )]


@router.post('/preferences')
def preferences(data: Preferences, request: Request):
    with database() as conn:
        user = require_user(conn,request)
        conn.execute("""INSERT INTO profiles(name,display,muted) VALUES (?,?,?)
            ON CONFLICT(name) DO UPDATE SET display=excluded.display, muted=excluded.muted""",
            (user['name'],data.display.strip(),json.dumps(data.muted)))
        log(conn,user['name'],'Updated preferences')
        return {'ok':True}


@router.post('/password')
def change_password(data: PasswordChange, request: Request):
    with database() as conn:
        conn.execute('BEGIN IMMEDIATE')
        user = require_user(conn,request)
        name = user['name']
        row = conn.execute('SELECT salt,digest FROM users WHERE name=?',(name,)).fetchone()
        check = hashlib.pbkdf2_hmac('sha256',data.previous.get_secret_value().encode(),row['salt'],600000)
        if not hmac.compare_digest(check,row['digest']):
            raise HTTPException(403,'Current password is incorrect.')
        password = data.replacement.get_secret_value()
        if not 8 <= len(password) <= 128:
            raise HTTPException(422,'Choose a password with 8 to 128 characters.')
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac('sha256',password.encode(),salt,600000)
        conn.execute('UPDATE users SET salt=?,digest=? WHERE name=?',(salt,digest,name))
        conn.execute('DELETE FROM sessions WHERE name=? AND token<>?',(name,token(request)))
        log(conn,name,'Changed password')
        return {'ok':True}
