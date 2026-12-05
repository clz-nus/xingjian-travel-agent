"""Atomic structural itinerary edits selected by the agent, without parsing user prose."""
import copy,uuid
from datetime import date,timedelta

async def revise_days(s,a):
 from .state import revise_trip
 from .stop_placement import move_stop
 candidate=copy.deepcopy(s);total=a['total_days'];clear=set(a.get('replace_days',[]));back=a.get('return_day')
 if any(candidate['stop_settings'].get(pid,{}).get('day',1)>total for pid in candidate['stop_ids']):raise ValueError('缩短行程前请先明确超出天数的节点怎样处理。')
 candidate['trip_brief']['days']=total
 # Move complete transport chains before clearing the replaced day.
 protected={pid for r in candidate.get('applied_arrivals',{}).values() if (r.get('placement') or {}).get('purpose')=='outbound' for pid in r.get('managed_ids',[])}
 if back:
  retired=set()
  for key,record in list(candidate.get('applied_arrivals',{}).items()):
   returning=(record.get('placement') or {}).get('purpose')=='return' or record.get('origin_city')==s['profile']['city'] and record.get('destination_city')==s['profile'].get('origin_city')
   if returning and record.get('day')!=back:
    retired.update(record.get('managed_ids',[]));del candidate['applied_arrivals'][key]
  # A date intention does not select a new train or reserve travel time.
  candidate['stop_ids']=[pid for pid in candidate['stop_ids'] if pid not in retired]
  candidate['stop_settings']={pid:v for pid,v in candidate['stop_settings'].items() if pid not in retired}
  for field in ('selected_ids','candidate_ids'):
   candidate[field]=[pid for pid in candidate.get(field,[]) if pid not in retired]
  route=candidate.get('transport_request') or {}
  if route.get('purpose')!='return':route={'id':str(uuid.uuid4()),'purpose':'return','origin_city':candidate['profile']['city'],'destination_city':candidate['profile'].get('origin_city','')}
  if route.get('purpose')=='return':
   route.update(day=back,day_explicit=True,date=(date.fromisoformat(candidate['profile']['date'])+timedelta(days=back-1)).isoformat() if candidate['profile'].get('date') else '',date_kind='derived',position='after',anchor_id='',explicit_anchor=False,day_reference={'kind':'trip_day','day':back},selection_status='unselected',reason=a.get('reason',''))
   candidate['transport_request']=route
  candidate.pop('arrival_options',None);candidate.pop('journey_options',None);candidate.pop('transport_choices',None)
 removed={pid for pid in candidate['stop_ids'] if candidate['stop_settings'].get(pid,{}).get('day',1) in clear and pid not in protected}
 candidate['stop_settings']={pid:v for pid,v in candidate['stop_settings'].items() if pid not in removed}
 candidate['meal_suggestions']=[g for g in candidate.get('meal_suggestions',[]) if g.get('day',1) not in clear]
 candidate['visit_recommendations']=[g for g in candidate.get('visit_recommendations',[]) if g.get('day',1) not in clear]
 candidate['pending_insertions']=[g for g in candidate.get('pending_insertions',[]) if g.get('day',1) not in clear]
 for key,r in list(candidate.get('applied_arrivals',{}).items()):
  if set(r.get('managed_ids',[]))&removed:del candidate['applied_arrivals'][key]
 await revise_trip(candidate,candidate['profile'],[pid for pid in candidate['stop_ids'] if pid not in removed],active_day=min(clear) if clear else back or candidate['active_day'])
 s.clear();s.update(candidate)

async def schedule_named(s,a):
 from .agent import search_places
 from .recommendations import stage
 from .state import replace_candidates,revise_trip
 from .insertions import ordered_insertion
 found=await search_places(a['name'],a['city'],s['mode'])
 replace_candidates(s,found,a['name'],a['city'],'')
 def canonical(name):return name.removeprefix(a['city'].removesuffix('市')).removeprefix('市')
 exact=[p for p in found if canonical(p['name'])==canonical(a['name'])]
 if len(exact)!=1:
  stage(s,found,[a['day']],a['name'],a.get('not_before',''),city=a.get('city') or s['profile']['city'])
  return {'session':s,'answer':'这个名称还没有唯一匹配的地点，先保留候选供你选择，其他修改已保留。','new_places':found}
 p=exact[0];daily=[pid for pid in s['stop_ids'] if s['stop_settings'].get(pid,{}).get('day',1)==a['day']]
 settings={'day':a['day'],'kind':'visit','not_before':a.get('not_before') or None}
 if a.get('position') not in ('start','end') and daily:
  from .insertions import queue_insertion
  queue_insertion(s,p['id'],a['day'],settings=settings)
  return {'session':s,'answer':'地点已找到，选择放在哪一站前后再加入，不会先占用时间。','new_places':found}
 ids=ordered_insertion(s,p['id'],a['day'],'start' if a.get('position')=='start' or not daily else 'after',daily[-1] if daily else '')
 await revise_trip(s,s['profile'],ids,{p['id']:settings})
 return {'session':s,'answer':'已加入你指定的'+p['name']+'，其他待选地点仍保留为推荐。','new_places':found}


async def recover_stale_return(s):
 """Recover v0.20's date-invalid transport placeholders on opening an old trip."""
 from .state import revise_trip
 candidate=copy.deepcopy(s);retired=set();day=None
 for key,r in list(candidate.get('applied_arrivals',{}).items()):
  if (r.get('placement') or {}).get('purpose')!='return':continue
  journeys=[candidate['stop_settings'].get(pid,{}).get('journey') or {} for pid in r.get('managed_ids',[])]
  if not any(j.get('stale') and j.get('pending') and not j.get('service_number') and not j.get('date') for j in journeys):continue
  retired.update(r.get('managed_ids',[]));day=r['day'];del candidate['applied_arrivals'][key]
 if not retired:return False
 for key in ('selected_ids','candidate_ids'):candidate[key]=[pid for pid in candidate.get(key,[]) if pid not in retired]
 candidate['stop_settings']={pid:v for pid,v in candidate['stop_settings'].items() if pid not in retired}
 if (candidate.get('transport_request') or {}).get('purpose')=='return':candidate['transport_request']['selection_status']='unselected'
 for key in ('arrival_options','journey_options'):candidate.pop(key,None)
 await revise_trip(candidate,candidate['profile'],[pid for pid in candidate['stop_ids'] if pid not in retired])
 candidate['messages'].append({'role':'assistant','engine':'行程更新','text':f'第 {day} 天的旧返程占位已移除，现在只保留返程意向。选择新方案后再加入具体车站和时间。'})
 s.clear();s.update(candidate);return True
