"""Interpret compound requests, apply editable changes, then retrieve supporting POIs."""
import asyncio
import json
import re
from datetime import datetime, timezone, timedelta
from typing import TypedDict, Any, Literal
import httpx
from pydantic import BaseModel, Field
from langgraph.graph import StateGraph, START, END
from .config import setting, model_base, model_key
from .providers import search_places, ProviderError, distance_m
from .weather import trip_weather
from .insertions import queue_insertion,requested_placement,authorized_order,ordered_insertion
from .state import normalize, replace_candidates, ProfilePatch, StopSetting, accept_change, revise_trip, prune, choose_meal, respond_to_load


class StopUpdate(StopSetting):
    place_id: str


class MealRequest(BaseModel):
    comparison:bool=False
    day:int|None=Field(default=None,ge=1,le=14)
    kind: Literal['lunch','dinner']
    anchor_id: str = ''
    query: str = Field(default='餐厅',max_length=80)
    time: str = ''
    radius_m: int = Field(default=1500,ge=100,le=5000)
    anchor_policy:Literal['auto','explicit']='auto'
    city:str=''
    search_scope:Literal['auto','city','nearby']='auto'


class MealChoice(BaseModel):
    group_id:str=''
    day:int|None=Field(default=None,ge=1,le=14)
    kind: Literal['lunch','dinner']
    place_id: str


class SelectionChange(BaseModel):
    place_id:str
    selected:bool=True


class FreeNode(BaseModel):
    content:str=Field(default='',max_length=300)
    minutes:int=Field(default=30,ge=1,le=1440)
    day:int=Field(default=1,ge=1,le=14)
    position:Literal['start','after']='after'
    after_id:str=''


class DayReference(BaseModel):
    kind:Literal['trip_day','calendar_date','relative_to_arrival','relative_to_day','last_day','view_day']
    day:int|None=Field(default=None,ge=1,le=14)
    date:str=''
    offset:int=Field(default=0,ge=-14,le=14)
    anchor_id:str=''
    source_text:str=''


class DecisionStep(BaseModel):
    task_id:str=''
    depends_on:list[str]=Field(default_factory=list,max_length=20)
    target_days:list[int]=Field(default_factory=list,max_length=14)
    day_reference:DayReference|None=None
    planning_goal:str=''
    planning_start:str=''
    recommendation_only:bool=False
    choose_place:dict=Field(default_factory=dict)
    search_scope:str=''
    search_queries:list[str]=Field(default_factory=list,max_length=3)
    order_authorized:bool=False
    placements:list[dict]=Field(default_factory=list,max_length=16)
    change_evidence:dict[str,str]=Field(default_factory=dict)

    web_research:dict=Field(default_factory=dict)
    place_comparison:dict=Field(default_factory=dict)
    itinerary_revision:dict=Field(default_factory=dict)
    named_place:dict=Field(default_factory=dict)
    move_request:dict=Field(default_factory=dict)
    transport_request:dict=Field(default_factory=dict)
    arrival_advice:bool=False
    use_search_results:bool=False
    free_nodes:list[FreeNode]=Field(default_factory=list,max_length=8)
    journey_action:dict=Field(default_factory=dict)
    intent: Literal['search','plan','update','confirm','cancel','nearby','transport','chat','archive','export','reference'] = 'chat'
    query: str = Field(default='',max_length=100)
    city: str = Field(default='',max_length=40)
    reply: str = Field(default='',max_length=2500)
    selected_place_ids: list[str] | None = Field(default=None,max_length=64)
    profile_patch: ProfilePatch = Field(default_factory=ProfilePatch)
    stop_updates: list[StopUpdate] = Field(default_factory=list,max_length=16)
    meal_requests: list[MealRequest] = Field(default_factory=list,max_length=28)
    meal_choices: list[MealChoice] = Field(default_factory=list,max_length=28)
    brief_patch:dict=Field(default_factory=dict)
    active_day:int|None=Field(default=None,ge=1,le=14)
    load_action:Literal['','accept','move']=''
    load_day:int|None=Field(default=None,ge=1,le=14)
    archive_id:str=''
    export_format:Literal['markdown','json','text','pdf']='markdown'
    archive_title:str=Field(default='',max_length=100)
    refresh_weather:bool=False
    complete_day:bool=False
    selection_changes:list[SelectionChange]=Field(default_factory=list,max_length=40)
    focus_place_id:str=""


class Decision(DecisionStep):
    understanding:str=Field(default='',max_length=1500)
    goals:list[str]=Field(default_factory=list,max_length=20)
    clarification:str=Field(default='',max_length=1500)
    assumptions:list[str]=Field(default_factory=list,max_length=12)
    tasks:list[DecisionStep]=Field(default_factory=list,max_length=20)


def parse_decision(content):
    raw=json.loads(content)
    if not isinstance(raw,dict):raise ValueError('Decision must be an object')
    # A compound wrapper or a synonymous tool name must not discard all of
    # the model's otherwise valid tasks. Unsupported operations still fail.
    aliases={'search_places':'search','place_search':'search','recommend':'search','recommendations':'search','recommend_places':'search','find_places':'search','plan_trip':'plan','plan_itinerary':'plan','itinerary':'plan','itinerary_plan':'plan','plan_visits':'plan','planning':'plan','arrange':'plan','update_trip':'update','update_profile':'update','query_transport':'transport','compare_transport':'transport','transport_compare':'transport','return':'transport','return_transport':'transport','return_trip':'transport','conversation':'chat'}
    intent=raw.get('intent')
    if isinstance(intent,str):raw['intent']=aliases.get(intent,intent)
    if raw.get('intent') not in DecisionStep.model_fields['intent'].annotation.__args__ and isinstance(raw.get('tasks'),list) and raw['tasks']:
        raw['intent']='update'
    nullable={'selected_place_ids','active_day','load_day'}
    raw={key:value for key,value in raw.items() if value is not None or key in nullable}
    for key in ('stop_updates','meal_requests','meal_choices','selection_changes'):
        if not isinstance(raw.get(key,[]),list):raise ValueError('Decision list has wrong type')
        cleaned=[]
        for item in raw.get(key,[]):
            if not isinstance(item,dict):raise ValueError('Decision action must be an object')
            keep_null={'minutes','not_before','transport','day'} if key=='stop_updates' else {'day'}
            cleaned.append({name:value for name,value in item.items() if value is not None or name in keep_null and name!='day'})
        raw[key]=cleaned
    if isinstance(raw.get('tasks'),list):
        raw['tasks']=[DecisionStep.model_validate(parse_decision(json.dumps(item,ensure_ascii=False)).model_dump(exclude_unset=True,exclude={'tasks'})) for item in raw['tasks'] if isinstance(item,dict)]
    if raw.get('export_format') in ('md','Markdown'):raw['export_format']='markdown'
    return Decision.model_validate(raw)


def interpret_model(content,session,fallback):
    """Adapt common mini-model field placement errors before validating actions."""
    from .trip_brief import TripBrief
    raw=json.loads(content)
    if not isinstance(raw,dict):raise ValueError('Decision must be an object')
    profile=raw.get('profile_patch') or {}
    brief=raw.get('brief_patch') or {}
    if isinstance(profile,dict):
        for name in list(profile):
            if name in TripBrief.model_fields:
                brief.setdefault(name,profile.pop(name))
    valid={}
    for name,value in brief.items():
        if name not in TripBrief.model_fields:continue
        try:TripBrief.model_validate({**session['trip_brief'],**fallback.brief_patch,**valid,name:value})
        except (ValueError,TypeError):continue
        valid[name]=value
    raw['brief_patch']=valid
    raw['profile_patch']=profile
    if fallback.free_nodes:
        known=session['place_archive']
        raw['free_nodes']=[node.model_dump() for node in fallback.free_nodes]
        raw['stop_updates']=[item for item in raw.get('stop_updates',[]) or [] if isinstance(item,dict) and item.get('place_id') in known]
        if isinstance(raw.get('selected_place_ids'),list):
            raw['selected_place_ids']=[pid for pid in raw['selected_place_ids'] if pid in known]
    if isinstance(raw.get('tasks'),list):
        raw['tasks']=[interpret_model(json.dumps(item,ensure_ascii=False),session,Decision()).model_dump(exclude_unset=True,exclude={'tasks'}) for item in raw['tasks'] if isinstance(item,dict)]
    return parse_decision(json.dumps(raw,ensure_ascii=False))


class GraphState(TypedDict,total=False):
    session: dict
    text: str
    refs: list[str]
    decision: Any
    engine: str
    warning: str
    answer: str
    new_places: list[dict]
    available_archives:list[dict]
    progress:Any
    publish:Any
    ui_actions:list[dict]
    ui_action:Any
    focus_place_id:str
    model_diagnostic:str
    agent_owned:bool
    semantic_frame:dict
    dialogue_source:str


def rule_decision(state):
    """Keyless demo compatibility; not used by the online agent."""
    from .offline_interpreter import rule_decision as offline
    return offline(state)


def orchestrate_decision(d,s,text,fallback=None):
    from .offline_interpreter import orchestrate_decision as offline
    return offline(d,s,text,fallback)


async def understand(state):
    """Online interpretation is owned by the agent; validators never parse prose."""
    normalize(state['session'])
    if not model_key() or setting('LLM_PROVIDER','openai')!='openai':
        if state['session']['mode']=='demo':
            from .offline_interpreter import interpret
            return {'decision':interpret(state),'engine':'离线演示助手','warning':''}
        return {'decision':Decision(intent='chat',reply='当前模型未配置，暂未修改行程。请先在设置中配置模型。'),'engine':'行程助手','warning':''}
    from .agent_plan import understand_plan
    return await understand_plan(state)



async def find_meals(s, requests, refs):
    groups,found,notes=[],[],[]
    for meal in requests:
        label='午餐' if meal.kind=='lunch' else '晚餐'
        day=meal.day or s.get('active_day',1)
        if day>s['trip_brief']['days']:raise ValueError('用餐安排超出本次旅行天数')
        group_id=meal.kind if day==1 else f'day{day}-{meal.kind}'
        if meal.comparison and meal.anchor_id:group_id+='@'+meal.anchor_id
        target=meal.time or ('12:00' if meal.kind=='lunch' else '18:00')
        datetime.strptime(target,'%H:%M')
        from .recommendation_geography import same_city,city_places
        city=meal.city or (s['place_archive'].get(meal.anchor_id,{}) if meal.anchor_policy=='explicit' else {}).get('city') or s['profile']['city']
        visits=[stop for stop in (s.get('plan') or {}).get('stops',[]) if stop.get('kind','visit')=='visit' and stop.get('day',1)==day and same_city(s['place_archive'].get(stop['place_id'],{}),city)]
        anchor=s['place_archive'].get(meal.anchor_id) if meal.anchor_policy=='explicit' else None
        if anchor and not same_city(anchor,city):anchor=None
        if anchor is None and visits:
            # Lunch after the last morning visit; dinner before the first evening visit.
            before=[stop for stop in visits if stop['arrival']<target]
            after=[stop for stop in visits if stop['arrival']>=target]
            stop=(before[-1] if before else visits[0]) if meal.kind=='lunch' else (after[0] if after else visits[-1])
            anchor=s['place_archive'].get(stop['place_id'])
        if anchor is None:
            anchor=next((s['place_archive'][pid] for pid in refs+[pid for pid in s['stop_ids'] if s['stop_settings'].get(pid,{}).get('day',1)==day] if pid in s['place_archive'] and same_city(s['place_archive'][pid],city)),None)
        if meal.search_scope=='city':anchor=None
        group={'id':group_id,'kind':meal.kind,'day':day,'label':label,'time':target,'anchor_name':anchor['name'] if anchor else '', 'anchor_id':anchor['id'] if anchor else '','search_scope':'around' if anchor else 'city','city':city,'requested_scope':meal.search_scope,'place_ids':[],
               'distances':{},'comparison':meal.comparison,'radius_m':meal.radius_m,'query':meal.query,'status':'suggested','anchor_policy':'explicit' if meal.anchor_policy=='explicit' or anchor and anchor['id'] in refs else 'auto'}
        try:
            from .personalization import queries,personalize,relevant_candidates
            effective_query=queries(s['trip_brief'])[0] if meal.query=='餐厅' or not re.search(r'餐|饭|小吃|咖啡|美食|清真|素食|面|粥|菜',meal.query) else meal.query
            results=await search_places(effective_query,(anchor or {}).get('city') or city,s['mode'],anchor['location'] if anchor else None,meal.radius_m)
            if not results and effective_query!='餐厅' and not re.search(r'素|清真|过敏|麸质',s['trip_brief'].get('dietary','')):
                results=await search_places('餐厅',(anchor or {}).get('city') or city,s['mode'],anchor['location'] if anchor else None,meal.radius_m)
                notes.append('严格关键词未找到候选，已在同一距离范围比较附近餐厅，具体菜品仍需核实饮食要求。')
            results=personalize(city_places(results,city),s['trip_brief'])
            from .personalization import rank_meals
            results=rank_meals(results,anchor)
            results=[p for p in results if p['id']!=(anchor or {}).get('id') and (not anchor or distance_m(anchor['location'],p['location'])<=meal.radius_m)]
            for p in relevant_candidates(results):
                meters=distance_m(anchor['location'],p['location']) if anchor else None
                if meters is None or meters<=meal.radius_m:
                    p={**p,**({'nearby_distance_m':meters,'nearby_anchor_id':anchor['id']} if anchor else {})}
                    found.append(p)
                    group['place_ids'].append(p['id']);group['distances'][p['id']]=meters
                    s['place_archive'][p['id']]=p
            notes.append(f'第 {day} 天{label}：'+(f'围绕「{anchor["name"]}」{meal.radius_m}米内' if anchor else f'在{city}市域内')+f'找到 {len(group["place_ids"])} 家候选；选择后才加入。')
        except ProviderError as exc:
            group['status']='unavailable'
            group['error']=exc.message
            notes.append(f'第 {day} 天{label}查询失败：{exc.message} 其他时间修改已保留，可以重试。')
        groups.append(group)
    from .meal_dependencies import planned_anchor,dependency
    for group in groups:
        anchor=s['place_archive'].get(group['anchor_id'])
        group['dependency_signature']=dependency(s,group,anchor)
    ids=[g['id'] for g in groups]
    s['meal_result_ids']=list(dict.fromkeys((s.get('meal_result_ids',[]) if s.get('_collect_meals') else [])+ids))
    kinds={g['id'] for g in groups}
    s['meal_suggestions']=[g for g in s['meal_suggestions'] if g['id'] not in kinds]+groups
    comparative=[g for g in s['meal_suggestions'] if g.get('comparison') and g['id'] in s['meal_result_ids']]
    if comparative:
        for group in comparative:
            peers=[g for g in comparative if g.get('day',1)==group.get('day',1) and g['kind']==group['kind']]
            anchors=list(dict.fromkeys(g['anchor_id'] for g in peers))
            if len(anchors)>1:
                from .place_comparison import publish_comparison
                publish_comparison(s,anchors,group.get('day',1),group['kind'])
                break
    if groups:
        s['candidate_ids']=list(dict.fromkeys(pid for g in s['meal_suggestions'] if g.get('status') in ('suggested','chosen') and g['id'] in s['meal_result_ids'] for pid in g['place_ids']))
        s['last_search']={'query':'用餐推荐','city':groups[0]['city'],'near':groups[0]['anchor_id']}
    return found,notes


async def execute_one(state):
    if state['decision'].web_research:
        from .travel_research import research
        result=await research(state['session'],state['decision'].web_research)
        return {'session':state['session'],'answer':result['summary'],'new_places':result['places'],'web_sources':result['sources'],'ui_action':None}
    if state['decision'].place_comparison:
        from .place_comparison import compare_places
        await compare_places(state['session'],state['decision'].place_comparison)
        return {'session':state['session'],'answer':'已按各自地点分组比较，尚未加入行程。','new_places':[]}
    if state['decision'].itinerary_revision:
        from .itinerary_revision import revise_days
        await revise_days(state['session'],state['decision'].itinerary_revision)
        return {'session':state['session'],'answer':'天数、当天安排和返程位置已经更新。','new_places':[]}
    if state['decision'].named_place:
        from .itinerary_revision import schedule_named
        return await schedule_named(state['session'],state['decision'].named_place)

    if state['decision'].choose_place:
        from .recommendations import selection_settings
        from .insertions import ordered_insertion
        a=state['decision'].choose_place;s=state['session'];pid=a['place_id'];day=a['day']
        if pid in s['stop_ids']:return {'session':s,'answer':'这个地点已经在行程里了。','new_places':[]}
        pref={**selection_settings(s,pid,day),'day':day,'kind':a.get('kind','visit')}
        if a.get('position'):
            ids=ordered_insertion(s,pid,day,a['position'],a.get('after_id',''))
            await revise_trip(s,s['profile'],ids,{pid:pref})
        else:queue_insertion(s,pid,day,settings=pref)
        return {'session':s,'answer':'选好了，可以接着指定放在哪一站前后。','new_places':[],'focus_place_id':pid}
    if state['decision'].move_request:
        from .stop_placement import move_stop
        m=state['decision'].move_request;s=state['session']
        await move_stop(s,m['place_id'],m['day'],m.get('position','end'),m.get('anchor_id',''),m.get('whole_transport',False),record_message=False)
        return {'session':s,'answer':s['last_position_change'],'new_places':[],'ui_action':None}
    s,d=state['session'],state['decision']
    normalize(s)
    patch=d.profile_patch.model_dump(exclude_none=True)
    found,parts=[],[]
    if d.free_nodes:
        from .workspace import add_free_node
        for item in d.free_nodes:
            await add_free_node(s,item.model_dump())
        parts.append('已加入自由节点，后续时间已重新计算。')
    if d.refresh_weather:
        s['weather']=await trip_weather(s)
        s['weather']['start_date']=s['profile']['date']
        day=next((item for item in s['weather'].get('days',[]) if item['day']==s['active_day']),None)
        message=(f'第 {s["active_day"]} 天 {day["date"]}：{day["description"]}，{day.get("temperature_min")}–{day.get("temperature_max")}℃。'+ '\n'.join(day.get('advice',[]))) if day and day.get('available') else (s['weather'].get('message') or (day or {}).get('message') or '请选择出发日期。')
        return {'session':s,'answer':message,'new_places':[],'ui_action':None}
    if d.complete_day:
        day=next((p for p in (s.get('plan') or {}).get('days',[]) if p['day']==(d.load_day or s['active_day'])),None)
        message=day['assessment']['summary'] if day else '当天尚未安排地点。'
        if day and day['assessment'].get('needs_confirmation'):message+=' 当天负荷偏高，请选择保留或接受换天建议。'
        return {'session':s,'answer':message,'new_places':[],'ui_action':None}
    if d.intent in ('archive','export','reference'):
        return {'session':s,'answer':'正在处理行程资料。','new_places':[],'ui_action':{'type':d.intent,'archive_id':d.archive_id,'format':d.export_format,'title':d.archive_title}}
    if d.load_action:
        message=await respond_to_load(s,d.load_day or s['active_day'],d.load_action)
        return {'session':s,'answer':message,'new_places':[],'ui_action':None}
    if d.intent=='cancel':
        s['pending_insertions']=[]
        s['pending_change']=None
        parts.append('已取消待加入或待确认的修改，当前路线保留。')
    elif d.intent=='confirm':
        if s.get('pending_insertions') and not s.get('pending_change'):
            return {'session':s,'answer':'请先选择新地点的加入位置，也可以告诉我放在第一站、某个地点前后或当天末尾。','new_places':[],'ui_action':None}
        if s.get('pending_change'):
            await accept_change(s,s['pending_change']['id'])
        else:
            s['confirmed']=True
        parts.append('已标记当前安排，你仍可随时修改地点、餐饮、时间和交通。')
    else:
        wants_edit=d.intent in ('plan','update') or bool(patch or d.stop_updates or d.brief_patch or d.active_day)
        if wants_edit:
            ids=d.selected_place_ids if d.intent=='plan' and d.selected_place_ids is not None else s['stop_ids']
            settings={u.place_id:u.model_dump(exclude={'place_id'},exclude_unset=True) for u in d.stop_updates}
            additions=[pid for pid in ids if pid not in s['stop_ids']]
            if not state.get('agent_owned') and additions and any(word in state.get('text','') for word in ('加入','加上','添加')) and not any(word in state.get('text','') for word in ('删除','删掉','不去','清空','替换','只去')) and any(pid not in ids for pid in s['stop_ids']):
                ids=list(s['stop_ids'])
                for pid in additions:
                    day=settings.get(pid,{}).get('day') or s['active_day']
                    placement=next((p for p in d.placements if p.get('place_id')==pid),None) if state.get('agent_owned') else requested_placement(s,state.get('text',''),day,pid)
                    ids=ordered_insertion({**s,'stop_ids':ids},pid,day,placement['position'],placement.get('after_id','')) if placement else ids+[pid]
            if additions and not (d.use_search_results or d.order_authorized or not state.get('agent_owned') and authorized_order(state.get('text',''))):
                for pid in additions:
                    queue_insertion(s,pid,settings.get(pid,{}).get('day') or d.active_day or s['active_day'],settings=settings.get(pid,{}))
                ids=list(s['stop_ids'])
                settings={pid:value for pid,value in settings.items() if pid in ids}
                parts.append('已准备加入 '+str(len(additions))+' 个地点，请选择所属天和插入位置，确认后才会更新路线。')
            if not additions or d.use_search_results or d.order_authorized or not state.get('agent_owned') and authorized_order(state.get('text','')) or patch or settings or d.brief_patch or d.active_day:
                await revise_trip(s,{**s['profile'],**patch},ids,settings,d.brief_patch or None,d.active_day)
                parts.append('已同步更新地图和行程，可继续修改或撤销。')
            if d.brief_patch:
                b=s['trip_brief']
                parts.append(f'本次偏好：{b["days"]} 天，成人 {b["adults"]}、老人 {b["seniors"]}、儿童 {b["children"]}、宠物 {b["pets"]}；风格 '+('、'.join(b['styles']) or '待定')+'。')
            if d.stop_updates:
                parts.append('已记录各站停留时长与期望时段，路段耗时按当前交通重新核算。')
            if s.get('plan'):
                parts.extend(w for w in s['plan']['warnings'] if any(x in w for x in ('超过期望','无法在','步行约')))
        if d.intent in ('search','nearby'):
            from .recommendation_geography import anchor_for_search,city_places
            city=d.city or s['profile']['city']
            day=(d.target_days or [s['active_day']])[0]
            ref=anchor_for_search(s,city,day,state.get('refs',[]),nearby=d.search_scope=='nearby' or d.intent=='nearby' and d.search_scope!='city')
            if not city:
                parts.append('目的地还没有确定。可以告诉我出发地、天数和兴趣，我会先帮你比较方向。')
                prune(s)
                return {'session':s,'answer':'\n\n'.join(parts),'new_places':[],'ui_action':None}
            query=d.query or '景点'
            from .personalization import retrieval_query
            query=retrieval_query(query,s['trip_brief'],city)
            prefix=re.escape(city.removesuffix('市')) if city else ''
            if re.fullmatch('(?:'+prefix+r'(?:市)?)?(?:市内|当地|的|周边|旅游|游玩|推荐|热门|好玩|适合散步的)*景点(?:推荐)?',query):query='景点'
            queries=list(dict.fromkeys(d.search_queries or [query]))[:2]
            async def retrieve(q):return await search_places(q,city,s['mode'],ref['location'] if ref else None,5000 if d.recommendation_only else 1500)
            batches=await asyncio.gather(*(retrieve(q) for q in queries),return_exceptions=True)
            found=[]
            for search_query,batch in zip(queries,batches):
                if isinstance(batch,Exception):continue
                found.extend({**p,'discovery_queries':[search_query]} for p in batch)
            if not found and batches and isinstance(batches[0],Exception):raise batches[0]
            merged={}
            for p in found:
                existing=merged.get(p['id'])
                if existing:existing['discovery_queries']=list(dict.fromkeys(existing.get('discovery_queries',[])+p.get('discovery_queries',[])))
                else:merged[p['id']]=p
            found=city_places(list(merged.values()),city)

            if query in ('景点','公园','自然景点'):
                found=[p for p in found if not re.search(r'售票处|停车场|出入口|卫生间|检票处|便利店',p.get('name',''))]
            from .personalization import personalize,collapse_places
            if query in ('景点','公园','自然景点','博物馆'):found=collapse_places(found)
            found=personalize(found,s['trip_brief'])
            replace_candidates(s,found,d.query or '景点',city,ref['id'] if ref else '')
            if not s['stop_ids']:
                s['profile']['city']=city
            parts.append((f'以「{ref["name"]}」为中心，' if ref else '')+f'找到 {len(found)} 个地点；已替换本轮候选，暂存和行程保留。')
        if d.meal_requests:
            meals,notes=await find_meals(s,d.meal_requests,state.get('refs',[]))
            found+=meals
            parts+=notes
        for choice in d.meal_choices:
            place=s['place_archive'].get(choice.place_id)
            if not place or not any(word in place.get('category','') for word in ('餐','美食')):
                raise ValueError('请明确选择一个已有餐厅作为用餐地点')
            choice_day=choice.day or s.get('active_day',1)
            matching=[g for g in s['meal_suggestions'] if g.get('day',1)==choice_day and g.get('kind')==choice.kind and choice.place_id in g.get('place_ids',[])]
            choice_id=choice.group_id or (matching[0]['id'] if len(matching)==1 else choice.kind if choice_day==1 else f'day{choice_day}-{choice.kind}')
            group=next((g for g in s['meal_suggestions'] if g['id']==choice_id),None)
            if group is None:
                group={'id':choice_id,'kind':choice.kind,'day':choice_day,'label':'午餐' if choice.kind=='lunch' else '晚餐','time':'12:00' if choice.kind=='lunch' else '18:00',
                       'anchor_id':s['stop_ids'][0] if s['stop_ids'] else choice.place_id,'place_ids':[], 'radius_m':1500,'status':'suggested'}
                s['meal_suggestions'].append(group)
            if choice.place_id not in group['place_ids']:
                group['place_ids'].append(choice.place_id)
            placement=next((p for p in d.placements if p.get('place_id')==choice.place_id),None) if state.get('agent_owned') else requested_placement(s,state.get('text',''),choice_day,choice.place_id)
            if choice.place_id not in s['stop_ids'] and placement is None and not (d.use_search_results or d.order_authorized or not state.get('agent_owned') and authorized_order(state.get('text',''))):
                queue_insertion(s,choice.place_id,choice_day,choice_id)
                parts.append('已准备将「'+place['name']+'」作为'+group['label']+'，请在加入位置中选择放在哪一站前后。')
                continue
            await choose_meal(s,choice_id,choice.place_id,placement)
            parts.append(f'已将「{place["name"]}」设为{group["label"]}，路线和时间已重新计算。')
        if d.intent=='transport' and not patch and not d.journey_action:
            parts.append('可以随时比较步行与驾车，或说“改成驾车”；也可分别设置每一段交通。出租车按驾车路线估算，市内可比较步行、坐车与公交/地铁，跨市可比较动车，跨省还可比较飞机。铁路和飞机的班次票价需在官方入口核实。')
        if not parts:
            from .preference_policy import grounded_reply
            parts.append(grounded_reply(d.reply,s) or '已沿用本次已保存的设置，可以继续调整具体地点、餐饮或交通。')
    if d.journey_action:
        from .journeys import apply_journey
        if d.journey_action.get('action') in ('select','apply'):
            from .transport_choices import apply_selected
            if not d.journey_action.get('option_id'):raise ValueError(d.journey_action.get('message') or '请先查询并选定交通方案')
            await apply_selected(s,d.journey_action['option_id'],record_message=False)
        else:await apply_journey(s,d.journey_action)
        parts.append('已查询此段交通方案，请按卡片编号选择或点击应用。' if d.journey_action.get('action')=='compare' else '已应用「'+s.get('last_applied_transport',{}).get('label','所选交通方案')+'」，第 '+str(s['active_day'])+' 天的接驳、等候与行程时间已同步。'+s.get('last_applied_transport',{}).get('warning',''))
    for selection in d.selection_changes:
        if selection.place_id not in s['place_archive']:raise ValueError('暂存操作包含未知地点')
        if selection.selected and selection.place_id not in s['selected_ids']:
            if len(s['selected_ids'])>=40:raise ValueError('最多暂存 40 个地点')
            s['selected_ids'].append(selection.place_id)
        if not selection.selected:s['selected_ids']=[pid for pid in s['selected_ids'] if pid!=selection.place_id]
        parts.append('已'+('暂存' if selection.selected else '取消暂存')+'「'+s['place_archive'][selection.place_id]['name']+'」。')
    if d.focus_place_id:
        if d.focus_place_id not in s['place_archive']:raise ValueError('聚焦操作包含未知地点')
        if d.focus_place_id not in s['selected_ids'] and d.focus_place_id not in s['candidate_ids'] and d.focus_place_id not in s['stop_ids']:
            s['candidate_ids']=[d.focus_place_id]
        parts.append('地图已聚焦「'+s['place_archive'][d.focus_place_id]['name']+'」。')
    if any(k in patch for k in ('date','city')) or 'days' in d.brief_patch:
        s['weather']=await trip_weather(s)
        s['weather']['start_date']=s['profile']['date']
    if state.get('text') and (d.stop_updates or d.meal_requests or d.meal_choices or patch):
        s['planning_notes']=[*s['planning_notes'],state['text']][-20:]
    if state.get('warning'):
        parts.append(state['warning'])
    prune(s)
    return {'session':s,'answer':'\n\n'.join(parts),'new_places':found,'ui_action':None,'focus_place_id':d.focus_place_id}


async def execute_operations(state):
    d=state['decision']
    if d.transport_request and (not d.tasks or not state.get('agent_owned')):
        state['session']['transport_request']=d.transport_request
        state['session'].pop('arrival_options',None)
        state['session'].pop('journey_options',None)
    if not getattr(d,'tasks',None):return await execute_one(state)
    s=state['session']
    from .recommendations import begin_turn
    begin_turn(s,d.tasks)
    answers=[];found=[];actions=[];report=[];focus='';outcomes={};outputs={};research_records=[];related_groups=[]
    if d.profile_patch.model_fields_set or d.brief_patch or d.stop_updates or d.free_nodes or d.active_day or d.selection_changes or d.selected_place_ids is not None:
        base=Decision(intent='plan' if d.selected_place_ids is not None else 'update',profile_patch=d.profile_patch,brief_patch=d.brief_patch,stop_updates=d.stop_updates,free_nodes=d.free_nodes,active_day=d.active_day,selected_place_ids=d.selected_place_ids,selection_changes=d.selection_changes,order_authorized=d.order_authorized,placements=d.placements)
        edited=await execute_one({**state,'decision':base,'warning':''})
        answers.append(edited['answer']);report.append({'task':'更新本次信息','status':'done'})
    # Filters for this turn reference the destination, not stale candidate lists or old search messages.
    tasks_by_id={task.task_id:task for task in d.tasks}
    for index,task in enumerate(d.tasks):
        label='网页资料查询' if task.web_research else '地点对比' if task.place_comparison else '应用交通方案' if task.journey_action.get('action') in ('select','apply') else '交通方案比较' if task.journey_action else '城际交通比较' if task.arrival_advice else '天气' if task.refresh_weather else '午晚餐推荐' if task.meal_requests else '地点检索 · '+(task.query or '景点') if task.intent in ('search','nearby') else '行程导出' if task.intent=='export' else '收藏行程' if task.intent=='archive' else '规划游玩行程' if task.intent=='plan' and task.use_search_results else '调整行程'
        if state.get('progress'):state['progress']('正在完成 '+str(index+1)+'/'+str(len(d.tasks))+'：'+label)
        failed_dependencies=[dep for dep in task.depends_on if outcomes.get(dep)!='done']
        if task.arrival_advice:
            # An optional venue shortlist is not a prerequisite for querying a known leg.
            failed_dependencies=[dep for dep in failed_dependencies if not (
                dep in tasks_by_id and tasks_by_id[dep].use_search_results
            )]
        if failed_dependencies:
            report.append({'task':label,'status':'blocked','reason':'前置任务尚未完成，未使用旧候选继续执行。'});outcomes[task.task_id]='blocked';continue
        before=__import__('copy').deepcopy(s)
        try:
            if len(task.target_days)==1:s['active_day']=task.target_days[0]
            if task.arrival_advice:
                from .cities import arrival_options
                if task.transport_request:
                    s['transport_request']=task.transport_request
                    s.pop('arrival_options',None)
                if s.get('transport_request'):
                    s['active_day']=s['transport_request']['day']
                    if s['active_day']>s['trip_brief']['days']:raise ValueError('交通目标天超出行程，请先扩展天数，不能截断为当前天。')
                    if s.get('plan'):
                        from .planning import build_plan
                        s['plan']=await build_plan(s)
                result=await arrival_options(s);s['arrival_options']=result
                if result.get('available'):
                    where=result.get('placement',{});location=('「'+where.get('anchor_name','')+'」'+('之后' if where.get('position')=='after' else '之前')) if where.get('anchor_name') else ('当天开头' if where.get('position')=='start' else '当天末尾')
                    lines=[f'这段交通将安排在第 {where.get("day",s["active_day"])} 天 · {location}'+(' · 不早于 '+where['not_before'] if where.get('not_before') else ''),f'{result["origin_city"]} → {result["destination_city"]}，建议比较以下出行方式：']
                    if where.get('warning'):lines.append(where['warning'])
                    for option in result['options']:
                        if not option.get('available'):continue
                        route=option.get('route') or {}
                        service=option.get('selected_service')
                        if service:
                            price=service.get('price')
                            detail=f"{service['date']} {service['departure_time']}—{service['arrival_time']} · {service['duration_minutes']} 分钟"+(' · 参考票价 ¥'+str(price) if price is not None else ' · 票价待核实')
                        else:detail=('干线暂估 '+'–'.join(map(str,option['duration_range']))+' 分钟，班次与票价待核实') if option.get('pending') else ('地图估算约 '+str(route.get('duration_minutes','待查'))+' 分钟')
                        if option.get('total_duration_range'):detail+='；含接驳 / 等候全程暂估 '+'–'.join(map(str,option['total_duration_range']))+' 分钟'
                        lines.append('• 方案 '+str(option.get('number',result['options'].index(option)+1))+' · '+option.get('label',option['mode'])+'：'+detail+('；结合本次偏好优先比较' if option.get('recommended') else ''))
                        lines.extend('  '+note for note in option.get('notes',[]) if any(w in note for w in ('长时间驾车','周边城市机场','携宠限制','无障碍')))
                    if result.get('ticket_query',{}).get('message'):lines.append(result['ticket_query']['message'])
                    lines.append('可在交通页查看车站 / 机场组合与官方入口；出发城市不会作为游玩目的地。')
                    answers.append('\n'.join(lines))
                else:answers.append(result.get('message','请补充出发地和目的地'))
            else:
                refs=[pid for pid in state.get('refs',[]) if pid in s['place_archive']]
                if not refs and not state.get('agent_owned'):refs=[p['id'] for p in found if not any(w in p.get('category','') for w in ('餐','饮品'))][:3]
                step=Decision.model_validate(task.model_dump(exclude_unset=True))
                if task.intent=='plan' and (task.use_search_results or task.selected_place_ids is None and not s['stop_ids']):
                    source_places=[p for dep in task.depends_on for p in outputs.get(dep,[])] or ([] if state.get('agent_owned') else found)
                    from .recommendations import stage
                    groups=stage(s,source_places,task.target_days or d.target_days or list(range(1,s['trip_brief']['days']+1)),task.planning_goal,task.planning_start,city=task.city or next((t.city for t in d.tasks if t.task_id in task.depends_on and t.city),'') or (s.get('last_search') or {}).get('city',''))
                    step=Decision(intent='chat',reply='这些是待选地点，选好后再加入行程。')
                result=await execute_one({**state,'session':s,'decision':step,'refs':refs,'warning':''})
                if result.get('ui_action'):actions.append(result['ui_action'])
                else:
                    from .preference_policy import grounded_reply
                    answer=grounded_reply(result['answer'],s)
                    if answer:answers.append(answer)
                outputs[task.task_id]=result.get('new_places',[])
                found.extend(result.get('new_places',[]));focus=result.get('focus_place_id') or focus
            status='done'
            if task.arrival_advice and not result.get('available'):status='needs_input'
            if task.intent=='plan' and task.use_search_results and not any(g.get('choices') for g in s.get('visit_recommendations',[]) if not task.target_days or g['day'] in task.target_days):status='needs_input'
            if task.intent in ('search','nearby') and not s['profile'].get('city') and not task.city:status='needs_input'
            if task.refresh_weather and (not s['profile'].get('date') or not s['profile'].get('city')):status='needs_input'
            if task.meal_requests:
                relevant=[g for g in s['meal_suggestions'] if any(g.get('kind')==m.kind and g.get('day',1)==(m.day or s['active_day']) for m in task.meal_requests)]
                if not relevant:status='needs_input'
                elif any(g.get('status')=='unavailable' for g in relevant):status='needs_retry'
            if state.get('publish') and (task.use_search_results or task.meal_requests or task.place_comparison or task.web_research):state['publish'](s)
            if task.web_research:
                research_records.append(__import__('copy').deepcopy(s.get('web_research') or {}))
                if s.get('knowledge_recommendations'):related_groups.append(__import__('copy').deepcopy(s['knowledge_recommendations']))
            outcomes[task.task_id]=status
            report.append({'task':label,'status':status})
        except (ValueError,ProviderError) as exc:
            s.clear();s.update(before)
            error=getattr(exc,'message',str(exc))
            answers.append(label+'暂未完成：'+error+'。其他已完成的修改已保留。')
            outcomes[task.task_id]='needs_retry'
            report.append({'task':label,'status':'needs_retry','reason':error})
    if related_groups:
        merged=__import__('copy').deepcopy(related_groups[-1]);seen=set();merged['choices']=[]
        for g in related_groups:
            if g['day']!=merged['day']:continue
            for c in g['choices']:
                if c['place_id'] not in seen:merged['choices'].append(c);seen.add(c['place_id'])
        merged['choices']=merged['choices'][:12];merged['topic']='；'.join(dict.fromkeys(g['topic'] for g in related_groups if g['day']==merged['day']))
        for field in ('source_ids','anchor_ids','notes'):merged[field]=list(dict.fromkeys(v for g in related_groups if g['day']==merged['day'] for v in g.get(field,[])))
        s['knowledge_recommendations']=merged
        s['candidate_ids']=[c['place_id'] for c in merged['choices']]
    if found:
        # Each search owns its candidate replacement; never accumulate old task results.
        prune(s)
    s.pop('_collect_meals',None)
    s['task_report']=report
    if not state.get('agent_owned') and any(t.intent=='plan' and t.use_search_results for t in d.tasks):
        from .visit_draft import overview
        answers.insert(0,'当前游玩安排：\n'+overview(s))
    routes=[t.transport_request for t in d.tasks if t.arrival_advice and t.transport_request]
    if not routes and d.transport_request:routes=[d.transport_request]
    for r in routes:
        answers.insert(0,'本轮按'+('返程' if r['purpose']=='return' else '后续交通')+'处理：第 '+str(r['day'])+' 天'+('（'+r['date']+'）' if r.get('date') else '')+' '+r['origin_city']+' → '+r['destination_city']+('，不早于 '+r['not_before'] if r.get('not_before') else '')+'；保留已确定的去程，返程待你选择方案后应用。')
    from .preference_policy import trip_summary
    from .personalization import advice
    answers.append(trip_summary(s)+'\n'+'\n'.join(advice(s['trip_brief'])))
    completion='本轮任务：'+'；'.join(('✓ ' if item['status']=='done' else '待补充 · ' if item['status']=='needs_input' else '待重试 · ')+item['task'] for item in report)
    warning=state.get('warning')
    return {'session':s,'answer':completion+'\n\n'+'\n\n'.join(dict.fromkeys(answers))+(('\n\n'+warning) if warning else ''),'new_places':found,'ui_actions':actions,'ui_action':None,'focus_place_id':focus,'research_results':research_records,'executed_tasks':[t.model_dump(exclude_defaults=True) for t in d.tasks if outcomes.get(t.task_id)=='done']}


async def execute(state):
    before=__import__('copy').deepcopy(state['session'])
    if state.get('agent_owned'):state['session']['task_report']=[]
    result=await execute_operations(state)
    d=state['decision'];s=result['session']
    from .recommendations import refresh
    refresh(s)
    prune(s)
    research_tasks=[t for t in result.get('executed_tasks',[]) if t.get('web_research')]
    if research_tasks:
        records=result.get('research_results') or [s.get('web_research') or {}]
        result['web_sources']=list({r['url']:r for record in records for r in record.get('sources',[]) if r['id'] in record.get('source_ids',[])}.values())
    if state.get('agent_owned'):
        s['conversation_state']={'agent_owned':True,'executed_tasks':result.get('executed_tasks',[]),'understanding':d.understanding,'goals':d.goals,'target_days':d.target_days,'transport_request':s.get('transport_request',{}),'pending_question':d.clarification,'pending_request':state.get('dialogue_source',state['text']) if d.clarification else '', 'semantic_frame':state.get('semantic_frame',{}), 'referents':list(dict.fromkeys([u.place_id for t in d.tasks for u in t.stop_updates]+[t.move_request['place_id'] for t in d.tasks if t.move_request.get('place_id')]+[t.focus_place_id for t in d.tasks if t.focus_place_id])), 'task_report':s.get('task_report',[])}
        from .conversation_reply import compose
        result['answer']=await compose(state,result,before)
    return result


builder=StateGraph(GraphState)
builder.add_node('understand',understand)
builder.add_node('execute',execute)
builder.add_edge(START,'understand')
builder.add_edge('understand','execute')
builder.add_edge('execute',END)
graph=builder.compile()