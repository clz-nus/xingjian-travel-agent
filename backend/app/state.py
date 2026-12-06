"""Canonical trip state shared by chat, map, itinerary and refinement views."""
import copy
import json
import uuid
from datetime import date, datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field, field_validator
from .capability_client import calculate_plan as build_plan, trip_weather
from .trip_brief import TripBrief,current_memory,assess_day

class Profile(BaseModel):
    city: str = Field(default="", max_length=40)
    origin_city: str = Field(default="",max_length=40)
    date: str = ""
    start_time: str = "09:00"
    end_time: str = "22:00"
    transport: Literal["walking","driving"] = "walking"

    @field_validator("city","origin_city")
    @classmethod
    def clean_city(cls,value):
        from .transport_geography import city_name
        return city_name(value)

    @field_validator("date")
    @classmethod
    def valid_date(cls, value):
        if value:
            date.fromisoformat(value)
        return value

    @field_validator("start_time","end_time")
    @classmethod
    def valid_time(cls, value):
        datetime.strptime(value,"%H:%M")
        if len(value)!=5:
            raise ValueError("时间格式应为 HH:mm")
        return value

class ProfilePatch(BaseModel):
    city: str | None = Field(default=None,max_length=40)
    origin_city: str | None = Field(default=None,max_length=40)
    date: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    transport: Literal["walking","driving"] | None = None

class StopSetting(BaseModel):
    day:int=Field(default=1,ge=1,le=14)
    minutes: int | None = Field(default=None, ge=0, le=1440)
    not_before: str | None = None
    note: str = Field(default='', max_length=500)
    source: str = Field(default='用户设置', max_length=60)
    kind: Literal['visit','lunch','dinner','breakfast','meal','rest','custom','hotel','origin','end','station','airport'] = 'visit'
    transport: Literal['walking','driving','transit','rail','flight'] | None = None
    journey: dict | None = None

    @field_validator('not_before')
    @classmethod
    def valid_time(cls, value):
        if value:
            Profile.valid_time(value)
        return value


def normalize(state):
    import uuid
    for i,message in enumerate(state.setdefault('messages',[])):
        message.setdefault('id',str(uuid.uuid5(uuid.NAMESPACE_URL,state.get('id','')+':'+str(i)+':'+message.get('role','')+':'+message.get('text',''))))
    old_cities=(state['profile'].get('city',''),state['profile'].get('origin_city',''))
    old_request=dict(state.get('transport_request') or {})
    from .transport_geography import city_name
    for field in ('city','origin_city'):state['profile'][field]=city_name(state['profile'].get(field,''))
    if isinstance(state.get('transport_request'),dict):
        for field in ('origin_city','destination_city'):state['transport_request'][field]=city_name(state['transport_request'].get(field,''))
    if old_cities!=(state['profile']['city'],state['profile']['origin_city']) or old_request!=(state.get('transport_request') or {}):
        for obsolete in ('arrival_options','journey_options','current_memory'):state.pop(obsolete,None)
    for field in ('arrival_options','journey_options'):
        if ((state.get(field) or {}).get('route_planning') or {}).get('version',3)<3:state.pop(field,None)
    state['profile'].setdefault('origin_city','')
    state['trip_brief']={**TripBrief().model_dump(),**state.get('trip_brief',{})}
    state.setdefault('active_day',1)
    state.setdefault('onboarding_completed',bool(state.get('stop_ids') or state.get('messages')))
    state.setdefault('archive_references',[])
    state.setdefault('weather',{})
    state.setdefault('visit_recommendations',[])
    from .recommendations import refresh
    refresh(state)
    from .travel_research import refresh_related
    refresh_related(state)
    if state.get('arrival_options') and state['arrival_options'].get('brief_signature')!=__import__('backend.app.trip_brief',fromlist=['signature']).signature(state['trip_brief']):state.pop('arrival_options',None)
    quote=(state.get('arrival_options') or {}).get('ticket_query',{})
    if quote.get('offers'):
        try:
            stamp=datetime.fromisoformat(quote.get('queried_at',''))
            if stamp.tzinfo is None or (datetime.now(timezone.utc)-stamp).total_seconds()>600:state.pop('arrival_options',None)
        except (ValueError,TypeError):state.pop('arrival_options',None)
    state.setdefault('load_acknowledgements',{})
    state.setdefault('day_feedback_seen',{})
    state.setdefault('nearby_recommendations',{})
    state.setdefault("pending_insertions",[])
    state.setdefault("stop_settings",{})
    state.setdefault("meal_suggestions",[])
    state.setdefault("planning_notes",[])
    state.setdefault("selected_ids",[])
    state.setdefault("candidate_ids",[p["id"] for p in state.get("places",[])][-8:])
    state.setdefault("place_archive",{})
    for p in state.get("places",[]):
        state["place_archive"].setdefault(p["id"],p)
    state.setdefault("confirmed",False)
    state.setdefault("confirmed_at",None)
    state.setdefault("pending_change",None)
    state.setdefault("last_search",None)
    last=state.get('last_search') or {}
    destination=state['profile'].get('city','').removesuffix('市')
    if state.get('onboarding_completed') and not state.get('stop_ids') and destination and last.get('city') and last['city'].removesuffix('市')!=destination:
        state['candidate_ids']=[pid for pid in state['candidate_ids'] if state['place_archive'].get(pid,{}).get('city','').removesuffix('市')==destination]
        if not state['candidate_ids']:state['last_search']=None
        state['nearby_recommendations']={}
    # A legacy search could leave the default city while the itinerary was elsewhere.
    cities={state['place_archive'][i].get('city','').removesuffix('市') for i in state.get('stop_ids',[]) if i in state['place_archive']}
    cities.discard('')
    if len(cities)==1 and not state['profile'].get('city'):
        state['profile']['city']=next(iter(cities))
    prune(state)
    if state.get('plan') and 'days' not in state['plan']:
        daily=copy.deepcopy(state['plan'])
        daily.update(day=1,date=state['profile'].get('date',''))
        daily['assessment']=assess_day(state,daily,1)
        state['plan']['days']=[daily]
    from .meal_dependencies import hide_outdated_meals
    hide_outdated_meals(state)
    prune(state)
    for day in (state.get('plan') or {}).get('days',[]):
        if day.get('assessment',{}).get('load_policy_version')!=3:
            day['assessment']=assess_day(state,day,day['day'])
    state["current_memory"]=current_memory(state)
    return state

def prune(state):
    archive=state.setdefault("place_archive",{})
    for p in state.get("places",[]):
        archive.setdefault(p["id"],p)
    # Active objects are the latest batch plus explicit selections and itinerary stops.
    ids=list(dict.fromkeys([c['place_id'] for c in (state.get('knowledge_recommendations') or {}).get('choices',[])]+[pid for g in state.get('visit_recommendations',[]) for pid in g.get('place_ids',[])]+(state.get('place_comparison') or {}).get('place_ids',[])+state.get("candidate_ids",[])+state.get("selected_ids",[])+state.get("stop_ids",[])+[item["place_id"] for item in state.get("pending_insertions",[])]+[pid for values in state.get("nearby_recommendations",{}).get("groups",{}).values() for pid in values]+[pid for group in state.get("meal_suggestions",[]) for pid in group.get("place_ids",[])]))
    state["places"]=[archive[i] for i in ids if i in archive]
    for group in state.get('meal_suggestions',[]):
        selected=group.get('selected_id')
        if selected and selected in state.get('stop_ids',[]):
            if group.get('status') not in ('stale','unavailable','needs_anchor','review_required'):group['status']='chosen'
            group['time']=state.get('stop_settings',{}).get(selected,{}).get('not_before') or group['time']
        elif group.get('status')=='chosen':
            group['status']='suggested'
    if state.get("plan"):
        state["plan"]["status"]="confirmed" if state.get("confirmed") else "draft"

def replace_candidates(state, found, query, city, near=""):
    normalize(state)
    for p in found:
        state["place_archive"][p["id"]]=p
    state["candidate_ids"]=[p["id"] for p in found]
    state["last_search"]={"query":query,"city":city,"near":near}
    prune(state)

def fingerprint(state):
    return json.dumps({"profile":state["profile"],"stop_ids":state["stop_ids"]},sort_keys=True,ensure_ascii=False)

async def revise_trip(state, profile, ids, stop_settings=None, brief_patch=None, active_day=None):
    normalize(state)
    profile=Profile.model_validate(profile).model_dump()
    if profile["end_time"]<=profile["start_time"]:
        raise ValueError("结束时间必须晚于开始时间")
    if len(ids)!=len(set(ids)) or any(pid not in state['place_archive'] for pid in ids):
        raise ValueError('包含未知或重复地点')
    arrival_changed=any(profile.get(key)!=state['profile'].get(key) for key in ('origin_city','city','date'))
    candidate=copy.deepcopy(state)
    candidate["profile"]=profile
    candidate["stop_ids"]=ids
    if profile.get('city')!=state['profile'].get('city'):
        candidate['candidate_ids']=[]
        candidate['nearby_recommendations']={}
        candidate['last_search']=None
        candidate.pop('arrival_options',None)
    if brief_patch is not None:
        if 'children' in brief_patch and 'child_ages' not in brief_patch:
            brief_patch={**brief_patch,'child_ages':candidate['trip_brief']['child_ages'][:brief_patch['children']]}
        candidate['trip_brief']=TripBrief.model_validate({**candidate['trip_brief'],**brief_patch}).model_dump()
        candidate['onboarding_completed']=True
        if candidate['trip_brief']!=state['trip_brief']:
            candidate['nearby_recommendations']={}
            for preference in candidate['stop_settings'].values():
                if preference.get('source') in ('助手建议','模型游玩建议','类别估算'):
                    preference['minutes']=None
    if active_day is not None:
        candidate['active_day']=active_day
    candidate['active_day']=min(candidate['active_day'],candidate['trip_brief']['days'])
    for pid in ids:
        if pid not in state['stop_ids']:
            candidate['stop_settings'].setdefault(pid,{})['day']=candidate['active_day']
    if profile['transport']!=state['profile'].get('transport'):
        for preference in candidate['stop_settings'].values():
            if preference.get('transport') not in ('rail','flight') and (preference.get('journey') or {}).get('mode') not in ('rail','flight'):preference['transport']=None
    if stop_settings is not None:
        for pid, update in stop_settings.items():
            if pid not in candidate['place_archive']:
                raise ValueError('时间设置包含未知地点')
            merged={**candidate['stop_settings'].get(pid,{}), **update}
            candidate['stop_settings'][pid]=StopSetting.model_validate(merged).model_dump()
    cities={candidate['place_archive'][pid].get('city','').removesuffix('市') for pid in ids if pid in candidate['place_archive']}
    cities.discard('')
    if len(cities)==1 and profile.get('city')==state['profile'].get('city'):
        profile['city']=next(iter(cities))
        candidate['profile']=profile
    if any((candidate['stop_settings'].get(pid,{}).get('day') or 1)>candidate['trip_brief']['days'] for pid in ids):
        raise ValueError('仍有地点安排在超出旅行天数的日期，请同时调整这些地点的所属天')
    # References can be restored deliberately from archived messages.
    for idx,pid in enumerate(ids):
        p=candidate['place_archive'][pid]
        from .transport_context import administrative,area
        if administrative(p):
            pref=candidate['stop_settings'].get(pid,{})
            p['name']=pref.get('note') or p['name']
            before=next((candidate['place_archive'][x] for x in reversed(ids[:idx]) if not candidate['place_archive'][x].get('virtual') and not administrative(candidate['place_archive'][x]) and candidate['stop_settings'].get(x,{}).get('day',1)==pref.get('day',1)),None)
            following=next((candidate['place_archive'][x] for x in ids[idx+1:] if not candidate['place_archive'][x].get('virtual') and not administrative(candidate['place_archive'][x]) and candidate['stop_settings'].get(x,{}).get('day',1)==pref.get('day',1)),None)
            p['virtual']=False
            if pref.get('kind')=='origin' and before and area(before.get('city'))==area(p.get('city')):p['location']=before['location'];p['virtual']=True
            elif pref.get('kind')=='end' and following and area(following.get('city'))==area(p.get('city')):p['location']=following['location']
            elif p.get('administrative_location'):p['location']=p['administrative_location']
            continue
        if p.get('virtual'):
            pref=candidate['stop_settings'].get(pid,{})
            p['name']=pref.get('note','').strip() or '休息'
            anchor=next((candidate['place_archive'][x] for x in reversed(ids[:idx]) if not candidate['place_archive'][x].get('virtual') and candidate['stop_settings'].get(x,{}).get('day',1)==pref.get('day',1)),None)
            if anchor:p.update(location=anchor['location'],city=anchor.get('city',''),province=anchor.get('province',''))
    if profile.get('date')!=state['profile'].get('date'):
        for pref in candidate['stop_settings'].values():
            journey=pref.get('journey')
            if journey and journey.get('service_number'):
                journey['previous_service']={key:journey.get(key) for key in ('service_id','service_number','departure_time','arrival_time','date','source')}
                for key in ('service_id','service_number','departure_time','arrival_time','date'):journey.pop(key,None)
                journey.update(pending=True,source='旅行日期已修改，原班次需重新查询')
    prune(candidate)
    from .duration_estimator import initialize_durations
    await initialize_durations(candidate)
    candidate["plan"]=await build_plan(candidate,ids,reuse_routes=True)
    from .meal_dependencies import refresh_meal_dependencies
    await refresh_meal_dependencies(candidate)
    def schedule_settings(value):
        defaults={'day':1,'minutes':None,'not_before':None,'transport':None,'kind':'visit','note':'','journey':None}
        return {pid:{key:value.get('stop_settings',{}).get(pid,{}).get(key,default) for key,default in defaults.items()} for pid in ids}
    structural=(ids!=state["stop_ids"] or any(profile[k]!=state["profile"].get(k) for k in ("city","date","start_time","end_time","transport")) or schedule_settings(candidate)!=schedule_settings(state) or candidate['trip_brief']!=state['trip_brief'])
    state.update(profile=profile,stop_ids=ids,plan=candidate["plan"],stop_settings=candidate["stop_settings"],pending_change=None,
                 meal_suggestions=candidate['meal_suggestions'],messages=candidate['messages'],place_archive=candidate['place_archive'],candidate_ids=candidate['candidate_ids'],last_search=candidate.get('last_search'),nearby_recommendations=candidate['nearby_recommendations'],trip_brief=candidate['trip_brief'],active_day=candidate['active_day'],onboarding_completed=candidate['onboarding_completed'])
    state.pop('journey_options',None)
    state.pop('arrival_options',None)
    state['pending_insertions']=[item for item in state['pending_insertions'] if item['place_id'] not in ids]
    if structural:
        state["confirmed"]=False
        state["confirmed_at"]=None
    prune(state)
    return structural

def propose_change(state, *, profile=None, ids=None, confirm=False, summary=""):
    normalize(state)
    target_profile=Profile.model_validate(profile or state["profile"]).model_dump()
    target_ids=list(state["stop_ids"] if ids is None else ids)
    known=state["place_archive"]
    if len(target_ids)>64 or len(set(target_ids))!=len(target_ids) or any(pid not in known for pid in target_ids):
        raise ValueError("提议包含无效或重复地点，或超过 64 个地点")
    state["pending_change"]={"id":str(uuid.uuid4()),"profile":target_profile,"stop_ids":target_ids,
                             "confirm":confirm,"summary":summary,"base":fingerprint(state)}

async def accept_change(state, proposal_id):
    proposal=state.get("pending_change")
    if not proposal or proposal["id"]!=proposal_id:
        raise ValueError("待确认事项已经变化，请重新查看")
    if proposal["base"]!=fingerprint(state):
        raise ValueError("行程已修改，请重新提出变更")
    if proposal["confirm"] and not proposal["stop_ids"]:
        raise ValueError("请先选择地点，再标记当前安排")
    await revise_trip(state,proposal["profile"],proposal["stop_ids"])
    if proposal["confirm"]:
        state["confirmed"]=True
        state["confirmed_at"]=datetime.now(timezone.utc).isoformat()
    prune(state)

async def choose_meal(state, kind, pid, placement=None):
    """One mutation path for restaurant buttons and natural-language selections."""
    normalize(state)
    group=next((g for g in state['meal_suggestions'] if g['id']==kind),None)
    if not group or pid not in group['place_ids']:
        raise ValueError('请从本次用餐推荐中选择餐厅')
    meal_kind=group.get('kind') or kind
    day=group.get('day',1)
    other=state['stop_settings'].get(pid,{}).get('kind')
    if pid in state['stop_ids'] and other in ('lunch','dinner') and (other!=meal_kind or state['stop_settings'].get(pid,{}).get('day',1)!=day):
        raise ValueError('同一家餐厅暂只能安排一次，请为另一餐选择不同餐厅，或先移除原来的用餐安排')
    ids=[i for i in state['stop_ids'] if (state['stop_settings'].get(i,{}).get('kind')!=meal_kind or state['stop_settings'].get(i,{}).get('day',1)!=day) and i!=pid]
    visits={stop['place_id']:stop for stop in (state.get('plan') or {}).get('stops',[])}
    target=group['time']
    index=next((i for i,place_id in enumerate(ids) if visits.get(place_id,{}).get('day',1)==day and visits.get(place_id,{}).get('arrival','00:00')>=target),len(ids))
    if placement:
        from .insertions import ordered_insertion
        removed=[value for value in state['stop_ids'] if state['stop_settings'].get(value,{}).get('kind')==meal_kind and state['stop_settings'].get(value,{}).get('day',1)==day and value!=pid]
        ids=ordered_insertion(state,pid,day,placement['position'],placement.get('after_id',''),removed)
    else:
        ids.insert(index,pid)
    await revise_trip(state,state['profile'],ids,{pid:{'minutes':60,'not_before':target,'kind':meal_kind,'day':day,'source':'用餐预留，可编辑'}})
    group=next(g for g in state['meal_suggestions'] if g['id']==kind)
    group['selected_id']=pid
    group['status']='chosen'
    from .recommendations import refresh,close_meal_alternatives
    close_meal_alternatives(state,group)
    refresh(state)
    prune(state)

async def respond_to_load(state,day,action):
    daily=next((p for p in (state.get('plan') or {}).get('days',[]) if p['day']==day),None)
    if daily is None:
        raise ValueError('这一天尚未生成行程')
    assessment=daily['assessment']
    if action=='accept':
        state['load_acknowledgements'][str(day)]=assessment['fingerprint']
        assessment['acknowledged']=True
        assessment['needs_confirmation']=False
        return f'已确认保留第 {day} 天的安排。后续修改会重新评价负荷。'
    suggestion=assessment.get('suggestion')
    if action!='move' or not suggestion:
        raise ValueError('当前没有可应用的换天建议')
    target=suggestion['to_day']
    brief_patch={'days':max(state['trip_brief']['days'],target)}
    settings={pid:{'day':target,'not_before':None} for pid in suggestion['move_ids']}
    await revise_trip(state,state['profile'],state['stop_ids'],settings,brief_patch,day)
    state['weather']=await trip_weather(state)
    state['weather']['start_date']=state['profile']['date']
    return f'已将建议站点移到第 {target} 天，分别重算每天路线和时间。'
