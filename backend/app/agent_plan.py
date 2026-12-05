"""Agent-owned semantic plans. Code resolves typed dates and validates real IDs only."""
import asyncio,copy,json,uuid
from datetime import date,timedelta,datetime,timezone
import httpx
from .config import setting,model_base
from .transport_geography import city_name


class PlanIssue(ValueError):pass

def reasoning_enabled():return setting('LLM_INTENT_PASS','false').lower()=='true'


def resolve_day(reference,s):
 ref=reference.model_dump() if hasattr(reference,'model_dump') else reference
 if not ref:return None
 kind=ref['kind'];start=s['profile'].get('date','')
 if kind=='trip_day':day=ref.get('day')
 elif kind=='calendar_date':
  if not start:raise PlanIssue('需要本次行程开始日期才能把指定日期映射到行程天。')
  day=(date.fromisoformat(ref['date'])-date.fromisoformat(start)).days+1
 elif kind=='last_day':day=s['trip_brief']['days']
 elif kind=='view_day':day=s['active_day']
 elif kind=='relative_to_day':
  if ref.get('day') is None:raise PlanIssue('相对日期缺少参照天，请确认相对于哪一天。')
  day=ref['day']+ref.get('offset',0)
 else:
  anchor=ref.get('anchor_id');record=s.get('applied_arrivals',{}).get(anchor)
  if record:
   ids=record.get('managed_ids',[])
   actual=[p for p in (s.get('plan') or {}).get('stops',[]) if p['place_id'] in ids]
   day=max([record['day'],*[p.get('day',record['day'])+p.get('departure_day_offset',0) for p in actual]])
  elif anchor in s['stop_ids']:
   stop=next((p for p in (s.get('plan') or {}).get('stops',[]) if p['place_id']==anchor),{})
   day=s['stop_settings'][anchor].get('day',1)+stop.get('arrival_day_offset',0)
  else:raise PlanIssue('相对到达日缺少可核实的交通段或节点参照，请确认具体到达哪一段。')
  day+=ref.get('offset',0)
 if not isinstance(day,int) or isinstance(day,bool) or not 1<=day<=14:raise PlanIssue('目标天必须落在本次行程第1至14天，不能默认为第一天。')
 return day


def valid_clock(value):
 if not value:return ''
 datetime.strptime(value,'%H:%M')
 if len(value)!=5:raise PlanIssue('时间必须为HH:mm格式。')
 return value


def resolved_route(raw,s,day_reference=None,target_days=None):
 r=copy.deepcopy(raw);previous=s.get('transport_request') or {}
 purpose=r.get('purpose') or 'transfer'
 if purpose not in ('outbound','return','transfer'):raise PlanIssue('交通段purpose必须为outbound、return或transfer。')
 r['purpose']=purpose
 if r.get('modes') and (not isinstance(r['modes'],list) or any(m not in ('rail','flight','driving','walking','transit') for m in r['modes'])):raise PlanIssue('交通方式不在可查询的支持范围内。')
 for field in ('origin_city','destination_city'):r[field]=city_name(r.get(field,''))
 if purpose=='return':
  r['origin_city']=r['origin_city'] or s['profile'].get('city','')
  r['destination_city']=r['destination_city'] or s['profile'].get('origin_city','')
 if not r['origin_city'] or not r['destination_city']:raise PlanIssue('这段交通需要明确出发地和目的地；不能直接复用旧去程。')
 if r['origin_city']==r['destination_city']:raise PlanIssue('同城移动应比较相邻地点交通，不能作为城际返程查询。')
 same=all(r[k]==previous.get(k) for k in ('purpose','origin_city','destination_city'))
 ref=r.pop('day_reference',None) or (day_reference.model_dump() if day_reference else None)
 day=resolve_day(ref,s) if ref else r.get('day')
 if day is None and r.get('date'):day=resolve_day({'kind':'calendar_date','date':r['date']},s)
 if day is None and target_days and len(target_days)==1:day=target_days[0]
 if day is None and same:day=previous.get('day')
 if not isinstance(day,int) or isinstance(day,bool) or not 1<=day<=14:raise PlanIssue('交通缺少明确所属天。请由agent根据整句与上下文解析，确实不明时向用户确认，不能默认为第1天。')
 computed=(date.fromisoformat(s['profile']['date'])+timedelta(days=day-1)).isoformat() if s['profile'].get('date') else ''
 if r.get('date') and computed and r['date']!=computed and r.get('date_kind')!='derived':raise PlanIssue('交通的行程天与查询日期冲突，请重算而非修改行程首日。')
 r.update(day=day,day_explicit=True,date=computed,date_kind='calendar' if (ref or {}).get('kind')=='calendar_date' else 'derived',id=previous.get('id') if same else str(uuid.uuid4()))
 r['not_before']=valid_clock(r.get('not_before',previous.get('not_before','') if same else ''))
 r['position']=r.get('position') or ('after' if purpose!='outbound' else 'start')
 if r['position'] not in ('start','after','before'):raise PlanIssue('交通放置方式不正确。')
 anchor=r.get('anchor_id') or ''
 if anchor and anchor not in s['stop_ids']:raise PlanIssue('交通参照节点不在当前行程。')
 if anchor and s['stop_settings'].get(anchor,{}).get('day',1)!=day:raise PlanIssue('交通参照节点与目标天不一致，请用目标天的真实节点或不固定搜索中心。')
 r['anchor_id']=anchor;r['explicit_anchor']=bool(anchor)
 if ref:r['day_reference']=ref
 r['temporal_source']=(ref or {}).get('source_text','')
 r['reason']='按agent解析的独立交通段与日期查询'
 return r


def normalize_plan(d,s,text):
 from .agent import DecisionStep,ProfilePatch
 from .trip_brief import TripBrief
 archive=s['place_archive'];steps=list(d.tasks)
 action_fields=('web_research','move_request','journey_action','stop_updates','free_nodes','meal_requests','meal_choices','selection_changes','focus_place_id','load_action','refresh_weather','complete_day')
 has_root=any(getattr(d,k) for k in action_fields) or d.selected_place_ids is not None
 if has_root:
  root=DecisionStep.model_validate(d.model_dump(exclude_unset=True,exclude={'tasks','understanding','goals','clarification','assumptions','profile_patch','brief_patch'}))
  root.intent='plan' if d.selected_place_ids is not None else 'update'
  root.task_id=root.task_id or 'root-actions'
  steps.insert(0,root)
  for key in action_fields:
   value=getattr(d,key)
   setattr(d,key,[] if isinstance(value,list) else {} if isinstance(value,dict) else False if isinstance(value,bool) else '')
  d.selected_place_ids=None

 if not steps and (d.arrival_advice or d.transport_request or d.intent in ('search','nearby','plan','transport','export','archive','reference')):
  steps=[DecisionStep.model_validate(d.model_dump(exclude={'tasks','understanding','goals','clarification','assumptions','profile_patch','brief_patch','stop_updates','free_nodes','selection_changes'}))]
 # Merge only typed patches, without calling any text/rule interpreter.
 evidence=dict(d.change_evidence)
 for t in [d,*steps]:
  for patch in (t.profile_patch.model_dump(exclude_none=True),t.brief_patch):
   nested=patch.get('change_evidence')
   if isinstance(nested,dict):evidence.update(nested)
 for t in steps:
  evidence.update(t.change_evidence)
  d.profile_patch=ProfilePatch(**{**d.profile_patch.model_dump(exclude_none=True),**t.profile_patch.model_dump(exclude_none=True)})
  d.brief_patch.update(t.brief_patch);t.profile_patch=ProfilePatch();t.brief_patch={}
 for section,patch,current in [('profile',d.profile_patch.model_dump(exclude_none=True),s['profile']),('brief',d.brief_patch,s['trip_brief'])]:
  for key,value in list(patch.items()):
   if value==current.get(key):patch.pop(key);continue
   quote=evidence.get(section+'.'+key,'')
   if section=='brief' and key=='days' and (not quote or quote not in text) and isinstance(value,int) and value>=current.get(key,1):
    patch.pop(key);continue
   if not quote or quote not in text:raise PlanIssue(section+'.'+key+' 缺少本轮用户修改依据；不要复制默认值或把交通段日期写入全局。')
  if section=='profile':d.profile_patch=ProfilePatch(**patch)
  else:d.brief_patch=patch
 effective={**s,'profile':{**s['profile'],**d.profile_patch.model_dump(exclude_none=True)},'trip_brief':{**s['trip_brief'],**d.brief_patch}}
 if d.day_reference:
  day=resolve_day(d.day_reference,effective)
  if not d.target_days:d.target_days=[day]
 required=[s['trip_brief']['days'],*d.target_days]
 if d.brief_patch:TripBrief.model_validate({**s['trip_brief'],**d.brief_patch})
 for index,t in enumerate(steps):
  if not t.task_id:t.task_id='task-'+str(index+1)
  if t.day_reference:
   day=resolve_day(t.day_reference,effective)
   if t.target_days and t.target_days!=[day]:raise PlanIssue('任务的target_days与day_reference冲突。')
   t.target_days=[day]
  if not t.target_days:t.target_days=list(d.target_days)
  if any(not isinstance(n,int) or isinstance(n,bool) or not 1<=n<=14 for n in t.target_days):raise PlanIssue('任务的目标天超出范围。')
  required+=t.target_days
  if t.arrival_advice or t.transport_request:
   raw=t.transport_request or d.transport_request
   if not raw:
    raw=copy.deepcopy(s.get('transport_request') or {})
   if not raw:raise PlanIssue('交通查询任务缺少独立交通段，请解析方向和日期。')
   t.transport_request=resolved_route(raw,effective,t.day_reference or d.day_reference,t.target_days)
   for edit in steps:
    target=edit.itinerary_revision.get('return_day')
    if target and t.transport_request.get('purpose')=='return' and t.transport_request['day']!=target:raise PlanIssue('返程查询日期与本轮行程结构修改冲突；必须按新的返程天重新编排。')
   t.arrival_advice=True;t.intent='transport';required.append(t.transport_request['day'])
  for update in t.stop_updates+d.stop_updates:
   if update.place_id not in archive:raise PlanIssue('节点修改引用了未知ID，不能根据名称编造ID。')
   if update.day:required.append(update.day)
   old=s['stop_settings'].get(update.place_id,{})
   if 'minutes' in update.model_fields_set and update.minutes!=old.get('minutes'):
    quote=evidence.get('stop.'+update.place_id+'.minutes','')
    if old.get('source')=='用户设置' and (not quote or quote not in text):
     update.minutes=old.get('minutes');update.source=old.get('source','用户设置')
   if len(t.target_days)==1 and 'day' not in update.model_fields_set:update.day=t.target_days[0]
  for item in t.free_nodes+d.free_nodes:
   if len(t.target_days)==1 and 'day' not in item.model_fields_set:item.day=t.target_days[0]
   required.append(item.day)
  for meal in t.meal_requests+t.meal_choices:
   if meal.day is None and len(t.target_days)==1:meal.day=t.target_days[0]
   if meal.day:required.append(meal.day)
   pid=getattr(meal,'place_id','') or getattr(meal,'anchor_id','')
   if pid and pid not in archive:raise PlanIssue('餐饮任务引用了未知地点。')
  if t.selected_place_ids is not None and any(pid not in archive for pid in t.selected_place_ids):raise PlanIssue('计划包含未知地点ID；新检索结果应交给后续plan任务选择。')
  if t.focus_place_id and t.focus_place_id not in archive:raise PlanIssue('聚焦地点不在当前可用地点中。')
  if t.journey_action.get('action')=='compare' and any(t.journey_action.get(key) not in archive for key in ('from_id','to_id')):raise PlanIssue('路段比较缺少两个真实地点ID，需要明确节点后再查。')
  if t.journey_action.get('action') in ('apply','select'):
   from .transport_choices import catalog
   choices=(catalog(s) or {}).get('options',[]);action=t.journey_action
   if not action.get('option_id') and isinstance(action.get('option_number'),int):
    number=action['option_number']
    if not 1<=number<=len(choices):raise PlanIssue('选择编号超出当前候选范围。')
    action['option_id']=choices[number-1]['option_id']
   if not any(o['option_id']==action.get('option_id') for o in choices):raise PlanIssue('所选交通不在当前有效候选中，请重新比较。')
  if t.itinerary_revision:
   a=t.itinerary_revision
   if not isinstance(a.get('total_days'),int) or not 1<=a['total_days']<=14:raise PlanIssue('需要有效的总天数。')
   if any(not isinstance(n,int) or not 1<=n<=a['total_days'] for n in a.get('replace_days',[])):raise PlanIssue('替换的天超出新行程。')
   if a.get('return_day') and not 1<=a['return_day']<=a['total_days']:raise PlanIssue('返程天超出新行程。')
   required.append(a['total_days'])
  if t.web_research:
   from .travel_research import ResearchRequest
   request=ResearchRequest.model_validate(t.web_research)
   if request.day>effective['trip_brief']['days']:raise PlanIssue('知识查询关联日期超出行程范围，不应为介绍问题自动扩天。')
   if any(pid not in s['stop_ids'] for pid in request.anchor_ids):raise PlanIssue('周边知识查询中心必须来自当前行程节点。')
   t.web_research=request.model_dump()
  if t.named_place:required.append(t.named_place['day'])
  if t.move_request:
   m=t.move_request
   if m.get('place_id') not in s['stop_ids']:raise PlanIssue('移动节点缺少明确的当前对象。')
   required.append(m.get('day',0))
 if sum(bool(t.web_research) for t in steps)>2:raise PlanIssue('一次最多查询两个网页主题，请合并相关问题。')
 ordered=[];remaining=list(steps);ids={t.task_id for t in steps}
 if len(ids)!=len(steps):raise PlanIssue('任务ID重复。')
 while remaining:
  ready=[t for t in remaining if set(t.depends_on)<={x.task_id for x in ordered}]
  if not ready:raise PlanIssue('任务依赖循环或引用不存在的任务：'+str([(t.task_id,t.intent,t.depends_on) for t in remaining]))
  def priority(task):
   if task.intent in ('search','nearby'):return 1
   if task.recommendation_only or task.meal_requests or task.place_comparison or task.web_research:return 2
   if task.arrival_advice or task.journey_action.get('action')=='compare':return 3
   return 0
  t=min(ready,key=priority)
  ordered.append(t);remaining.remove(t)
 seen_search=False
 for task in ordered:
  if task.intent in ('search','nearby'):seen_search=True
  if task.intent=='plan' and task.use_search_results and not seen_search:
   raise PlanIssue('schedule_visits '+task.task_id+' 缺少先前search_places的真实候选；请先检索POI，再把该排程depends_on指向检索任务。交通查询直接compare_intercity，不能用地点搜索代替。')
 extension=max(required)
 if not 1<=extension<=14:raise PlanIssue('目标日期超出本原型支持的14天行程。')
 if extension>max(s['trip_brief']['days'],d.brief_patch.get('days',0)):
  d.brief_patch['days']=extension
  d.assumptions.append('按本轮目标增加到第 '+str(extension)+' 天，行程首日保留。')
 d.tasks=ordered
 routes=[t.transport_request for t in ordered if t.arrival_advice]
 if routes:d.transport_request=routes[-1]
 return d



async def understand_plan(state):
 from . import agent
 from .conversation_context import model_context,dialogue_context
 from .semantic_agent import Meaning,compile_meaning,canonical_goal_ids
 from .native_agent import SYSTEM,TOOLS,decode,review_date_scope
 from .transport_choices import catalog
 from .trip_brief import transport_memory
 s=state['session']
 context={**model_context(s,state['text']),'profile':{k:v for k,v in s['profile'].items() if k!='transport'},'preferences':s['trip_brief'],'dialogue':dialogue_context(s),'current_transport':s.get('transport_request',{}),'visible_transport_choices':transport_memory(catalog(s) or {}),'places':[{k:p.get(k) for k in ('id','name','category','city','location')} for p in {p['id']:p for p in [*s['places'],*[s['place_archive'][pid] for pid in state.get('refs',[]) if pid in s['place_archive']]]}.values()],'references':state.get('refs',[]),'visit_recommendations':s.get('visit_recommendations',[]),'meal_result_ids':s.get('meal_result_ids'),'place_comparison':s.get('place_comparison'),'meal_suggestions':s.get('meal_suggestions',[]),'available_archives':state.get('available_archives',[]),'text':state['text']}
 # One authoritative settings object; verbose old replies and duplicated memory
 # must not drown out the current brief or the question being answered.
 context.pop('last_semantic_turn',None)
 facts=json.dumps({k:v for k,v in context.items() if k!='text'},ensure_ascii=False)
 messages=[{'role':'system','content':SYSTEM},{'role':'developer','content':facts}]
 pending_thread=context['dialogue']['pending']
 if pending_thread.get('pending_request'):
  messages.extend([{'role':'user','content':pending_thread['pending_request']},{'role':'assistant','content':pending_thread.get('pending_question','')}])
 turn_text=(pending_thread['pending_request']+'\n本轮回复：'+state['text']) if pending_thread.get('pending_request') else state['text']
 messages.append({'role':'user','content':turn_text})
 diagnostic='';pending_question=''
 # First reason about this conversational turn without a tool/JSON protocol.
 # This brief preserves negation and compound constraints for the tool planner.
 if agent.model_key() and reasoning_enabled():
  try:
   async with agent.httpx.AsyncClient(timeout=15) as client:
    r=await client.post(model_base().rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+agent.model_key()},json={'model':setting('LLM_MODEL','gpt-4.1-mini'),'temperature':0,'max_tokens':550,'messages':[{'role':'system','content':'先为旅行执行agent写一份简短工作便笺，不要回答用户。逐项说明本轮要做的事、保留的安排、原文时间/否定/更正、要沿用的已填信息，以及偏好怎样影响决策；不要计算日历日期，不虚构事实，不擅自把默认地图交通当成偏好。用户只先比较交通时不额外排游玩；明确委托游玩与交通则都要覆盖。无需套用固定格式，最多180字。'},{'role':'developer','content':facts},{'role':'user','content':state['text']}]})
    r.raise_for_status();brief=r.json()['choices'][0]['message']['content']
   messages.insert(2,{'role':'developer','content':'本轮工作便笺（仅供参考，原始用户消息优先）：'+brief})
   if state.get('diagnostic_sink') is not None:state['diagnostic_sink'].append({'intent_brief':brief})
  except (httpx.HTTPError,ValueError,KeyError,TypeError):pass
 for attempt in range(2):
  try:
   async with agent.httpx.AsyncClient(timeout=30) as client:
    response=await client.post(model_base().rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+agent.model_key()},json={'model':setting('LLM_MODEL','gpt-4.1-mini'),'messages':messages,'tools':TOOLS,'tool_choice':'auto','temperature':0,'max_tokens':min(int(setting('LLM_MAX_OUTPUT_TOKENS','2400')),3200)})
    response.raise_for_status();message=response.json()['choices'][0]['message'];content=message.get('content') or '';calls=message.get('tool_calls') or []
   # Check coverage of compound drafts before any of their tools execute.
   tool_names={call.get('function',{}).get('name') for call in calls}
   review_needed=len(tool_names-{'ask_user'})>1 or bool(tool_names & {'plan_visits','food','update_transport','revise_itinerary','edit_nodes'}) and (len(calls)>1 or len(turn_text)>=42)
   for call in calls:
    if call.get('function',{}).get('name')=='compare_transport':
     args=json.loads(call['function'].get('arguments') or '{}')
     if args.get('purpose')=='return' and args.get('timing',{}).get('period')=='unspecified':review_needed=True
   if attempt==0 and review_needed:
    async with agent.httpx.AsyncClient(timeout=15) as client:
     checked=await client.post(model_base().rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+agent.model_key()},json={'model':setting('LLM_MODEL','gpt-4.1-mini'),'messages':[{'role':'system','content':SYSTEM+'\n你现在校对尚未执行的工具草案。独立阅读用户原话，逐项核对是否遗漏并列动作、地点、日期或限制。先找出最终有效的要求，尤其是“不对”“还是”“改为”后的更正。撤回的第三天不能触发扩天。如果最后只比较第二天返程高铁，应只生成对应日期、时段和rail方式的交通查询，去掉无依据的扩天和更改去程。区分已确定的修改与待选推荐，每个日期和城市保留自己的任务。新的明确要求优先于旧交通段。日序是从1开始的序号，不能当作天数偏移。已有设置不用重复询问。还须逐项核对保留/照旧/不查/不找/不应用等限制：保留的天绝不放入replace_days，单纯新增空天不必replace；移动的timing是目标天不是节点原天。只介绍知识则search_web.nearby=false。需要修正时返回完整工具调用集合；已完整准确则只回复已覆盖。'},*messages[1:-1],{'role':'developer','content':'尚未执行的草案：'+json.dumps(calls,ensure_ascii=False)},{'role':'user','content':turn_text}],'tools':TOOLS,'tool_choice':'auto','temperature':0,'max_tokens':1600})
     checked.raise_for_status();review=checked.json()['choices'][0]['message'];revised=review.get('tool_calls') or []
     if revised:calls=revised;content=review.get('content') or ''
     if state.get('diagnostic_sink') is not None:state['diagnostic_sink'].append({'coverage_review':review})
   pending=context['dialogue']['pending'];source_text=(pending.get('pending_request','')+'\n'+state['text']) if pending else state['text']
   if calls:
    if state.get('diagnostic_sink') is not None:state['diagnostic_sink'].append({'model':response.json().get('model'),'tool_calls':calls})
    from .recommendation_scope import review_activity_scope
    calls=await review_activity_scope(calls,s,source_text)
    from .selection_consent import review_selection
    await review_selection(calls,s,state['text'],context['dialogue'])
    from .revision_consent import review_replacement_scope
    await review_replacement_scope(calls,s,source_text)
    meaning=decode(calls,s,source_text,state.get('refs',[]))
    await review_date_scope(meaning,s,state['text'],context['dialogue']['pending'])
    d=compile_meaning(meaning,s,source_text,state.get('refs',[]),context['temporal_context']['today'])
   else:
    try:raw=json.loads(content)
    except ValueError:raw={'understanding':'对话回复。','reply':content,'goals':[]}
    if state.get('diagnostic_sink') is not None:state['diagnostic_sink'].append(raw)
    if raw.get('goals') and all(isinstance(g,dict) and 'action' in g for g in raw['goals']):
     meaning=canonical_goal_ids(Meaning.model_validate(raw));d=compile_meaning(meaning,s,source_text,state.get('refs',[]),context['temporal_context']['today'])
    elif raw.get('goals')==[] or raw.get('clarification') and not raw.get('tasks'):
     meaning=Meaning.model_validate(raw);d=compile_meaning(meaning,s,state['text'],state.get('refs',[]),context['temporal_context']['today'])
    elif not raw.get('tasks') and not any(raw.get(k) for k in ('profile_patch','brief_patch','stop_updates','move_request','journey_action','transport_request','free_nodes','selected_place_ids')):
     meaning=Meaning(understanding=raw.get('understanding') or raw.get('reply') or '需要进一步确认。',reply=raw.get('reply',''),clarification=raw.get('clarification',''))
     d=compile_meaning(meaning,s,state['text'],state.get('refs',[]),context['temporal_context']['today'])
    else:raise PlanIssue('没有形成有效工具调用，不能直接执行旧任务格式。请使用注册工具表达本轮操作。')
   d=normalize_plan(d,s,source_text if 'source_text' in locals() else state['text'])
   if attempt==0 and calls and not d.tasks and not d.clarification and not d.profile_patch.model_fields_set and not d.brief_patch:
    raise PlanIssue('这些工具调用与当前设置完全相同，没有实际操作。请核对本轮真正要查询/修改的对象；不要用重复写入现有首日来代替交通段查询或日期更正。若确实无需变化，可直接说明。')
   return {'decision':d,'engine':setting('LLM_MODEL','gpt-4.1-mini'),'warning':'','agent_owned':True,'semantic_frame':meaning.model_dump(),'dialogue_source':source_text if 'source_text' in locals() else state['text']}
  except (ValueError,KeyError,TypeError) as exc:
   diagnostic=type(exc).__name__+': '+str(exc)[:500]
   if attempt==0:
    if 'calls' in locals() and calls:
     messages.append({'role':'assistant','content':content or None,'tool_calls':calls})
     messages.extend({'role':'tool','tool_call_id':call['id'],'content':json.dumps({'executed':False,'validation_error':diagnostic},ensure_ascii=False)} for call in calls)
     messages.append({'role':'user','content':'这些调用尚未执行。请根据校验反馈修正工具参数，并保留本轮其他明确请求。'})
    else:
     messages += [{'role':'assistant','content':content if 'content' in locals() else '{}'}, {'role':'user','content':'调用校验未通过：'+diagnostic+'。请依据当前事实修正调用；确实有歧义才询问用户。'}]
    continue
  except httpx.HTTPError as exc:diagnostic=type(exc).__name__;break
  break
 d=agent.Decision(intent='chat',clarification=pending_question or '',reply=pending_question or '这一步没处理成功，你的安排还保留着。我暂时没能完成这次查询。')
 return {'decision':d,'engine':setting('LLM_MODEL','gpt-4.1-mini'),'warning':'','model_diagnostic':diagnostic,'agent_owned':True}
