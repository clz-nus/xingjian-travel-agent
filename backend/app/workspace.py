"""Personal library, privacy preferences and editable non-visit nodes."""
import asyncio,copy,json,sqlite3,time,uuid
from datetime import datetime,timezone,timedelta
from pathlib import Path
from typing import Literal
from pydantic import BaseModel,Field
from fastapi import HTTPException,Request
from dotenv import dotenv_values,set_key
from . import config
from .storage import store
from .state import revise_trip
from .insertions import ordered_insertion
from .providers import ProviderError

DEFAULT={'profile':{'name':'旅行者','home_city':'','bio':'','interests':'','dietary':''},'settings':{'remember_chat':True,'chat_retention_days':0,'trip_retention_days':0},'footprints':[]}

def account(path=None):
 with sqlite3.connect(path or store.path) as db:
  db.execute('CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY,value TEXT NOT NULL)')
  row=db.execute("SELECT value FROM app_meta WHERE key='account'").fetchone()
 return {**copy.deepcopy(DEFAULT),**(json.loads(row[0]) if row else {})}

def save_account(data):
 with store.lock,sqlite3.connect(store.path) as db:
  db.execute('CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY,value TEXT NOT NULL)')
  db.execute("INSERT OR REPLACE INTO app_meta VALUES ('account',?)",(json.dumps(data,ensure_ascii=False),))

def public_account():
 a=account()
 a['configuration']={'model':config.setting('LLM_MODEL','gpt-4.1-mini'),'configured':{k:config.present(k) for k in ('OPENAI_API_KEY','AMAP_WEB_SERVICE_KEY','AMAP_JS_API_KEY','AMAP_JS_SECURITY_CODE','VARIFLIGHT_API_KEY','FLYAI_API_KEY','TAVILY_API_KEY')},'traffic':__import__('backend.app.ticket_services',fromlist=['status']).status(),'rail':__import__('backend.app.rail_mcp',fromlist=['status']).status(),'flyai':__import__('backend.app.flyai',fromlist=['status']).status(),'web_search':__import__('backend.app.web_search',fromlist=['status']).status()}
 return a

def delete_checkpoints(db,sid):
 if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='message_checkpoints'").fetchone():db.execute('DELETE FROM message_checkpoints WHERE session_id=?',(sid,))

def maintain():
 a=account();now=datetime.now(timezone.utc)
 with store.lock,sqlite3.connect(store.path) as db:
  rows=db.execute('SELECT id,body FROM sessions').fetchall()
  for sid,body in rows:
   s=json.loads(body);stamp=s.get('updated_at');age=(now-datetime.fromisoformat(stamp)).days if stamp else 0
   c=a['settings'].get('chat_retention_days',0);t=a['settings'].get('trip_retention_days',0)
   if t and age>=t:
    db.execute('DELETE FROM versions WHERE session_id=?',(sid,));delete_checkpoints(db,sid);db.execute('DELETE FROM sessions WHERE id=?',(sid,))
   elif (not a['settings'].get('remember_chat',True) or c and age>=c) and s.get('messages'):
    s['messages']=[];s['day_feedback_seen']={}
    db.execute('UPDATE sessions SET body=? WHERE id=?',(json.dumps(s,ensure_ascii=False),sid))
    db.execute('DELETE FROM versions WHERE session_id=?',(sid,));delete_checkpoints(db,sid)
 # Independent favorites and explicit visited records are intentionally preserved.

async def add_free_node(state,body):
 day=body.get('day') or state['active_day'];after=body.get('after_id','');position=body.get('position','after')
 if day>state['trip_brief']['days']:raise ValueError('超出本次旅行天数')
 same=[pid for pid in state['stop_ids'] if state['stop_settings'].get(pid,{}).get('day',1)==day]
 if not same:position='start'
 if same and position=='after' and after not in same:raise ValueError('请选择要插入到哪个节点之后')
 anchor=state['place_archive'].get(after) or (state['place_archive'][same[0]] if same else None)
 pid='custom:'+str(uuid.uuid4());name=(body.get('content') or '').strip() or '休息'
 p={'id':pid,'name':name,'location':(anchor or {}).get('location',[0,0]),'city':(anchor or {}).get('city',state['profile']['city']),'province':(anchor or {}).get('province',''),'category':'自由安排;休息','address':'自由节点，不额外安排交通','source':'用户自定义','virtual':True,'cost':None,'rating':None,'opening':None,'description':name,'details_loaded':True,'suggested_minutes':body.get('minutes',30)}
 state['place_archive'][pid]=p
 ids=ordered_insertion(state,pid,day,position,after)
 await revise_trip(state,state['profile'],ids,{pid:{'kind':'custom' if body.get('content','').strip() else 'rest','minutes':body.get('minutes',30),'day':day,'note':name,'source':'用户自由安排'}})
 return pid

class FreeRequest(BaseModel):
 expected_revision:int
 content:str=Field(default='',max_length=300)
 minutes:int=Field(default=30,ge=1,le=1440)
 day:int=Field(default=1,ge=1,le=14)
 position:Literal['start','after']
 after_id:str=''

class AccountProfile(BaseModel):
 name:str=Field(default='旅行者',max_length=60)
 home_city:str=Field(default='',max_length=60)
 bio:str=Field(default='',max_length=400)
 interests:str=Field(default='',max_length=300)
 dietary:str=Field(default='',max_length=300)

class Privacy(BaseModel):
 remember_chat:bool=True
 chat_retention_days:int=Field(default=0,ge=0,le=3650)
 trip_retention_days:int=Field(default=0,ge=0,le=3650)

class TrafficSettings(BaseModel):
 trial_enabled:bool=False
 daily_point_limit:int=Field(default=200,ge=0,le=5000)

class FlyAISettings(BaseModel):
 enabled:bool=False

class FlightTestRequest(BaseModel):
 origin:str=Field(pattern=r'^[A-Z]{3}$')
 destination:str=Field(pattern=r'^[A-Z]{3}$')
 date:str

class AccountRequest(BaseModel):
 profile:AccountProfile
 settings:Privacy
 model:str=Field(default='gpt-4.1-mini',min_length=1,max_length=100,pattern=r'^[a-zA-Z0-9_.:-]+$')
 keys:dict[str,str]=Field(default_factory=dict)
 traffic:TrafficSettings|None=None
 flyai:FlyAISettings|None=None

class ReferenceRequest(BaseModel):
 expected_revision:int
 archive_id:str

class FootprintRequest(BaseModel):
 archive_id:str
 date:str

class TransportChoiceRequest(BaseModel):
 expected_revision:int
 option_id:str=Field(min_length=1,max_length=100)

class MoveStopRequest(BaseModel):
 expected_revision:int
 place_id:str
 day:int=Field(ge=1,le=14)
 position:Literal['start','end','before','after']='end'
 anchor_id:str=''
 whole_transport:bool=False

class DeleteTripRequest(BaseModel):
 expected_revision:int

class JourneyRequest(BaseModel):
 expected_revision:int
 from_id:str
 to_id:str
 option_id:str

def register(app):
 from . import main as m
 @app.post('/api/v1/conversations/{sid}/free-node')
 async def free_node(sid:str,body:FreeRequest):
  async with m.lock(sid):
   s=m.session(sid);m.check(s,body.expected_revision)
   try:pid=await add_free_node(s,body.model_dump())
   except ValueError as exc:raise HTTPException(422,str(exc)) from None
   s['messages'].append({'role':'assistant','engine':'行程编辑','text':f'已加入「{s["place_archive"][pid]["name"]}」{body.minutes} 分钟，后续时间已重新计算。'})
   return store.save(s,body.expected_revision)
 @app.get('/api/v1/account')
 async def read_account():return public_account()
 @app.post('/api/v1/account')
 async def update_account(body:AccountRequest,request:Request):
  origin=request.headers.get('origin','')
  if origin and origin not in ('http://127.0.0.1:8000','http://localhost:8000','http://localhost:5173','http://127.0.0.1:5173') and origin!=str(request.base_url).rstrip('/'):
   raise HTTPException(403,'设置仅允许由本地应用修改')
  allowed={'OPENAI_API_KEY','AMAP_WEB_SERVICE_KEY','AMAP_JS_API_KEY','AMAP_JS_SECURITY_CODE','VARIFLIGHT_API_KEY','FLYAI_API_KEY','TAVILY_API_KEY'}
  if set(body.keys)-allowed:raise HTTPException(422,'不支持的密钥类型')
  if any(len(v)>1000 or '\n' in v or '\r' in v for v in body.keys.values()):raise HTTPException(422,'密钥格式不正确')
  a=account();a.update(profile=body.profile.model_dump(),settings=body.settings.model_dump());save_account(a)
  path=config.ROOT/'.env.local';path.touch(exist_ok=True)
  set_key(str(path),'LLM_MODEL',body.model)
  if body.traffic is not None:
   set_key(str(path),'VARIFLIGHT_TRIAL_ENABLED',str(body.traffic.trial_enabled).lower())
   set_key(str(path),'VARIFLIGHT_DAILY_POINT_LIMIT',str(body.traffic.daily_point_limit))
  if body.flyai is not None:set_key(str(path),'FLYAI_ENABLED',str(body.flyai.enabled).lower())
  for k,v in body.keys.items():
   if v.strip():set_key(str(path),k,v.strip())
  # API clients use config.setting for every request. Reset only response caches.
  from .providers import amap
  amap.cache.clear()
  from .ticket_services import _cache
  _cache.clear()
  from .flyai import _cache as flyai_cache
  flyai_cache.clear()
  from .web_search import _cache as web_cache
  web_cache.clear()
  return public_account()
 @app.post('/api/v1/flight-provider/test')
 async def test_flight_provider(body:FlightTestRequest):
  from .flyai import flight_services,status
  from .ticket_services import TicketError
  try:offers=await flight_services(body.origin,body.destination,body.date)
  except TicketError as exc:raise HTTPException(422,str(exc)) from None
  return {'ok':True,'provider':'flyai','count':len(offers),'message':('飞猪查询成功，返回 '+str(len(offers))+' 个匹配航班') if offers else '飞猪查询已完成，本次没有匹配的直飞航班；请检查机场和日期'}
 @app.post('/api/v1/conversations/{sid}/reference')
 async def reference(sid:str,body:ReferenceRequest):
  async with m.lock(sid):
   s=m.session(sid);m.check(s,body.expected_revision)
   try:a=store.archived(body.archive_id)
   except KeyError:raise HTTPException(404,'收藏行程不存在') from None
   source=a['state'];ref={'id':a['id'],'title':a['title'],'created_at':a['created_at'],'profile':source['profile'],'brief':source['trip_brief'],'stops':[{'name':source['place_archive'][pid]['name'],**source['stop_settings'].get(pid,{})} for pid in source['stop_ids']]}
   s['archive_references']=[v for v in s['archive_references'] if v['id']!=ref['id']]+[ref]
   s['messages'].append({'role':'assistant','text':'已引用收藏「'+a['title']+'」作为参考。本次日期、偏好和已修改的安排仍以当前行程为准。','engine':'我的行程'})
   return store.save(s,body.expected_revision)
 @app.post('/api/v1/footprints')
 async def mark_visited(body:FootprintRequest):
  try:
   when=datetime.strptime(body.date,'%Y-%m-%d').date()
   if when>datetime.now(timezone(timedelta(hours=8))).date():raise ValueError('尚未发生的旅行不能标记足迹')
   source=store.archived(body.archive_id)
  except KeyError:raise HTTPException(404,'请先收藏此行程') from None
  except ValueError as exc:raise HTTPException(422,str(exc)) from None
  from .journeys import province
  s=source['state'];groups={}
  for pid in s['stop_ids']:
   p=s['place_archive'][pid]
   if p.get('virtual'):continue
   prov=province(p)
   if prov:groups.setdefault(prov,[]).append(p['name'])
  if not groups:raise HTTPException(422,'地点暂无可核实的省份，请在真实地图模式选择地点后重试')
  a=account();a['footprints']=[v for v in a['footprints'] if not(v['archive_id']==body.archive_id and v['date']==body.date)]
  a['footprints'] += [{'id':str(uuid.uuid4()),'archive_id':body.archive_id,'title':source['title'],'date':body.date,'year':when.year,'province':prov,'places':places} for prov,places in groups.items()]
  save_account(a);return public_account()
 @app.post('/api/v1/footprints/{fid}/remove')
 async def remove_footprint(fid:str):
  a=account();a['footprints']=[v for v in a['footprints'] if v['id']!=fid];save_account(a);return public_account()
 @app.post('/api/v1/conversations/{sid}/delete')
 async def delete_trip(sid:str,body:DeleteTripRequest):
  if any(t['sid']==sid and not t['done'] for t in m.turns.values()):raise HTTPException(409,'此行程正在处理消息，请停止或完成后再删除')
  async with m.lock(sid):
   s=m.session(sid);m.check(s,body.expected_revision)
   with store.lock,sqlite3.connect(store.path) as db:
    db.execute('DELETE FROM versions WHERE session_id=?',(sid,));delete_checkpoints(db,sid);db.execute('DELETE FROM sessions WHERE id=?',(sid,))
   for tid in [tid for tid,t in m.turns.items() if t['sid']==sid]:m.turns.pop(tid,None)
   from .transport_choices import latest
   from .journeys import options_cache
   latest.pop(sid,None)
   for oid in [oid for oid,e in options_cache.items() if e['sid']==sid]:options_cache.pop(oid,None)
   return {'deleted_id':sid}
 @app.post('/api/v1/archives/{aid}/delete')
 async def delete_favorite(aid:str):
  try:store.archived(aid)
  except KeyError:raise HTTPException(404,'收藏不存在') from None
  with store.lock,sqlite3.connect(store.path) as db:db.execute('DELETE FROM trip_archives WHERE id=?',(aid,))
  return {'deleted_id':aid}
 @app.post('/api/v1/conversations/{sid}/move-stop')
 async def change_position(sid:str,body:MoveStopRequest):
  async with m.lock(sid):
   s=m.session(sid);m.check(s,body.expected_revision)
   from .stop_placement import move_stop
   try:await move_stop(s,body.place_id,body.day,body.position,body.anchor_id,body.whole_transport)
   except (ValueError,ProviderError) as exc:raise HTTPException(422,str(exc)) from None
   return store.save(s,body.expected_revision)
 @app.post('/api/v1/conversations/{sid}/transport/focus')
 async def focus_transport(sid:str,body:TransportChoiceRequest):
  s=m.session(sid);m.check(s,body.expected_revision)
  from .transport_choices import focus_choice
  try:return focus_choice(s,body.option_id)
  except ValueError as exc:raise HTTPException(422,str(exc)) from None
 @app.post('/api/v1/conversations/{sid}/transport/apply')
 async def apply_transport(sid:str,body:TransportChoiceRequest):
  async with m.lock(sid):
   s=m.session(sid);m.check(s,body.expected_revision)
   from .transport_choices import apply_selected
   try:await apply_selected(s,body.option_id)
   except (ValueError,ProviderError) as exc:raise HTTPException(422,str(exc)) from None
   return store.save(s,body.expected_revision)
 @app.post('/api/v1/conversations/{sid}/legs/apply')
 async def apply_leg(sid:str,body:JourneyRequest):
  async with m.lock(sid):
   s=m.session(sid);m.check(s,body.expected_revision)
   from .transport_choices import apply_selected
   try:await apply_selected(s,body.option_id,body.from_id,body.to_id)
   except (ValueError,ProviderError) as exc:raise HTTPException(422,str(exc)) from None
   return store.save(s,body.expected_revision)
 from contextlib import asynccontextmanager
 previous_lifespan=app.router.lifespan_context
 @asynccontextmanager
 async def lifespan(application):
  async def loop():
   while True:
    try:maintain()
    except (ValueError,sqlite3.Error):pass
    await asyncio.sleep(3600)
  async with previous_lifespan(application) as context:
   task=asyncio.create_task(loop())
   try:yield context
   finally:
    task.cancel()
    try:await task
    except asyncio.CancelledError:pass
 app.router.lifespan_context=lifespan

from .providers import ProviderError
