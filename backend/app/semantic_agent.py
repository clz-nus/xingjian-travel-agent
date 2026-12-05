"""A compact agent extracts grounded goals; a compiler resolves time and expands tools."""
import copy,json
from datetime import date,timedelta
from typing import Literal
from pydantic import BaseModel,Field
from .transport_geography import city_name


class TimeMeaning(BaseModel):
 relation:Literal['trip_ordinal','today_offset','arrival_offset','previous_leg','calendar_date','trip_start','last_day','view_day','unspecified']='unspecified'
 value:int|None=None
 calendar_date:str=''
 segment_id:str=''
 period:Literal['unspecified','morning','noon','afternoon','evening']=Field(default='unspecified',description='规范化后的最早允许出发时段，禁止范围须取补集，例如不能早于中午则noon，不是morning')
 exact_clock:str=''
 clock_is_bound:bool=False
 source_quote:str=''
 date_changed:bool=Field(default=False,description='本轮是否提出新的日期参照或更正日期；仅更改时段/交通方式时false，沿用当前独立交通段的天')

class Goal(BaseModel):
 goal_id:str
 effect:Literal['request','preserve','prohibit','clarify']=Field(description='request才执行操作；保持不变/不要安排等是preserve或prohibit，不得生成新增或修改')
 action:Literal['web_research','places_compare','itinerary_revise','place_schedule','visit_recommend','visit_plan','place_choose','leg_compare','transport_compare','transport_apply','transport_update','node_move','node_update','node_remove','meal_search','meal_choose','free_node','profile_update','brief_update','view_day','focus','archive','export','reference','weather','evaluate','load','select_places','reorder','confirm','cancel','chat']
 description:str=''
 source_quote:str=''
 when:TimeMeaning=Field(default_factory=TimeMeaning)
 subject_ids:list[str]=Field(default_factory=list)
 subject_basis:Literal['none','named','references','focus','last_mentioned','position','segment']='none'
 target_days:list[int]=Field(default_factory=list,description='多日游玩或明确范围的实际行程天列表；不要把总天数当成单独第几天')
 scope:Literal['whole_trip','selected_days','unspecified']='unspecified'
 arguments:dict=Field(default_factory=dict)
 depends_on:list[str]=Field(default_factory=list)
 order_by_list:bool=True
 clarification:str=''

class Meaning(BaseModel):
 understanding:str
 goals:list[Goal]=Field(default_factory=list,max_length=16)
 assumptions:list[str]=Field(default_factory=list,max_length=8)
 clarification:str=''
 reply:str=''
 continues_pending:bool=Field(default=False,description='本轮使用了待回答问题/待办请求的上下文继续原任务时为true，包括仅补充日期、时间、地点或数量。')


def canonical_goal_ids(meaning):
 result=meaning.model_copy(deep=True);labels={}
 for index,goal in enumerate(result.goals):
  old=goal.goal_id;goal.goal_id='goal-'+str(index+1)
  goal.depends_on=[labels.get(item,item) for item in goal.depends_on]
  labels[old]=goal.goal_id
 return result


def date_number(value):
 digits='零一二三四五六七八九'
 if value<10:return digits[value]
 return (digits[value//10] if value>=20 else '')+'十'+(digits[value%10] if value%10 else '')


def day_reference(when,s,today):
 from .agent import DayReference
 from .agent_plan import PlanIssue
 relation=when.relation
 if relation=='trip_ordinal':
  if when.value is None:raise PlanIssue('行程序数天缺少序号。')
  return DayReference(kind='trip_day',day=when.value,source_text=when.source_quote)
 if relation=='today_offset':
  if when.value is None:raise PlanIssue('相对今天的时间缺少偏移。')
  return DayReference(kind='calendar_date',date=(date.fromisoformat(today)+timedelta(days=when.value)).isoformat(),source_text=when.source_quote)
 if relation=='arrival_offset':
  anchor=when.segment_id
  if anchor not in s.get('applied_arrivals',{}) and anchor not in s['stop_ids']:
   choices=[key for key,r in s.get('applied_arrivals',{}).items() if r.get('destination_city')==s['profile'].get('city')]
   if len(choices)==1:anchor=choices[0]
  return DayReference(kind='relative_to_arrival',offset=when.value or 0,anchor_id=anchor,source_text=when.source_quote)
 if relation=='calendar_date':
  date.fromisoformat(when.calendar_date)
  return DayReference(kind='calendar_date',date=when.calendar_date,source_text=when.source_quote)
 if relation=='trip_start':
  if not s['profile'].get('date'):raise PlanIssue('行程还未填写出发日期。')
  return DayReference(kind='trip_day',day=1,source_text='已填写的行程首日')
 if relation=='last_day':return DayReference(kind='last_day',source_text=when.source_quote)
 if relation=='view_day':return DayReference(kind='view_day',source_text=when.source_quote)
 if relation=='previous_leg':
  previous=s.get('transport_request') or {}
  if previous.get('day'):return DayReference(kind='trip_day',day=previous['day'],source_text=when.source_quote)
 return None


def bound_subjects(goal,s,references,text):
 from .agent_plan import PlanIssue
 ids=goal.subject_ids;a=goal.arguments;basis=goal.subject_basis
 if not ids:raise PlanIssue(goal.clarification or '你指的是哪个具体节点？请点选或说出名称。')
 if any(pid not in s['stop_ids'] for pid in ids):raise PlanIssue('需要修改的对象不在当前行程中。')
 if basis=='named':
  quote=goal.source_quote
  for pid in ids:
   p=s['place_archive'][pid];name=p['name'];alias=name.removeprefix(p.get('city','').removesuffix('市'))
   if not quote or quote not in text or not any(n and n in quote for n in (name,alias)):raise PlanIssue('没有该节点的点名依据，不能把模糊指代扩成整段行程。')
 elif basis=='references':
  if not set(ids)<=set(references):raise PlanIssue('对象不在本轮实际引用中。')
 elif basis=='focus':
  focus=s.get('nearby_recommendations',{}).get('anchor_id')
  if ids!=[focus]:raise PlanIssue('当前没有唯一匹配的选中地点。')
 elif basis=='last_mentioned':
  previous=s.get('conversation_state',{}).get('referents',[])
  if len(previous)!=1 or ids!=previous:raise PlanIssue('上轮没有唯一的所指节点，请问具体对象。')
 elif basis=='segment':
  record=s.get('applied_arrivals',{}).get(a.get('segment_id',''))
  if not record or not set(ids)<=set(record.get('managed_ids',[])):raise PlanIssue('所指交通段不存在或尚未应用，不应调整去程站点来代替返程查询。')
  aliases=['去程'] if (record.get('placement') or {}).get('purpose')=='outbound' else ['返程','回程']
  if not any(word in goal.source_quote for word in aliases):raise PlanIssue('没有明确整段交通的指代依据，请先问清楚。')
 elif basis=='position':
  day=a.get('reference_day');daily=[pid for pid in s['stop_ids'] if s['stop_settings'].get(pid,{}).get('day',1)==day]
  index=a.get('reference_index')
  if not isinstance(index,int) or index==0 or not daily:raise PlanIssue('序号引用不能唯一对应当前节点。')
  try:chosen=daily[index-1 if index>0 else index]
  except IndexError:raise PlanIssue('序号超出当前节点范围。') from None
  if [chosen]!=ids:raise PlanIssue('序号引用不能唯一对应当前节点。')
 else:raise PlanIssue(goal.clarification or '当前没有唯一所指对象，请说明哪个节点。')
 return ids


def explicit_clock(value,quote):
 if not value:return ''
 try:hour,minute=map(int,value.split(':'))
 except (ValueError,TypeError):return ''
 forms=[value,f'{hour}点',date_number(hour)+'点'] if minute==0 else [value,f'{hour}点半',date_number(hour)+'点半'] if minute==30 else [value]
 if 12<hour<24:
  local=hour-12
  period='下午' if hour<18 else '晚上'
  forms += [period+str(local)+'点',period+date_number(local)+'点'] if minute==0 else [period+str(local)+'点半',period+date_number(local)+'点半'] if minute==30 else []
 return value if any(form in quote for form in forms) else ''


def compile_meaning(meaning,s,text,references,today):
 from .agent import Decision,DecisionStep,StopUpdate,ProfilePatch,MealRequest,MealChoice,FreeNode
 from .agent_plan import resolve_day,PlanIssue
 d=Decision(understanding=meaning.understanding,goals=[g.description or g.action for g in meaning.goals],assumptions=meaning.assumptions,clarification=meaning.clarification,reply=meaning.reply)
 effective=copy.deepcopy(s);completed=set()
 for item in meaning.goals:
  if item.effect=='request' and item.action=='itinerary_revise':effective['trip_brief']['days']=item.arguments['total_days']
  if item.effect=='request' and item.action in ('profile_update','brief_update') and not item.clarification and not (item.action=='profile_update' and 'date' in (item.arguments.get('changes') or item.arguments) and item.when.relation=='trip_ordinal'):
   changes=item.arguments.get('changes') or item.arguments
   from .state import ProfilePatch as ProfileFields
   from .trip_brief import TripBrief
   allowed=ProfileFields.model_fields if item.action=='profile_update' else TripBrief.model_fields
   if set(changes)-set(allowed):raise PlanIssue('全局设置字段归属错误：'+str(sorted(set(changes)-set(allowed)))+'；profile只含城市/首日/起止时刻等，预算/步行/同行人/avoid应使用brief_update。')
   effective['profile' if item.action=='profile_update' else 'trip_brief'].update(changes)
   completed.add(item.goal_id)

 # An explicit outbound calendar date also supplies a missing trip start.
 # This follows the agent's typed goal; no date or intent is extracted from text.
 if not effective['profile'].get('date'):
  for item in meaning.goals:
   if item.effect=='request' and item.action in ('transport_compare','transport_update') and item.arguments.get('purpose')=='outbound' and item.when.relation=='calendar_date':
    proof=item.when.model_copy(update={'source_quote':text})
    day_reference(proof,effective,today)
    effective['profile']['date']=item.when.calendar_date;d.profile_patch.date=item.when.calendar_date;d.change_evidence['profile.date']=text
    break

 last_goal=''
 resolved_refs=[]
 for goal in meaning.goals:
  if goal.effect in ('preserve','prohibit'):continue
  if goal.effect=='clarify':
   d.clarification=goal.clarification or goal.description or '请确认要修改的具体内容。';continue
  if goal.clarification:
   d.clarification=' '.join(x for x in (d.clarification,goal.clarification) if x);continue
  if goal.when.source_quote and goal.when.source_quote not in text:goal.when.source_quote=goal.source_quote if goal.source_quote in text else text
  if not goal.when.source_quote:goal.when.source_quote=goal.source_quote
  a=copy.deepcopy(goal.arguments);previous=s.get('transport_request') or {}
  transport_goal=goal.action in ('transport_compare','transport_apply','transport_update')
  inherit_date=transport_goal and previous.get('purpose')=='return' and not goal.when.date_changed and goal.when.relation in ('previous_leg','unspecified','calendar_date','trip_ordinal')
  if inherit_date:
   from .agent import DayReference
   ref=DayReference(kind='trip_day',day=previous['day'])
  else:
   try:ref=None if goal.action in ('profile_update','brief_update') else day_reference(goal.when.model_copy(update={'source_quote':goal.source_quote or goal.when.source_quote}),effective,today)
   except PlanIssue:
    # A following clause may refer to the already grounded date of the
    # preceding goal without repeating the ordinal in its own quote.
    inherited=next((item for item in reversed(resolved_refs) if goal.when.relation=='trip_ordinal' and resolve_day(item,effective)==goal.when.value),None)
    if not inherited:
     # Validate the model's typed ordinal against the full original turn,
     # including a date stated in a preceding clause. No intent is inferred.
     if goal.when.relation=='trip_ordinal':ref=day_reference(goal.when.model_copy(update={'source_quote':text}),effective,today)
     else:raise
    else:ref=inherited.model_copy(deep=True)
  day=resolve_day(ref,effective) if ref else None
  scoped=goal.target_days or ([day] if day else list(range(1,effective['trip_brief']['days']+1)) if goal.scope=='whole_trip' else [])
  if day and scoped!=[day]:raise PlanIssue('单日语义与目标日期列表冲突，请区分总天数和单个序数天。')
  if ref:resolved_refs.append(ref)
  meta={'task_id':goal.goal_id,'depends_on':list(goal.depends_on) or ([last_goal] if last_goal and goal.order_by_list else []),'target_days':scoped,'day_reference':ref}
  action='transport_compare' if goal.action=='transport_update' else goal.action
  if action=='transport_apply' and not (a.get('option_id') or isinstance(a.get('option_number'),int) and a['option_number']>0):
   previous=s.get('transport_request') or {}
   if ref or goal.when.period!='unspecified' or goal.when.exact_clock:
    action='transport_compare';a={**{k:previous[k] for k in ('origin_city','destination_city','purpose','modes') if k in previous},**a}
    d.assumptions.append('修改日期或时段需要先重新查询匹配方案，待选定后应用。')
   else:
    d.clarification='请确认要应用的具体交通方案编号。';continue
  clock=(goal.when.exact_clock if goal.when.clock_is_bound else explicit_clock(goal.when.exact_clock or a.get('not_before',''),goal.source_quote)) or {'morning':'09:00','noon':'12:00','afternoon':'14:00','evening':'18:00'}.get(goal.when.period,'')
  if clock and not goal.when.exact_clock:d.assumptions.append('该时段暂按 '+clock+' 后查询，可继续调整。')
  if action=='web_research':
   from .travel_research import ResearchRequest
   request=ResearchRequest.model_validate({**a,'day':day or s['active_day']})
   if any(pid not in s['stop_ids'] for pid in request.anchor_ids):raise PlanIssue('网页知识周边查询中心应来自已选行程节点。')
   d.tasks.append(DecisionStep(**meta,intent='chat',web_research=request.model_dump()))
  elif action=='places_compare':
   if len(set(goal.subject_ids))<2 or any(pid not in s['place_archive'] for pid in goal.subject_ids):raise PlanIssue('请指定至少两个已知地点进行对比。')
   d.tasks.append(DecisionStep(**meta,intent='update',place_comparison={**a,'place_ids':goal.subject_ids,'day':day or s['active_day']}))
  elif action=='itinerary_revise':
   d.brief_patch['days']=a['total_days'];d.change_evidence['brief.days']=goal.source_quote
   d.tasks.append(DecisionStep(**meta,intent='update',itinerary_revision=a))
   effective['trip_brief']['days']=a['total_days']
  elif action=='place_schedule':
   if not day:raise PlanIssue('指定地点需要明确所属天。')
   d.tasks.append(DecisionStep(**meta,intent='update',named_place={**a,'day':day,'not_before':clock}))
  elif action in ('visit_plan','visit_recommend'):
   if not scoped:raise PlanIssue('游玩任务缺少目标天，请给日期参照、多日target_days或明确scope=whole_trip。')
   search_id=goal.goal_id+'-search'
   d.tasks.append(DecisionStep(**{**meta,'task_id':search_id},intent='search',city=a.get('city') or s['profile']['city'],query=a.get('query') or '景点',search_scope=a.get('search_scope') or 'city',search_queries=a.get('queries',[]),recommendation_only=True))
   d.tasks.append(DecisionStep(**{**meta,'depends_on':[search_id,*meta['depends_on']]},intent='plan',city=a.get('city') or s['profile']['city'],use_search_results=True,planning_goal=goal.description or goal.source_quote,planning_start=clock,recommendation_only=True))
  elif action=='transport_compare':
   purpose=a.get('purpose',previous.get('purpose','return'))
   # Unchanged directions are referenced from the current leg, not copied
   # from an old outbound candidate or guessed by the planner.
   if previous.get('purpose')=='return' and not any(city and city in goal.source_quote for city in (a.get('origin_city'),a.get('destination_city'))):
    a={**a,**{k:previous[k] for k in ('origin_city','destination_city','purpose') if k in previous}};purpose='return'
   if purpose=='return':
    for key,fallback in [('origin_city',s['profile'].get('city','')),('destination_city',s['profile'].get('origin_city',''))]:
     if not a.get(key) or a[key]!=fallback and a[key] not in goal.source_quote:a[key]=fallback

   if not ref and previous.get('purpose')==purpose and previous.get('day'):
    from .agent import DayReference
    ref=DayReference(kind='trip_day',day=previous['day']);day=previous['day'];meta.update(day_reference=ref,target_days=[day])
   route={k:a[k] for k in ('origin_city','destination_city','purpose','modes') if k in a}
   route['purpose']=purpose
   if ref:route['day_reference']=ref.model_dump()
   if clock:route['not_before']=clock
   route['position']='after' if purpose!='outbound' else 'start'
   d.tasks.append(DecisionStep(**meta,intent='transport',arrival_advice=True,transport_request=route))
  elif action=='place_choose':
   pid=a['place_id']
   if pid not in s['place_archive']:raise PlanIssue('所选地点不在当前推荐或已有地点中。')
   d.tasks.append(DecisionStep(**meta,intent='update',choose_place={**a,'day':day or a.get('day') or s['active_day']}))
  elif action=='leg_compare':
   pair=goal.subject_ids
   d.tasks.append(DecisionStep(**meta,intent='transport',journey_action={'action':'compare','from_id':a.get('from_id') or (pair[0] if pair else ''),'to_id':a.get('to_id') or (pair[1] if len(pair)>1 else '')}))
  elif action=='transport_apply':d.tasks.append(DecisionStep(**meta,intent='transport',journey_action={**a,'action':'select'}))
  elif action in ('node_move','node_update','node_remove'):
   try:ids=bound_subjects(goal,s,references,text)
   except PlanIssue as exc:d.clarification=' '.join(x for x in (d.clarification,str(exc)) if x);continue
   if action=='node_remove':
    d.tasks.append(DecisionStep(**meta,intent='plan',selected_place_ids=[pid for pid in s['stop_ids'] if pid not in ids],order_authorized=True))
   elif action=='node_move':
    if a.get('day') and day and a['day']!=day:raise PlanIssue('移动目标天与timing冲突，请把timing设为目标天，原日期只用于定位节点。')
    if len(ids)!=1 and not a.get('whole_transport'):raise PlanIssue('多节点移动需给各自位置或指定整段交通。')
    d.tasks.append(DecisionStep(**meta,intent='update',move_request={**a,'place_id':ids[0],'day':day or a.get('day')}))
   else:
    updates=[]
    for pid in ids:
     fields={k:a[k] for k in ('minutes','not_before','kind','note','transport') if k in a}
     if day:fields['day']=day
     if clock:fields['not_before']=clock
     if 'minutes' in fields:d.change_evidence['stop.'+pid+'.minutes']=goal.source_quote
     updates.append(StopUpdate(place_id=pid,**fields))
    d.tasks.append(DecisionStep(**meta,intent='update',stop_updates=updates))
  elif action=='meal_search':
   fields={k:a[k] for k in ('kind','query','anchor_id','radius_m','anchor_policy','comparison','city','search_scope') if k in a}
   if 'kind' not in fields:raise PlanIssue('用餐推荐需明确午餐还是晚餐。')
   if day:fields['day']=day
   if clock:fields['time']=clock
   d.tasks.append(DecisionStep(**meta,intent='update',meal_requests=[MealRequest(**fields)]))
  elif action=='meal_choose':d.tasks.append(DecisionStep(**meta,intent='update',meal_choices=[MealChoice(day=day,**a)]))
  elif action=='free_node':
   if day:a['day']=day
   d.tasks.append(DecisionStep(**meta,intent='update',free_nodes=[FreeNode(**a)]))
  elif action in ('profile_update','brief_update'):
   if action=='profile_update' and 'date' in (a.get('changes') or a) and goal.when.relation=='trip_ordinal':
    d.clarification='你是要移动哪个具体节点到目标天，还是要推迟整个行程的出发日期？请点选或说出对象。'
    d.understanding='需要确认移动对象与日期范围。';d.goals=['确认具体移动对象和日期范围'];d.reply='';d.assumptions=[];continue
   changes=a.get('changes') or a
   for key in changes:d.change_evidence[('profile.' if action=='profile_update' else 'brief.')+key]=goal.source_quote
   if action=='profile_update':d.profile_patch=ProfilePatch(**{**d.profile_patch.model_dump(exclude_none=True),**changes})
   else:d.brief_patch.update(changes)
  else:
   fields={};intent='update'
   if action=='view_day':fields['active_day']=day or a.get('day')
   elif action=='focus':fields['focus_place_id']=(goal.subject_ids or [a.get('place_id','')])[0]
   elif action=='archive':intent='archive';fields['archive_title']=a.get('title','')
   elif action=='export':intent='export';fields['export_format']=a.get('format','markdown')
   elif action=='reference':intent='reference';fields['archive_id']=a.get('archive_id','')
   elif action=='weather':fields['refresh_weather']=True
   elif action=='evaluate':fields.update(complete_day=True,load_day=day)
   elif action=='load':fields.update(load_action=a.get('action',''),load_day=day)
   elif action=='select_places':fields['selection_changes']=[{'place_id':pid,'selected':a.get('selected',True)} for pid in goal.subject_ids]
   elif action=='reorder':intent='plan';fields['selected_place_ids']=a.get('place_ids');fields['order_authorized']=a.get('order_authorized',False)
   elif action in ('confirm','cancel','chat'):intent=action;fields['reply']=goal.description
   d.tasks.append(DecisionStep(**meta,intent=intent,**fields))
  if d.tasks:last_goal=d.tasks[-1].task_id
 for task in d.tasks:task.depends_on=[gid for gid in task.depends_on if gid not in completed]
 d.assumptions=list(dict.fromkeys(d.assumptions))
 return d
