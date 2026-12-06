import asyncio
import copy
import hmac
import json
import os
import time
import uuid
from pathlib import Path
from typing import Literal
import httpx
from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.responses import StreamingResponse, FileResponse, Response, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from .config import ROOT, setting, present, model_key
from .storage import store
from .capability_client import calculate_plan as build_plan, compare_leg as query_leg, search_places, trip_weather
from .providers import get_route, ProviderError
from .state import Profile, StopSetting, normalize, prune, replace_candidates, revise_trip, propose_change, accept_change, choose_meal as apply_meal_choice, respond_to_load
from .agent import graph
from .place_details import enrich_place
from .trip_brief import TripBrief
from .insertions import ordered_insertion
from .browse_context import browse,hydrate
from .trip_exports import portable,markdown,attachment_name

preview_host = os.environ.get("TRAVEL_PREVIEW_HOST", "")
preview_invite = os.environ.get("TRAVEL_PREVIEW_INVITE", "")
preview_events = os.environ.get("TRAVEL_PREVIEW_TUNNEL_EVENTS", "")
if preview_events and not preview_invite:
    raise RuntimeError("A rotating preview hostname requires invite protection.")
if preview_invite and (not preview_host or len(preview_invite) < 43 or not preview_invite.isascii()):
    raise RuntimeError("A preview invite needs a preview hostname and a high-entropy token.")
preview_cookie = hmac.digest(preview_invite.encode(), b"travel-preview-cookie-v1", "sha256").hex() if preview_invite else ""
local_hosts = ["localhost", "127.0.0.1", "testserver"]
app = FastAPI(title="出行规划 Agent", version="0.28.0", docs_url=None if preview_host else "/docs",
              redoc_url=None if preview_host else "/redoc", openapi_url=None if preview_host else "/openapi.json")
trusted_hosts = local_hosts + ([preview_host] if preview_host else [])
if preview_events:
    # The request middleware below checks the exact currently registered host.
    trusted_hosts.append("*.app.lhr.life")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=trusted_hosts)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173","http://127.0.0.1:5173"],
                   allow_methods=["GET","POST"], allow_headers=["Content-Type","Last-Event-ID"])
@app.middleware("http")
async def revalidate_local_ui(request,call_next):
    allowed_preview_host = preview_host
    if preview_events:
        from .preview_tunnel import current_hostname
        allowed_preview_host = current_hostname(preview_events)
        if request.url.hostname not in [*local_hosts, allowed_preview_host]:
            return Response("Invalid preview hostname", status_code=400)
    if preview_cookie:
        path = request.url.path
        if request.method == "GET" and path.startswith("/invite/"):
            supplied = path.removeprefix("/invite/")
            if hmac.compare_digest(supplied.encode(), preview_invite.encode()):
                response = RedirectResponse("/", status_code=303, headers={"Referrer-Policy":"no-referrer","Cache-Control":"no-store"})
                response.set_cookie("__Host-travel-preview", preview_cookie, httponly=True, secure=True, samesite="lax")
                return response
        cookie = request.cookies.get("__Host-travel-preview", "")
        if not hmac.compare_digest(cookie.encode(), preview_cookie.encode()):
            return Response("请用邀请链接进入行间测试版。", status_code=403, media_type="text/plain", headers={"Cache-Control":"no-store"})
    if preview_host:
        path = request.url.path.rstrip("/")
        if path in {"/api/v1/flight-provider/test", "/api/v1/ui-errors"} or path == "/api/v1/account" and request.method != "GET":
            return JSONResponse({"detail": "此设置由测试实例的管理员管理"}, status_code=403)
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin not in {
            f"https://{allowed_preview_host}", f"http://127.0.0.1:{request.url.port}", f"http://localhost:{request.url.port}"
        }:
            return JSONResponse({"detail": "请从测试页面发起操作"}, status_code=403)
    response=await call_next(request)
    if request.url.path=="/" or request.url.path.startswith(("/assets/","/api/v1")):
        response.headers["Cache-Control"]="no-cache, no-store, max-age=0, must-revalidate"
    return response

locks = {}
turns = {}

def lock(sid):
    return locks.setdefault(sid,asyncio.Lock())

def session(sid):
    try:
        return store.get(sid)
    except KeyError:
        raise HTTPException(404,"会话不存在") from None

def check(state, revision):
    if state["revision"] != revision:
        raise HTTPException(409, {"message":"计划已更新，请刷新后重试。","revision":state["revision"]})

@app.exception_handler(ProviderError)
async def provider_error(request, exc):
    return Response(json.dumps({"detail":exc.message,"code":exc.code},ensure_ascii=False),
                    status_code=502,media_type="application/json")

@app.get("/api/v1/capabilities")
async def capabilities():
    return {"app":"travel-agent","ui_protocol":11,"storage_id":store.identity(),"map_configured":present("AMAP_JS_API_KEY") and present("AMAP_JS_SECURITY_CODE"),
            "search_configured":present("AMAP_WEB_SERVICE_KEY"), "model_configured":bool(model_key()),"web_search":__import__("backend.app.web_search",fromlist=["status"]).status(),
            "model":setting("LLM_MODEL","gpt-4.1-mini"), "live_modes":["walking","driving"],
            "default_mode":"live" if all(present(k) for k in ("AMAP_JS_API_KEY","AMAP_JS_SECURITY_CODE","AMAP_WEB_SERVICE_KEY")) else "demo"}

@app.get("/api/v1/map-config")
async def map_config():
    return {"key":setting("AMAP_JS_API_KEY") if present("AMAP_JS_API_KEY") else "",
            "serviceHost":"/_AMapService", "configured":present("AMAP_JS_SECURITY_CODE")}

@app.get("/_AMapService/{path:path}")
async def map_proxy(path:str, request:Request):
    if not path.startswith(("v3/","v4/","v5/")):
        raise HTTPException(404)
    if not present("AMAP_JS_SECURITY_CODE"):
        raise HTTPException(503,"地图安全密钥未配置")
    params = dict(request.query_params)
    params["jscode"] = setting("AMAP_JS_SECURITY_CODE")
    host = "https://webapi.amap.com/" if path.startswith("v4/map/styles") else "https://restapi.amap.com/"
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            result = await client.get(host+path, params=params)
        return Response(result.content,status_code=result.status_code,media_type=result.headers.get("content-type","application/json"))
    except httpx.HTTPError:
        raise HTTPException(502,"地图代理暂时无法连接高德服务") from None

from .web_search import WebSearchRequest,search_web

@app.post('/api/v1/web-search')
async def web_search_api(body:WebSearchRequest):
    return await search_web(body)

class NewSession(BaseModel):
    mode:Literal["live","demo"]="demo"
    reference_archive_id:str=""

@app.post("/api/v1/conversations")
async def new_session(body:NewSession):
    if not body.reference_archive_id:
        state=store.create(body.mode)
        from .workspace import account
        p=account()['profile']
        state['trip_brief'].update(dietary=p.get('dietary',''),interests=[v.strip() for v in p.get('interests','').replace('，',',').split(',') if v.strip()])
        if p.get('home_city'):state['profile']['origin_city']=p['home_city']
        return store.save(state,state['revision']) if any(p.get(k) for k in ('home_city','interests','dietary')) else state
    return await create_from_archive(body.reference_archive_id,body.mode)

@app.get("/api/v1/conversations/{sid}")
async def get_session(sid:str):
    async with lock(sid):
        state=session(sid)
        from .itinerary_revision import recover_stale_return
        if await recover_stale_return(state):return store.save(state,state['revision'])
        return state

class Revision(BaseModel):
    expected_revision:int
    stop_ids:list[str]=Field(default_factory=list,max_length=64)
    profile:Profile
    stop_settings:dict[str,StopSetting] | None = None
    context_token:str=""
    brief_patch:dict | None = None
    active_day:int | None = Field(default=None,ge=1,le=14)

@app.post("/api/v1/conversations/{sid}/revisions")
async def revise(sid:str,body:Revision):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        try:
            hydrate(state,body.context_token,body.stop_ids)
            await revise_trip(state,body.profile.model_dump(),body.stop_ids,
                              {pid:value.model_dump(exclude_unset=True) for pid,value in body.stop_settings.items()} if body.stop_settings is not None else None, body.brief_patch, body.active_day)
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from None
        if body.brief_patch is not None or body.profile.date!=state.get('weather',{}).get('start_date') or body.profile.city!=state.get('weather',{}).get('city'):
            state['weather']=await trip_weather(state)
            state['weather']['start_date']=state['profile']['date']
        return store.save(state,body.expected_revision)

@app.post("/api/v1/conversations/{sid}/undo")
async def undo(sid:str,body:dict):
    async with lock(sid):
        state=session(sid)
        check(state,body.get("expected_revision"))
        prior=store.previous(state)
        if not prior:
            raise HTTPException(422,"没有可恢复的历史版本")
        for key in ("profile","places","place_archive","candidate_ids","selected_ids","stop_ids","plan","confirmed","confirmed_at","last_search","stop_settings","meal_suggestions","planning_notes","trip_brief","active_day","onboarding_completed","weather","load_acknowledgements","archive_references","day_feedback_seen","pending_insertions","transport_request","conversation_state","applied_arrivals","last_applied_transport"):
            state[key]=prior.get(key,{})
        state["pending_change"]=None
        return store.save(state,state["revision"])

@app.get("/api/v1/conversations/{sid}/places")
async def places(sid:str,q:str=Query(min_length=1,max_length=100),city:str=Query(default="",max_length=40),near:str=""):
    async with lock(sid):
        state=session(sid)
        origin=next((p["location"] for p in state["places"] if p["id"]==near),None)
        if near and origin is None:
            raise HTTPException(422,"地点引用已失效")
        city=city.strip() or state["profile"].get("city","") or ("杭州" if state["mode"]=="demo" else "")
        if not city:raise HTTPException(422,"请先填写目的地，或在聊天中告诉我想去哪里")
        found=await search_places(q,city,state["mode"],origin)
        replace_candidates(state,found,q,city,near)
        if not state["stop_ids"]:
            state["profile"]["city"]=city
        old=state["revision"]
        return {"state":store.save(state,old),"results":found}

class PlaceComparisonRequest(BaseModel):
    expected_revision:int
    place_ids:list[str]=Field(min_length=2,max_length=4)
    topic:Literal['general','lunch','dinner']='general'
    day:int=Field(default=1,ge=1,le=14)
    context_tokens:list[str]=Field(default_factory=list,max_length=4)

@app.post('/api/v1/conversations/{sid}/compare-places')
async def place_comparison(sid:str,body:PlaceComparisonRequest):
    async with lock(sid):
        state=session(sid);check(state,body.expected_revision)
        for token in body.context_tokens:hydrate(state,token,body.place_ids)
        from .agent import DecisionStep
        from .recommendations import begin_turn
        from .place_comparison import compare_places
        a=body.model_dump();state['active_day']=body.day
        begin_turn(state,[DecisionStep(place_comparison=a,target_days=[body.day])])
        try:await compare_places(state,a)
        except ValueError as exc:raise HTTPException(422,str(exc)) from None
        state.pop('_collect_meals',None)
        return store.save(state,body.expected_revision)

class Reference(BaseModel):
    ref_id:str
    kind:Literal["place"]="place"

class TurnRequest(BaseModel):
    edit_message_id:str=Field(default='',max_length=100)
    text:str=Field(min_length=1,max_length=4000)
    references:list[Reference]=Field(default_factory=list,max_length=8)
    expected_revision:int
    client_request_id:str=Field(min_length=1,max_length=100)
    context_token:str=""

def emit(turn,typ,payload):
    number=len(turn["events"])+1
    turn["events"].append({"event_id":turn["id"]+":"+str(number),"type":typ,"sequence":number,"payload":payload})

async def run_turn(turn,body):
    sid=turn["sid"]
    try:
        async with lock(sid):
            state=session(sid)
            if state["revision"] != body.expected_revision:
                raise ValueError("会话已更新，请重新发送。")
            branch_revision=None
            original_message=next((m for m in state['messages'] if m.get('id')==body.edit_message_id),{}) if body.edit_message_id else {}
            if body.edit_message_id:
                state,branch_revision=store.edit_base(state,body.edit_message_id)
                state['branch_id']=str(uuid.uuid4())
                state['revision']=body.expected_revision
            checkpoint=copy.deepcopy(state)
            if body.edit_message_id:
                original_refs={p['id']:p for p in original_message.get('reference_places',[])}
                for ref in body.references:
                    if ref.ref_id not in state['place_archive'] and ref.ref_id in original_refs:state['place_archive'][ref.ref_id]=copy.deepcopy(original_refs[ref.ref_id])
            else:hydrate(state,body.context_token,neighbors=True)
            prune(state)
            refs=[r.ref_id for r in body.references]
            if any(pid not in state['place_archive'] for pid in refs):
                raise ValueError("地点引用已失效，请重新选择。")
            before_workspace=copy.deepcopy(state)
            from .workflow import outcome, result_views
            emit(turn,"turn.started",{"message":"正在理解需求并查询地点…"})
            def report_progress(message):
                emit(turn,'task.progress',{'message':message})
            def publish_recommendations(current):
                emit(turn,'recommendations.preview',{'active_day':current['active_day'],'knowledge_recommendations':copy.deepcopy(current.get('knowledge_recommendations')),'meal_result_ids':copy.deepcopy(current.get('meal_result_ids')),'place_comparison':copy.deepcopy(current.get('place_comparison')),'visit_recommendations':copy.deepcopy(current.get('visit_recommendations',[])),'meal_suggestions':copy.deepcopy(current.get('meal_suggestions',[])),'places':[copy.deepcopy(current['place_archive'][pid]) for pid in dict.fromkeys([*[c['place_id'] for c in (current.get('knowledge_recommendations') or {}).get('choices',[])],*current.get('candidate_ids',[]),*(current.get('place_comparison') or {}).get('place_ids',[]),*[c['place_id'] for g in current.get('visit_recommendations',[]) for c in g.get('choices',[])],*[pid for g in current.get('meal_suggestions',[]) for pid in g.get('place_ids',[])]]) if pid in current['place_archive']]})
            if body.text.strip() in ('撤销','撤销上一步','撤销上次修改','恢复上一步'):
                prior=store.previous(state)
                if prior is None:
                    raise ValueError('没有可撤销的安排修改')
                for key in ('profile','places','place_archive','candidate_ids','selected_ids','stop_ids','plan','confirmed','confirmed_at','last_search','stop_settings','meal_suggestions','planning_notes','trip_brief','active_day','onboarding_completed','weather','load_acknowledgements','archive_references','day_feedback_seen','pending_insertions','applied_arrivals','last_applied_transport','transport_request','conversation_state'):
                    state[key]=prior.get(key,{})
                state['pending_change']=None
                result={'session':state,'answer':'已撤销上次安排修改，地图与时间轴同步恢复。','engine':'行程助手'}
            else:
                result=await graph.ainvoke({"session":state,"text":body.text,"refs":refs,"available_archives":store.archives()[:20],"progress":report_progress,"publish":publish_recommendations})
            new_workspace=None
            attachments=[]
            actions=result.get('ui_actions') or ([result['ui_action']] if result.get('ui_action') else [])
            for action in actions:
                if action.get('type')=='archive':
                    archived=store.archive(result['session'],action.get('title',''))
                    result['answer']+='\n已收藏为「'+archived['title']+'」，后续编辑不会改动此快照；可以在新行程里引用。'
                elif action.get('type')=='export':
                    kind=action.get('format','markdown')
                    attachments += [{'title':'下载 '+{'json':'JSON','markdown':'Markdown','text':'TXT','pdf':'PDF'}.get(kind,'Markdown')+' 行程','url':f'/api/v1/conversations/{sid}/export?format={kind}&revision={body.expected_revision+1}'}]
                    result['answer']+='\n已准备当前行程导出文件，点击下方下载。'
                elif action.get('type')=='reference':
                    aid=action.get('archive_id')
                    if not aid:
                        choices=store.archives()
                        if len(choices)!=1:raise ValueError('请在归档库选定要引用的行程，或提供它的名称')
                        aid=choices[0]['id']
                    new_workspace=await create_from_archive(aid,state['mode'])
                    result['answer']+='\n已基于归档创建新行程，日期已清空；请填写这次旅行的日期和同行偏好。'
            emit(turn,"assistant.text.delta",{"text":result["answer"]})
            state=result["session"]
            navigation=outcome(before_workspace,state,body.text)
            views=result_views(before_workspace,state) if not new_workspace else []
            if not new_workspace and navigation.get('day'):
                state['active_day']=navigation['day']
            elif state.get('conversation_state',{}).get('agent_owned') and not navigation:
                state['active_day']=min(before_workspace['active_day'],state['trip_brief']['days'])
            user_message_id=str(uuid.uuid4())
            state["messages"] += [{"id":user_message_id,"turn_id":turn["id"],"role":"user","text":body.text,"references":refs,"reference_places":[state["place_archive"][pid] for pid in refs if pid in state["place_archive"]]},
                                  {"id":str(uuid.uuid4()),"role":"assistant","text":result["answer"],"engine":result["engine"],"sources":result.get("web_sources",[]),"attachments":attachments,"views":views}]
            state["messages"]=state["messages"][-100:]
            state=store.save(state,body.expected_revision,checkpoint=checkpoint,message_id=user_message_id,branch_revision=branch_revision)
            if branch_revision is not None:
                from .history_edit import clear_branch_caches
                clear_branch_caches(sid)
                for old_id,old_turn in list(turns.items()):
                    if old_id!=turn['id'] and old_turn['sid']==sid and old_turn['done']:del turns[old_id]
                emit(turn,'conversation.rewound',{'message_id':body.edit_message_id})
            emit(turn,"itinerary.committed",{"state":new_workspace or state})
            if result.get("focus_place_id"):
                emit(turn,"map.focus",{"place_id":result["focus_place_id"]})
            if navigation and not new_workspace:emit(turn,"workspace.navigate",{**navigation,"phase":"committed"})
            emit(turn,"turn.completed",{"revision":state["revision"]})
    except asyncio.CancelledError:
        emit(turn,"turn.failed",{"message":"已停止生成，已保存的行程保留。"})
    except (ValueError,ProviderError) as exc:
        emit(turn,"turn.failed",{"message":str(exc)})
    except Exception:
        emit(turn,"turn.failed",{"message":"本轮生成未完成，请重试。"})
    finally:
        turn["done"]=True

@app.post("/api/v1/conversations/{sid}/turns")
async def create_turn(sid:str,body:TurnRequest):
    state=session(sid)
    for turn in turns.values():
        if turn["sid"]==sid and turn["request_id"]==body.client_request_id:
            if turn["body"] != body.model_dump():
                raise HTTPException(409,"幂等键对应不同请求")
            return {"turn_id":turn["id"]}
        if turn["sid"]==sid and not turn["done"]:
            raise HTTPException(409,"正在处理上一条消息，请等待或停止")
    if lock(sid).locked():
        raise HTTPException(409,"行程正在更新，请稍后重试")
    check(state,body.expected_revision)
    if body.edit_message_id:
        try:store.edit_base(state,body.edit_message_id)
        except ValueError as exc:raise HTTPException(422,str(exc)) from None
    if len(turns)>=100:
        for key in list(turns):
            if turns[key]["done"]:
                del turns[key]
                break
        else:
            raise HTTPException(429,"当前任务较多，请稍后重试")
    tid=str(uuid.uuid4())
    turn={"id":tid,"sid":sid,"request_id":body.client_request_id,"body":body.model_dump(),"events":[],"done":False}
    turns[tid]=turn
    turn["task"]=asyncio.create_task(run_turn(turn,body))
    return {"turn_id":tid}

@app.get("/api/v1/turns/{tid}/events")
async def events(tid:str,request:Request):
    turn=turns.get(tid)
    if not turn:
        raise HTTPException(404,"任务已过期，请刷新会话")
    last=request.headers.get("last-event-id","")
    try:
        index=int(last.rsplit(":",1)[-1]) if last.startswith(tid+":") else 0
    except ValueError:
        index=0
    async def stream():
        nonlocal index
        heartbeat=time.monotonic()
        while True:
            while index<len(turn["events"]):
                event=turn["events"][index]
                yield "id: "+event["event_id"]+"\nevent: update\ndata: "+json.dumps(event,ensure_ascii=False)+"\n\n"
                index+=1
            if turn["done"]:
                break
            if await request.is_disconnected():
                break
            if time.monotonic()-heartbeat>10:
                yield ": heartbeat\n\n"
                heartbeat=time.monotonic()
            await asyncio.sleep(.15)
    return StreamingResponse(stream(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

@app.post("/api/v1/turns/{tid}/cancel")
async def cancel(tid:str):
    turn=turns.get(tid)
    if not turn:
        raise HTTPException(404)
    if not turn["done"]:
        turn["task"].cancel()
        # Cancellation can arrive before run_turn starts and enters its finally block.
        try:
            await turn["task"]
        except asyncio.CancelledError:
            if not turn["done"]:
                emit(turn,"turn.failed",{"message":"已停止生成，已保存的行程保留。"})
                turn["done"]=True
    return {"ok":True}

DIST=ROOT/"frontend"/"dist"
if (DIST/"assets").is_dir():
    app.mount("/assets",StaticFiles(directory=DIST/"assets"),name="assets")
@app.get("/")
async def index():
    if not (DIST/"index.html").exists():
        raise HTTPException(503,"请先进入 frontend 执行 npm run build")
    return FileResponse(DIST/"index.html",headers={"Cache-Control":"no-store"})

class Selection(BaseModel):
    expected_revision:int
    place_id:str
    selected:bool=True
    context_token:str=""

@app.post("/api/v1/conversations/{sid}/selection")
async def select_place(sid:str,body:Selection):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        try:hydrate(state,body.context_token,[body.place_id])
        except ValueError as exc:raise HTTPException(422,str(exc)) from None
        if body.place_id not in state["place_archive"]:
            raise HTTPException(422,"地点引用已经失效")
        ids=state["selected_ids"]
        if body.selected and body.place_id not in ids:
            if len(ids)>=40:
                raise HTTPException(422,"最多暂存 40 个地点，请先整理")
            ids.append(body.place_id)
        if not body.selected:
            state["selected_ids"]=[i for i in ids if i!=body.place_id]
        prune(state)
        return store.save(state,body.expected_revision)

class Confirmation(BaseModel):
    expected_revision:int
    proposal_id:str=""
    accept:bool=True

@app.post("/api/v1/conversations/{sid}/confirmation")
async def confirmation(sid:str,body:Confirmation):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        try:
            if not body.accept:
                state["pending_change"]=None
                message="已取消待确认修改"
            else:
                if not body.proposal_id:
                    propose_change(state,confirm=True,summary="确认当前主行程")
                await accept_change(state,body.proposal_id or state["pending_change"]["id"])
                message="已确认并同步所有视图"
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from None
        state["messages"].append({"role":"assistant","engine":"行程助手","text":message})
        return store.save(state,body.expected_revision)

class TransportCompare(BaseModel):
    expected_revision:int
    mode:Literal["walking","driving"]

@app.post("/api/v1/conversations/{sid}/transport-preview")
async def transport_preview(sid:str,body:TransportCompare):
    async with lock(sid):
        import copy
        state=session(sid)
        check(state,body.expected_revision)
        if not state["stop_ids"]:
            raise HTTPException(422,"请先添加一个行程地点，再比较交通")
        candidate=copy.deepcopy(state)
        candidate["profile"]["transport"]=body.mode
        for preference in candidate.get("stop_settings",{}).values():
            preference["transport"]=None
        try:
            plan=await build_plan(candidate,candidate["stop_ids"])
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from None
        return {"mode":body.mode,"base_revision":state["revision"],"plan":plan}

@app.get("/api/v1/conversations")
async def list_conversations():
    return {"storage_id":store.identity(),"sessions":store.list_sessions()}

class UIError(BaseModel):
    id:str=Field(max_length=80)
    message:str=Field(max_length=1000)
    stack:str=Field(default="",max_length=2500)
    area:str=Field(default="app",max_length=30)

@app.post("/api/v1/ui-errors")
async def ui_error(body:UIError):
    import re
    from datetime import datetime,timezone
    def redact(text):
        text=re.sub(r"(?i)(key|jscode|token|authorization)=([^&\s]+)",r"\1=[redacted]",text)
        for secret in (setting("AMAP_JS_API_KEY"),setting("AMAP_JS_SECURITY_CODE"),setting("AMAP_WEB_SERVICE_KEY"),setting("VARIFLIGHT_API_KEY"),model_key()):
            if secret and len(secret)>6:
                text=text.replace(secret,"[redacted]")
        return text
    record={"id":body.id,"message":redact(body.message),"stack":redact(body.stack),"area":body.area,
            "at":datetime.now(timezone.utc).isoformat()}
    with store.lock, __import__("sqlite3").connect(store.path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS ui_errors(id TEXT PRIMARY KEY,body TEXT)")
        db.execute("INSERT OR REPLACE INTO ui_errors VALUES (?,?)",(body.id,json.dumps(record,ensure_ascii=False)))
        db.execute("DELETE FROM ui_errors WHERE rowid NOT IN (SELECT rowid FROM ui_errors ORDER BY rowid DESC LIMIT 50)")
    return {"ok":True,"id":body.id}

@app.get("/api/v1/ui-errors")
async def ui_errors():
    with store.lock, __import__("sqlite3").connect(store.path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS ui_errors(id TEXT PRIMARY KEY,body TEXT)")
        return [json.loads(r[0]) for r in db.execute("SELECT body FROM ui_errors ORDER BY rowid DESC LIMIT 10")]


class PlaceDetailRequest(BaseModel):
    expected_revision:int


@app.post('/api/v1/conversations/{sid}/place-details/{pid}')
async def place_details(sid:str,pid:str,body:PlaceDetailRequest):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        if pid not in state['place_archive']:
            raise HTTPException(404,'地点不存在')
        place=await enrich_place(state['place_archive'][pid],state['mode'])
        state['place_archive'][pid]=place
        prune(state)
        return {'state':store.save(state,body.expected_revision),'place':place}


class MealChoice(BaseModel):
    expected_revision:int
    place_id:str


@app.post('/api/v1/conversations/{sid}/meals/{kind}/choose')
async def choose_meal(sid:str,kind:str,body:MealChoice):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        group=next((g for g in state['meal_suggestions'] if g['id']==kind),None)
        if not group or body.place_id not in group['place_ids']:
            raise HTTPException(422,'请从本次用餐推荐中选择餐厅')
        try:
            await apply_meal_choice(state,kind,body.place_id)
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from None
        state['messages'].append({'role':'assistant','engine':'行程助手','text':f'已将「{state["place_archive"][body.place_id]["name"]}」加入{group["label"]}，路段与时间轴已重新计算。'})
        return store.save(state,body.expected_revision)


async def create_from_archive(aid,mode):
    try:
        archive=store.archived(aid)
    except KeyError:
        raise HTTPException(404,'归档不存在') from None
    source=archive['state']
    state=store.create(mode)
    for key in ('profile','trip_brief','place_archive','places','stop_ids','stop_settings','selected_ids'):
        state[key]=copy.deepcopy(source[key])
    state['profile']['date']=''
    state['applied_arrivals']=copy.deepcopy(source.get('applied_arrivals',{}))
    if source.get('transport_request'):state['transport_request']={**copy.deepcopy(source['transport_request']),'date':''}
    state['candidate_ids']=[]
    state['onboarding_completed']=False
    state['archive_references']=[{'id':aid,'title':archive['title'],'created_at':archive['created_at']}]
    await revise_trip(state,state['profile'],state['stop_ids'])
    state['messages']=[{'role':'assistant','text':'已引用「'+archive['title']+'」的路线和偏好。请补充本次出行日期，所有内容都可再修改。','engine':'行程资料库'}]
    return store.save(state,0)


class ArchiveRequest(BaseModel):
    expected_revision:int
    title:str=Field(default='',max_length=100)


@app.post('/api/v1/conversations/{sid}/archive')
async def archive_trip(sid:str,body:ArchiveRequest):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        return store.archive(state,body.title)


@app.get('/api/v1/archives')
async def archives():
    return {'archives':store.archives()}


@app.get('/api/v1/archives/{aid}')
async def archive_detail(aid:str):
    try:return store.archived(aid)
    except KeyError:raise HTTPException(404,'归档不存在') from None


def export_response(state,format):
    if format in ('text','pdf'):
        from .rich_exports import export_document
        return export_document(state,format)
    content=json.dumps(portable(state),ensure_ascii=False,indent=2) if format=='json' else markdown(state)
    extension='json' if format=='json' else 'md'
    return Response(content,media_type='application/json' if format=='json' else 'text/markdown; charset=utf-8',
                    headers={'Content-Disposition':attachment_name(state['profile']['city'],extension),'Cache-Control':'no-store'})


@app.get('/api/v1/conversations/{sid}/export')
async def export_trip(sid:str,format:Literal['markdown','json','text','pdf']='markdown',revision:int|None=None):
    state=session(sid)
    if revision is not None:check(state,revision)
    return export_response(state,format)


@app.get('/api/v1/archives/{aid}/export')
async def export_archive(aid:str,format:Literal['markdown','json','text','pdf']='markdown'):
    try:return export_response(store.archived(aid)['state'],format)
    except KeyError:raise HTTPException(404,'归档不存在') from None


class DaySelection(BaseModel):
    expected_revision:int
    day:int=Field(ge=1,le=14)


@app.post('/api/v1/conversations/{sid}/active-day')
async def active_day(sid:str,body:DaySelection):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        if body.day>state['trip_brief']['days']:raise HTTPException(422,'超出本次旅行天数')
        state['active_day']=body.day
        state['nearby_recommendations']={}
        prune(state)
        return store.save(state,body.expected_revision)


class LoadResponse(DaySelection):
    action:Literal['accept','move']


@app.post('/api/v1/conversations/{sid}/day-load')
async def day_load(sid:str,body:LoadResponse):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        try:message=await respond_to_load(state,body.day,body.action)
        except ValueError as exc:raise HTTPException(422,str(exc)) from None
        state['messages'].append({'role':'assistant','engine':'日程评价','text':message})
        return store.save(state,body.expected_revision)


@app.post('/api/v1/conversations/{sid}/weather')
async def refresh_weather(sid:str,body:PlaceDetailRequest):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        state['weather']=await trip_weather(state)
        state['weather']['start_date']=state['profile']['date']
        return store.save(state,body.expected_revision)


@app.post('/api/v1/conversations/{sid}/recommendations/{pid}')
async def nearby_recommendations(sid:str,pid:str,body:PlaceDetailRequest):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        if pid not in state['place_archive']:raise HTTPException(404,'地点不存在')
        anchor=state['place_archive'][pid]
        groups={}
        notes=[]
        brief=state['trip_brief']
        if brief['pets']:notes.append('推荐尚未核实宠物准入，请在出发前确认具体规则。')
        if brief['accessibility']:notes.append('推荐尚未核实无障碍设施，请向场所确认推车或轮椅通行条件。')
        food_query='素食餐厅' if '素' in brief['dietary'] else '餐厅'
        sights_query='公园' if brief['children'] or brief['pets'] else '博物馆' if any('博物' in interest for interest in brief['interests']) else '景点'
        for kind,query in [('food',food_query),('sights',sights_query)]:
            try:
                results=await search_places(query,anchor.get('city') or state['profile']['city'],state['mode'],anchor['location'],1500)
                results=[p for p in results if p['id']!=pid][:3]
                groups[kind]=[p['id'] for p in results]
                for place in results:state['place_archive'][place['id']]=place
            except ProviderError as exc:
                groups[kind]=[]
                notes.append(exc.message)
        state['nearby_recommendations']={'anchor_id':pid,'groups':groups,'notes':notes}
        prune(state)
        return store.save(state,body.expected_revision)


@app.post('/api/v1/conversations/{sid}/refresh-derived')
async def refresh_derived(sid:str,body:PlaceDetailRequest):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        await revise_trip(state,state['profile'],state['stop_ids'])
        return store.save(state,body.expected_revision)


class LegCompare(BaseModel):
    expected_revision:int
    from_id:str
    to_id:str


@app.post('/api/v1/conversations/{sid}/legs/compare')
async def compare_leg(sid:str,body:LegCompare):
    state=session(sid)
    check(state,body.expected_revision)
    from .transport_context import administrative
    visible=[pid for pid in state['stop_ids'] if state['stop_settings'].get(pid,{}).get('day',1)==state['active_day'] and not administrative(state['place_archive'][pid])]
    valid=any(a==body.from_id and b==body.to_id for a,b in zip(visible,visible[1:]))
    if not valid:raise HTTPException(422,'这两个地点不是当前同一天的相邻站点，请更新路线')
    from .transport_choices import publish
    try:
        return publish(state, await query_leg(state, body.from_id, body.to_id))
    except (ValueError, ProviderError) as exc:
        raise HTTPException(422, str(exc)) from None


@app.get('/api/v1/conversations/{sid}/browse/{pid}')
async def browse_context(sid:str,pid:str,context_token:str=''):
    state=session(sid)
    try:return await browse(state,pid,context_token)
    except ValueError as exc:raise HTTPException(422,str(exc)) from None


class InsertStop(BaseModel):
    expected_revision:int
    place_id:str
    day:int=Field(ge=1,le=14)
    position:Literal['start','after']
    after_id:str=''
    meal_group_id:str=''
    kind:Literal['visit','meal','rest']='visit'
    context_token:str=''
    pending_id:str=''


@app.post('/api/v1/conversations/{sid}/insert-stop')
async def insert_stop(sid:str,body:InsertStop):
    async with lock(sid):
        state=session(sid)
        check(state,body.expected_revision)
        try:
            hydrate(state,body.context_token,[body.place_id])
            if body.place_id not in state['place_archive']:raise ValueError('地点已失效，请重新选择')
            if body.place_id in state['stop_ids']:raise ValueError('该地点已在行程中，可在行程页调整位置')
            pending=next((item for item in state['pending_insertions'] if item['id']==body.pending_id and item['place_id']==body.place_id),None) if body.pending_id else None
            if body.pending_id and pending is None:raise ValueError('待加入事项已变化，请重新选择')
            if body.meal_group_id:
                group=next((g for g in state['meal_suggestions'] if g['id']==body.meal_group_id),None)
                if group is None or body.place_id not in group['place_ids']:raise ValueError('用餐候选已变化，请重新选择')
                if body.day!=group.get('day',1):
                    meal_kind=group.get('kind') or ('dinner' if 'dinner' in group['id'] else 'lunch')
                    new_id=meal_kind if body.day==1 else f'day{body.day}-{meal_kind}'
                    target=next((g for g in state['meal_suggestions'] if g['id']==new_id),None)
                    if target is None:
                        target={**copy.deepcopy(group),'id':new_id,'day':body.day,'kind':meal_kind}
                        target.pop('selected_id',None);state['meal_suggestions'].append(target)
                    if body.place_id not in target['place_ids']:target['place_ids'].append(body.place_id)
                    group=target
                await apply_meal_choice(state,group['id'],body.place_id,{'position':body.position,'after_id':body.after_id})
            else:
                ids=ordered_insertion(state,body.place_id,body.day,body.position,body.after_id)
                from .recommendations import selection_settings
                setting={**selection_settings(state,body.place_id,body.day),**((pending or {}).get('settings') or {}),'day':body.day,'kind':body.kind}
                if body.kind in ('rest','meal') and not setting.get('minutes'):setting.update(minutes=30 if body.kind=='rest' else 60,source='休息预留，可修改' if body.kind=='rest' else '用餐预留，可修改')
                await revise_trip(state,state['profile'],ids,{body.place_id:setting})
            state['pending_insertions']=[item for item in state['pending_insertions'] if item['place_id']!=body.place_id]
            state['messages'].append({'role':'assistant','engine':'行程编辑','text':f'已将「{state["place_archive"][body.place_id]["name"]}」放在第 {body.day} 天'+('第一站' if body.position=='start' else '「'+state['place_archive'][body.after_id]['name']+'」之后')+'，路线与时间已更新。'})
        except ValueError as exc:raise HTTPException(422,str(exc)) from None
        return store.save(state,body.expected_revision)


class CancelInsertion(BaseModel):
    expected_revision:int
    pending_id:str


@app.post('/api/v1/conversations/{sid}/cancel-insertion')
async def cancel_insertion(sid:str,body:CancelInsertion):
    async with lock(sid):
        state=session(sid);check(state,body.expected_revision)
        state['pending_insertions']=[item for item in state['pending_insertions'] if item['id']!=body.pending_id]
        return store.save(state,body.expected_revision)

from .workspace import register as register_workspace
register_workspace(app)

@app.get('/china-provinces.json')
async def china_boundaries():
    return FileResponse(DIST/'china-provinces.json',media_type='application/geo+json',headers={'Cache-Control':'public, max-age=86400'})

from .cities import register as register_cities
register_cities(app)
