"""Trip-wide preferences, authoritative model memory and day-level assessments."""
import hashlib
import json
from pydantic import BaseModel, Field, model_validator


class TripBrief(BaseModel):
    auto_recommendations:bool=True
    adults:int=Field(default=1,ge=1,le=50)
    seniors:int=Field(default=0,ge=0,le=50)
    children:int=Field(default=0,ge=0,le=50)
    child_ages:list[int]=Field(default_factory=list,max_length=50)
    pets:int=Field(default=0,ge=0,le=20)
    pet_notes:str=Field(default='',max_length=200)
    days:int=Field(default=1,ge=1,le=14)
    styles:list[str]=Field(default_factory=lambda:['休闲'],max_length=10)
    purposes:list[str]=Field(default_factory=list,max_length=10)
    interests:list[str]=Field(default_factory=list,max_length=15)
    pace:str=Field(default='适中',max_length=20)
    budget_per_person:float|None=Field(default=None,ge=0,le=1000000)
    max_daily_hours:float=Field(default=8,ge=2,le=16)
    walking_limit_minutes:int=Field(default=120,ge=10,le=600)
    accessibility:bool=False
    dietary:str=Field(default='',max_length=300)
    avoid:str=Field(default='',max_length=300)
    accommodation:str=Field(default='',max_length=300)
    notes:str=Field(default='',max_length=1000)

    @model_validator(mode='after')
    def valid_party(self):
        if self.adults+self.seniors+self.children>50:
            raise ValueError('同行人数最多 50 人，成年人字段不含单列的老人和儿童')
        if any(age<0 or age>17 for age in self.child_ages):
            raise ValueError('儿童年龄应为 0–17 岁')
        if len(self.child_ages)>self.children:
            raise ValueError('儿童年龄数量不能超过儿童人数')
        return self


def signature(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:16]


def current_memory(state):
    return {'transport_request':state.get('transport_request',{}),'arrival_options':transport_memory(state.get('arrival_options',{})),'task_report':state.get('task_report',[]),'journey_options':transport_memory(state.get('journey_options',{})),'profile':state['profile'],'brief':state['trip_brief'],'active_day':state['active_day'],
            'stops':[{'id':pid,'name':state['place_archive'][pid]['name'],**state['stop_settings'].get(pid,{})} for pid in state['stop_ids'] if pid in state['place_archive'] and not __import__('backend.app.transport_context',fromlist=['administrative']).administrative(state['place_archive'][pid])],
            'meals':[{key:value for key,value in group.items() if not key.startswith('_')} for group in state['meal_suggestions']],'weather':state.get('weather',{}),
            'referenced_archives':state.get('archive_references',[]),'selected_ids':state.get('selected_ids',[]),'map_focus':state.get('nearby_recommendations',{}).get('anchor_id'),
            'load_acknowledgements':state.get('load_acknowledgements',{}),'pending_insertions':state.get('pending_insertions',[])}


def stop_activity(state,stop):
    from .transport_context import administrative
    if administrative(state.get('place_archive',{}).get(stop['place_id'],{})):return 'rest'
    kind=stop.get('kind') or state.get('stop_settings',{}).get(stop['place_id'],{}).get('kind','visit')
    if kind in ('lunch','dinner','breakfast','meal'):return 'meal'
    if kind in ('rest','custom','hotel','origin','end','station','airport'):return 'rest'
    category=state.get('place_archive',{}).get(stop['place_id'],{}).get('category','')
    if any(word in category for word in ('餐饮','餐厅','饮品','咖啡','茶馆','美食')):return 'meal'
    if '休息' in category:return 'rest'
    return 'visit'


def assess_day(state,day_plan,day):
    brief=state.get('trip_brief') or TripBrief().model_dump()
    stops,legs=day_plan['stops'],day_plan['legs']
    for stop in stops:
        stop['load_category']=stop_activity(state,stop)
        stop['counts_toward_load']=stop['load_category']=='visit'
    visit_count=sum(stop_activity(state,stop)=='visit' for stop in stops)
    visit_minutes=sum(stop['minutes'] for stop in stops if stop_activity(state,stop)=='visit')
    meal_minutes=sum(stop['minutes'] for stop in stops if stop_activity(state,stop)=='meal')
    rest_minutes=sum(stop['minutes'] for stop in stops if stop_activity(state,stop)=='rest')
    travel_minutes=sum(leg.get('duration_minutes') or 0 for leg in legs)
    buffers=sum(leg.get('buffer_minutes',10) for leg in legs)
    walking_minutes=sum(leg.get('duration_minutes') or 0 for leg in legs if leg.get('mode')=='walking')
    start=sum(int(v)*mult for v,mult in zip(state['profile']['start_time'].split(':'),(60,1)))
    end=sum(int(v)*mult for v,mult in zip(state['profile']['end_time'].split(':'),(60,1)))
    capacity=min(round(brief['max_daily_hours']*60),end-start)
    if brief['pace']=='休闲':
        capacity=min(capacity,360)
    sensitive=brief['seniors']>0 or brief['children']>0 or brief['accessibility']
    walking_cap=min(brief['walking_limit_minutes'],75 if sensitive else 120)
    active=visit_minutes+travel_minutes+buffers
    finish=sum(int(v)*mult for v,mult in zip(day_plan['finish_time'].split(':'),(60,1)))+day_plan.get('finish_day_offset',0)*1440
    ratio=max(active/max(capacity,1),walking_minutes/max(walking_cap,1),visit_count/(4 if brief['pace']=='休闲' or sensitive else 6))
    reasons=[]
    if active>capacity:
        reasons.append(f'活动与路程合计约 {active} 分钟，超过本次日负荷 {capacity} 分钟')
    if walking_minutes>walking_cap:
        reasons.append(f'步行约 {walking_minutes} 分钟，超过本次建议上限 {walking_cap} 分钟')
    if finish>end:
        reasons.append('预计结束晚于期望结束时间')
    if any(stop.get('transport_pending') for stop in stops):
        reasons.append('仍有交通耗时未知，负荷评价为暂估')
    time_conflict=bool(stops) and finish>end
    overloaded=ratio>1
    status='overloaded' if overloaded else 'nearly_full' if ratio>=.75 else 'comfortable' if stops else 'empty'
    fp=signature({'load_policy_version':3,'profile':state['profile'],'brief':brief,'day':day,'stops':stops,'legs':legs})
    acknowledged=state.get('load_acknowledgements',{}).get(str(day))==fp
    from .routing_advice import choose_move
    choice=choose_move(state,day_plan,day)
    last_visit=choice['id'] if choice else None
    target=day+1
    suggestion=None
    if overloaded and last_visit and target<=14:
        suggestion={'from_day':day,'to_day':target,'move_ids':[last_visit],'requires_extend':target>brief['days'],
                    'reasons':choice['reasons'],'text':f'建议将「{state["place_archive"][last_visit]["name"]}」移到第 {target} 天'+('，并将旅行增加一天' if target>brief['days'] else '')+'。理由：'+'；'.join(choice['reasons'])}
    label={'overloaded':'负荷偏高','nearly_full':'已接近排满','comfortable':'较从容','empty':'尚未安排'}[status]
    summary=f'第 {day} 天{label}：{visit_count} 个游览点，游览 {visit_minutes} 分钟，用餐 {meal_minutes} 分钟、休息 {rest_minutes} 分钟（不计活动负荷），交通约 {travel_minutes} 分钟，步行约 {walking_minutes} 分钟。'
    return {'status':status,'score':round(ratio*100),'active_minutes':active,'capacity_minutes':capacity,
            'walking_minutes':walking_minutes,'visit_count':visit_count,'visit_minutes':visit_minutes,'meal_minutes':meal_minutes,'rest_minutes':rest_minutes,'time_conflict':time_conflict,'load_policy_version':3,'summary':summary,'reasons':reasons,
            'needs_confirmation':overloaded and not acknowledged,'acknowledged':acknowledged,'fingerprint':fp,'suggestion':suggestion}


def committed_day_signature(state,day):
    """Only committed schedule inputs; provider timestamps and browsing are not changes."""
    settings=state.get('stop_settings',{})
    ids=[pid for pid in state.get('stop_ids',[]) if settings.get(pid,{}).get('day',1)==day]
    if not ids:return signature({'day':day,'ids':[]})
    fields={'minutes':None,'not_before':None,'kind':'visit','transport':None,'note':''}
    rows=[]
    for pid in ids:
        pref=settings.get(pid,{})
        journey=pref.get('journey') or {}
        rows.append({'id':pid,**{k:pref.get(k,v) for k,v in fields.items()},'journey':{k:journey.get(k) for k in ('mode','from_id','to_id','minutes','pending','date','departure_time','arrival_time','service_number','service_id')}})
    return signature({'day':day,'profile':{k:state.get('profile',{}).get(k) for k in ('date','start_time','end_time','transport')},'stops':rows})


def append_day_feedback(state,old_state=None):
    seen=state.setdefault('day_feedback_seen',{})
    for day in (state.get('plan') or {}).get('days',[]):
        assessment=day['assessment']
        changed=committed_day_signature(state,day['day'])!=committed_day_signature(old_state or {},day['day'])
        if not changed or assessment['status'] not in ('overloaded','nearly_full'):
            continue
        text=assessment['summary']
        if assessment['reasons']:
            text+='\n'+'；'.join(assessment['reasons'])+'。'
        if assessment['needs_confirmation']:
            text+='\n请确认是保留当天的较高负荷，还是接受换天建议。'
        if assessment.get('suggestion'):
            text+='\n'+assessment['suggestion']['text']+'。'
        state['messages'].append({'role':'assistant','engine':'日程评价','kind':'day_feedback','severity':assessment['status'],'schedule_signature':committed_day_signature(state,day['day']),'text':text,'day':day['day']})
        seen[str(day['day'])]=assessment['fingerprint']

def transport_memory(result):
 if not result:return {}
 # Keep actionable identifiers and current facts, without repeating raw offers / connection geometry.
 options=[]
 for o in result.get('options',[])[:16]:
  entry={k:o[k] for k in ('option_id','mode','label','available','pending','recommended','duration_range','total_duration_range','access_mode','error') if k in o}
  if o.get('selected_service'):entry['selected_service']={k:o['selected_service'].get(k) for k in ('id','service_number','date','departure_time','arrival_time','duration_minutes','price')}
  if o.get('chain_preview'):entry['chain']=[p['name'] for p in o['chain_preview']]
  entry['notes']=o.get('notes',[])[:4];options.append(entry)
 query=result.get('ticket_query',{})
 return {**{k:result[k] for k in ('origin_city','destination_city','date','scope','base_revision','brief_signature','message','focused_option_id','placement') if k in result},'options':options,'ticket_query':{k:query[k] for k in ('status','message','queried_at') if k in query}}
