"""Interpret compound requests, apply editable changes, then retrieve supporting POIs."""
import copy
import json
import re
from datetime import datetime, timezone, timedelta
from typing import TypedDict, Any
import httpx
from langgraph.graph import StateGraph, START, END
from .agent_models import (DayReference, Decision, DecisionStep, FreeNode, MealChoice,
                           MealRequest, SelectionChange, StopUpdate)
from .config import setting, model_base, model_key
from .capability_client import capability_session, search_places, search_web, trip_weather
from .providers import ProviderError
from .insertions import queue_insertion,requested_placement,authorized_order,ordered_insertion
from .state import normalize, replace_candidates, ProfilePatch, StopSetting, accept_change, revise_trip, prune, choose_meal, respond_to_load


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
    before_execution:dict
    execution_result:dict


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
    from .discovery_capability import find_meals as discover_meals
    return await discover_meals(s, requests, refs, searcher=search_places)


async def execute_one(state):
    if state['decision'].web_research:
        from .travel_research import research
        result=await research(state['session'],state['decision'].web_research,
                              searcher=search_places, web_searcher=search_web)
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
            from .discovery_capability import discover_places
            candidates=await discover_places(
                s,city=d.city,day=(d.target_days or [s['active_day']])[0],query=d.query,
                references=state.get('refs',[]),nearby=d.search_scope=='nearby' or d.intent=='nearby' and d.search_scope!='city',
                search_queries=d.search_queries,recommendation_only=d.recommendation_only,searcher=search_places,
            )
            if not candidates.city:
                parts.append('目的地还没有确定。可以告诉我出发地、天数和兴趣，我会先帮你比较方向。')
                prune(s)
                return {'session':s,'answer':'\n\n'.join(parts),'new_places':[],'ui_action':None}
            found,ref=candidates.places,candidates.anchor
            replace_candidates(s,found,candidates.query,candidates.city,ref['id'] if ref else '')
            if not s['stop_ids']:
                s['profile']['city']=candidates.city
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
        from .transport_capability import handle_leg_action
        parts.append(await handle_leg_action(s,d.journey_action))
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


async def run_tasks(state):
    from .turn_execution import execute_operations
    before = copy.deepcopy(state['session'])
    if state.get('agent_owned'):
        state['session']['task_report'] = []
    async with capability_session():
        result = await execute_operations(state, execute_one)
    return {'before_execution': before, 'execution_result': result}


async def finalize_turn(state):
    before, result = state['before_execution'], state['execution_result']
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


async def execute(state):
    return await finalize_turn({**state, **await run_tasks(state)})


builder=StateGraph(GraphState)
builder.add_node('understand',understand)
builder.add_node('execute',run_tasks)
builder.add_node('finalize',finalize_turn)
builder.add_edge(START,'understand')
builder.add_edge('understand','execute')
builder.add_edge('execute','finalize')
builder.add_edge('finalize',END)
graph=builder.compile()
