from .transport_context import administrative

def visible_stop_count(s):
    places=s.get('place_archive',{})
    return sum(not administrative(places.get(pid,{})) for pid in s.get('stop_ids',[]))

import json
import os
from pathlib import Path
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from .config import ROOT
from .state import normalize
from .trip_brief import current_memory,append_day_feedback

class Store:
    def __init__(self, path=None):
        self.path = path or ROOT / "data" / "travel.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS message_checkpoints(session_id TEXT,message_id TEXT,turn_revision INTEGER,revision_before INTEGER,body TEXT,PRIMARY KEY(session_id,message_id))")
            db.execute("CREATE TABLE IF NOT EXISTS versions (session_id TEXT, revision INTEGER, body TEXT, PRIMARY KEY(session_id, revision))")

    def create(self, mode="demo"):
        state = {"id": str(uuid.uuid4()), "revision": 0, "mode": mode,"created_at":datetime.now(timezone.utc).isoformat(),"updated_at":datetime.now(timezone.utc).isoformat(),
                 "profile": {"city": "", "origin_city":"", "date": "", "start_time": "09:00", "end_time": "22:00", "transport": "walking"},
                 "places": [], "stop_ids": [], "messages": [], "plan": None}
        with self.lock, sqlite3.connect(self.path) as db:
            body=json.dumps(normalize(state),ensure_ascii=False)
            db.execute("INSERT INTO sessions VALUES (?,?)", (state["id"], body))
            db.execute("INSERT INTO versions VALUES (?,?,?)",(state["id"],0,body))
        return normalize(state)

    def get(self, sid):
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT body FROM sessions WHERE id=?", (sid,)).fetchone()
        if not row:
            raise KeyError(sid)
        return normalize(json.loads(row[0]))

    def save(self, state, expected, *, checkpoint=None, message_id=None, branch_revision=None):
        normalize(state)
        with self.lock, sqlite3.connect(self.path) as db:
            row = db.execute("SELECT body FROM sessions WHERE id=?", (state["id"],)).fetchone()
            if not row:
                raise KeyError(state["id"])
            if json.loads(row[0])["revision"] != expected:
                raise ValueError("STALE_REVISION")
            append_day_feedback(state,checkpoint if branch_revision is not None else json.loads(row[0]))
            if branch_revision is not None:
                db.execute("DELETE FROM versions WHERE session_id=? AND revision>?",(state["id"],branch_revision))
                db.execute("DELETE FROM message_checkpoints WHERE session_id=? AND turn_revision>?",(state["id"],branch_revision))
            from .workspace import account
            remember=account(self.path)['settings'].get('remember_chat',True)
            state['messages']=state['messages'][-100:] if remember else []
            state['current_memory']=current_memory(state)
            state['memory_revision']=expected+1
            state["revision"] = expected + 1
            state["updated_at"] = datetime.now(timezone.utc).isoformat()
            body = json.dumps(state, ensure_ascii=False)
            db.execute("UPDATE sessions SET body=? WHERE id=?", (body, state["id"]))
            db.execute("INSERT INTO versions VALUES (?,?,?)", (state["id"], state["revision"], body))
            if checkpoint is not None and message_id and remember:
                db.execute("INSERT OR REPLACE INTO message_checkpoints VALUES (?,?,?,?,?)",(state['id'],message_id,state['revision'],expected,json.dumps(checkpoint,ensure_ascii=False)))
            retained=[m['id'] for m in state['messages'] if m.get('id') and m.get('role')=='user']
            if retained:
                db.execute('DELETE FROM message_checkpoints WHERE session_id=? AND message_id NOT IN ('+','.join('?' for _ in retained)+')',(state['id'],*retained))
            else:db.execute('DELETE FROM message_checkpoints WHERE session_id=?',(state['id'],))
        return normalize(state)

    def edit_base(self,state,message_id):
        import copy
        messages=state.get('messages',[])
        index=next((i for i,m in enumerate(messages) if m.get('id')==message_id and m.get('role')=='user'),None)
        if index is None:raise ValueError('找不到要编辑的用户消息，请刷新会话')
        with self.lock,sqlite3.connect(self.path) as db:
            row=db.execute('SELECT revision_before,body FROM message_checkpoints WHERE session_id=? AND message_id=?',(state['id'],message_id)).fetchone()
            if row:return normalize(json.loads(row[1])),row[0]
            # Older sessions can recover only an exact pre-message prefix.
            rows=db.execute('SELECT revision,body FROM versions WHERE session_id=? AND revision<? ORDER BY revision DESC',(state['id'],state['revision'])).fetchall()
        prefix=[(m.get('role'),m.get('text')) for m in messages[:index]]
        for revision,body in rows:
            prior=json.loads(body)
            if [(m.get('role'),m.get('text')) for m in prior.get('messages',[])]==prefix:return normalize(prior),revision
        raise ValueError('这条旧消息缺少完整的编辑前快照，无法安全回退；请选择较新的消息或新建行程。')

    def previous(self, state):
        def signature(value):
            value=normalize(value)
            return json.dumps({key:value.get(key) for key in ('profile','stop_ids','stop_settings','meal_suggestions','selected_ids')},sort_keys=True,ensure_ascii=False)
        current=signature(state)
        with sqlite3.connect(self.path) as db:
            rows=db.execute('SELECT body FROM versions WHERE session_id=? AND revision<? ORDER BY revision DESC',
                            (state['id'],state['revision'])).fetchall()
        for (body,) in rows:
            prior=normalize(json.loads(body))
            if signature(prior)!=current:
                return prior
        return None


    def identity(self):
        with self.lock, sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO app_meta VALUES ('storage_id',?)",(str(uuid.uuid4()),))
            return db.execute("SELECT value FROM app_meta WHERE key='storage_id'").fetchone()[0]

    def list_sessions(self):
        result=[]
        with sqlite3.connect(self.path) as db:
            rows=db.execute("SELECT id,body FROM sessions ORDER BY rowid DESC LIMIT 100").fetchall()
        for sid,body in rows:
            try:
                s=normalize(json.loads(body))
                profile=s.get("profile") or {}
                result.append({"id":sid,"city":str(profile.get("city","待确定"))[:40],
                               "date":str(profile.get("date",""))[:20],"mode":s.get("mode","demo"),"days":s["trip_brief"]["days"],
                               "revision":s.get("revision",0),"stop_count":visible_stop_count(s),
                               "message_count":len(s.get("messages",[])),"confirmed":s.get("confirmed",False),
                               "updated_at":s.get("updated_at",""),"recoverable":True})
            except (ValueError,TypeError,KeyError,AttributeError):
                result.append({"id":sid,"city":"旧数据需修复","date":"","recoverable":False,"stop_count":0,"message_count":0})
        return result

    def archive(self,state,title=''):
        body=json.loads(json.dumps(normalize(state),ensure_ascii=False))
        body['messages']=[]
        body['planning_notes']=[]
        body.pop('current_memory',None)
        aid=str(uuid.uuid4())
        created=datetime.now(timezone.utc).isoformat()
        label=title.strip()[:100] or f'{state["profile"]["city"]} {state["trip_brief"]["days"]} 天旅行'
        with self.lock,sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS trip_archives(id TEXT PRIMARY KEY,title TEXT,created_at TEXT,body TEXT)')
            db.execute('INSERT INTO trip_archives VALUES (?,?,?,?)',(aid,label,created,json.dumps(body,ensure_ascii=False)))
        return {'id':aid,'title':label,'created_at':created,'city':body['profile']['city'],'days':body['trip_brief']['days'],'stop_count':visible_stop_count(body)}

    def archives(self):
        with self.lock,sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS trip_archives(id TEXT PRIMARY KEY,title TEXT,created_at TEXT,body TEXT)')
            rows=db.execute('SELECT id,title,created_at,body FROM trip_archives ORDER BY rowid DESC LIMIT 100').fetchall()
        return [{'id':aid,'title':title,'created_at':at,'city':json.loads(body)['profile']['city'],'date':json.loads(body)['profile'].get('date',''),
                 'days':json.loads(body).get('trip_brief',{}).get('days',1),'stop_count':visible_stop_count(json.loads(body))} for aid,title,at,body in rows]

    def archived(self,aid):
        with self.lock,sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS trip_archives(id TEXT PRIMARY KEY,title TEXT,created_at TEXT,body TEXT)')
            row=db.execute('SELECT title,created_at,body FROM trip_archives WHERE id=?',(aid,)).fetchone()
        if row is None:raise KeyError(aid)
        return {'id':aid,'title':row[0],'created_at':row[1],'state':normalize(json.loads(row[2]))}

preview_db = os.environ.get("TRAVEL_PREVIEW_DB")
if os.environ.get("TRAVEL_PREVIEW_HOST") and not preview_db:
    raise RuntimeError("TRAVEL_PREVIEW_HOST requires a separate TRAVEL_PREVIEW_DB")
if preview_db and Path(preview_db).resolve() == (ROOT / "data" / "travel.db").resolve():
    raise RuntimeError("The preview database must be separate from the local workspace")
store = Store(Path(preview_db) if preview_db else None)
