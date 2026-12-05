"""Uncommitted venue alternatives; only an explicit choice can become a stop."""
import re
from .providers import distance_m
from .trip_brief import signature


def context_key(s):
 return signature({k:s.get(k) for k in ('profile','trip_brief','stop_ids','stop_settings')})


def visit_context_key(s,day):
 from .trip_brief import committed_day_signature
 return signature({'schedule':committed_day_signature(s,day),'window':{k:s['profile'].get(k) for k in ('date','start_time','end_time')},'preferences':{k:v for k,v in s['trip_brief'].items() if k!='days'}})


def available_slots(s,day,earliest=''):
 def mins(t):h,m=map(int,t.split(':'));return h*60+m
 start=max(mins(s['profile']['start_time']),mins(earliest) if earliest else 0);end=mins(s['profile']['end_time'])
 cursor=start;slots=[]
 for stop in (s.get('plan') or {}).get('stops',[]):
  if stop.get('day',1)!=day:continue
  a=mins(stop['arrival'])+stop.get('arrival_day_offset',0)*1440;b=mins(stop['departure'])+stop.get('departure_day_offset',0)*1440
  if a>cursor:slots.append((cursor,min(a,end)))
  cursor=max(cursor,b)
 if cursor<end:slots.append((cursor,end))
 return [{'start':f'{a//60:02d}:{a%60:02d}','end':f'{b//60:02d}:{b%60:02d}','minutes':b-a} for a,b in slots if b-a>=20]


def diverse_choices(ranked,limit=12):
 """Interleave the agent's complementary searches instead of one category monopolizing slots."""
 queries=list(dict.fromkeys(q for p in ranked for q in p.get('discovery_queries',[])))
 if len(queries)<2:return ranked[:limit]
 buckets=[[p for p in ranked if q in p.get('discovery_queries',[])] for q in queries]
 selected=[];seen=set()
 while len(selected)<limit:
  changed=False
  for bucket in buckets:
   while bucket and bucket[0]['id'] in seen:bucket.pop(0)
   if bucket and len(selected)<limit:
    p=bucket.pop(0);selected.append(p);seen.add(p['id']);changed=True
  if not changed:break
 return selected


def stage(s,places,days,goal='',earliest='',city=''):
 from .personalization import collapse_places,personalize,relevant_candidates,rank_visits
 from .recommendation_geography import city_places,same_city
 city=city or s['profile']['city']
 places=city_places(places,city)
 from .transport_context import administrative
 # Include committed venues when collapsing their internal squares / entrances.
 chosen=[s['place_archive'][pid] for pid in s['stop_ids'] if pid in s['place_archive']]
 options=[p for p in collapse_places(places+chosen) if p['id'] not in s['stop_ids'] and not p.get('virtual') and not administrative(p) and not any(w in p.get('category','') for w in ('餐','饮品','酒店','交通设施','汽车服务','汽车销售','汽车维修','摩托车','充电','加油站','火车站','地铁站','公交站','机场'))]
 # These POIs do not establish a public visitor destination; never fill the count with them.
 options=[p for p in options if not str(p.get('type_code','')).startswith(('01','02','03','04','15'))]
 options=[p for p in options if not re.search(r'小学|中学|幼儿园|[一二三四五六七八九十]小|内部|停车场|售票处',p.get('name',''))]
 groups=[]
 for day in days or [s['active_day']]:
  anchors=[s['place_archive'][pid] for pid in s['stop_ids'] if s['stop_settings'].get(pid,{}).get('day',1)==day and same_city(s['place_archive'][pid],city) and not s['place_archive'][pid].get('virtual')]
  ranked=personalize(options,s['trip_brief'])
  for p in ranked:
   p.pop('nearby_distance_m',None);p.pop('nearby_anchor_id',None)
   if anchors:
    p['nearby_distance_m']=round(min(distance_m(a['location'],p['location']) for a in anchors));p['nearby_anchor_id']=min(anchors,key=lambda a:distance_m(a['location'],p['location']))['id']
  ranked=rank_visits(ranked)
  for p in ranked:p['recommendation_rank_score']=p.get('recommendation_score') or 0
  choices=[]
  for p in relevant_candidates(ranked,'recommendation_score'):
   reasons=p.get('recommendation_reasons',[])
   near=p.get('nearby_anchor_id');meters=p.get('nearby_distance_m')
   reason=('；'.join(reasons[:2]) or '可以作为'+city+'这天的备选，先看你更想体验哪一种。')+(' 到已选的'+s['place_archive'][near]['name']+'直线约'+str(round(meters/1000,1))+'公里，接驳时间另计。' if near else '')
   minutes=p.get('average_visit_minutes')
   choices.append({'place_id':p['id'],'day':day,'minutes':round(minutes) if isinstance(minutes,(int,float)) else None,'reason':reason,'not_before':earliest,'distance_m':meters,'duration_source':p.get('average_visit_source','') if minutes else ''})
   s['place_archive'][p['id']]=p
  groups.append({'id':'visits-'+str(day),'day':day,'city':city,'goal':goal,'status':'suggested','available_slots':available_slots(s,day,earliest),'context_key':visit_context_key(s,day),'context_version':2,'choices':choices,'place_ids':[c['place_id'] for c in choices]})
 from .transport_geography import city_name
 for group in groups:
  group['id']='visits-'+str(group['day'])+'-'+signature({'city':city_name(city),'goal':goal})[:10]
 new_ids={g['id'] for g in groups}
 existing=[g for g in s.get('visit_recommendations',[]) if g['id'] not in new_ids]
 s['visit_recommendations']=existing+groups
 return groups


def selection_settings(s,pid,day):
 choice=next((c for g in s.get('visit_recommendations',[]) if g.get('day')==day for c in g.get('choices',[]) if c['place_id']==pid),None)
 if not choice:return {}
 return {**({'minutes':choice['minutes'],'source':choice.get('duration_source') or '助手建议，可修改'} if choice.get('minutes') else {}),**({'note':choice['reason']} if choice.get('reason') else {}),**({'not_before':choice['not_before']} if choice.get('not_before') else {})}


def refresh(s):
 retired=set();active=[]
 for group in s.get('visit_recommendations',[]):
  ids=set(group.get('place_ids',[]))
  day=group['day']
  current_key=visit_context_key(s,day) if group.get('context_version')==2 else context_key(s)
  closed=day>s['trip_brief']['days'] or bool(ids&set(s['stop_ids'])) or bool(group.get('context_key') and group['context_key']!=current_key)
  if closed:
   retired.update(ids-set(s['stop_ids']));group.update(status='closed',choices=[],place_ids=[])
  else:active.append(group)
 s['visit_recommendations']=active
 meals=[]
 for g in s.get('meal_suggestions',[]):
  if g.get('selected_id') in s['stop_ids']:
   retired.update(set(g['place_ids'])-{g['selected_id']})
   g['place_ids']=[g['selected_id']]
  meals.append(g)
 s['meal_suggestions']=meals
 pinned=set(s.get('selected_ids',[]))|set(s['stop_ids'])
 if 'candidate_ids' in s:s['candidate_ids']=[pid for pid in s['candidate_ids'] if pid not in retired or pid in pinned]
 nearby=s.get('nearby_recommendations') or {}
 for key,ids in nearby.get('groups',{}).items():nearby['groups'][key]=[pid for pid in ids if pid not in retired or pid in pinned]
 comparison=s.get('place_comparison') or {}
 selected_comparison=any(g.get('id') in comparison.get('group_ids',[]) and g.get('selected_id') in s['stop_ids'] for g in meals)
 if selected_comparison or comparison.get('context_key') and comparison['context_key']!=context_key(s):s.pop('place_comparison',None)


def begin_turn(s,tasks):
 # A new retrieval owns its results; unrelated old suggestions are not a second active topic.
 queries=[t for t in tasks if t.use_search_results or t.meal_requests or t.place_comparison or t.web_research or t.arrival_advice or t.journey_action.get('action')=='compare']
 if not queries:return
 from .travel_research import clear_related
 clear_related(s)
 s['meal_result_ids']=[];s['_collect_meals']=True
 def days_for(tasks):
  return {day for t in tasks for day in (t.target_days or [t.place_comparison.get('day') or s['active_day']])}
 days=days_for(t for t in queries if t.use_search_results or t.arrival_advice or t.journey_action.get('action')=='compare')
 meal_days=days_for(t for t in queries if t.meal_requests or t.place_comparison or t.arrival_advice or t.journey_action.get('action')=='compare')
 retired={pid for g in s.get('visit_recommendations',[]) if g['day'] in days for pid in g.get('place_ids',[])}
 s['visit_recommendations']=[g for g in s.get('visit_recommendations',[]) if g['day'] not in days]
 old=[g for g in s.get('meal_suggestions',[]) if g.get('day',1) in meal_days and not g.get('selected_id')]
 retired.update(pid for g in old for pid in g['place_ids'])
 s['meal_suggestions']=[g for g in s.get('meal_suggestions',[]) if g not in old]
 pinned=set(s.get('selected_ids',[]))|set(s['stop_ids'])
 s['candidate_ids']=[pid for pid in s['candidate_ids'] if pid not in retired or pid in pinned]
 s.pop('place_comparison',None)


def enrich(s,details,ordered_ids=None):
 """Use only retrieved IDs, preserving multiple alternatives even if a model returns one."""
 allowed={(g['day'],c['place_id']):c for g in s.get('visit_recommendations',[]) if g.get('status')=='suggested' for c in g.get('choices',[])}
 for item in details:
  row=allowed.get((item.day,item.place_id))
  if not row:continue
  row.update(reason=item.reason,minutes=item.minutes,duration_source='模型游玩建议，可修改')

 # Keep interface numbering in the model's preferred order, retaining alternatives.
 for group in s.get('visit_recommendations',[]):
  ordered=[pid for pid in (ordered_ids or []) if (group['day'],pid) in allowed] or [i.place_id for i in details if i.day==group['day'] and (i.day,i.place_id) in allowed]
  order=list(dict.fromkeys(ordered+[c['place_id'] for c in group['choices']]))
  by_id={c['place_id']:c for c in group['choices']}
  group['choices']=[by_id[pid] for pid in order]
  group['place_ids']=order


def exclude(s,ids):
 """A grounded reply can reject unsuitable retrieved alternatives, never committed stops."""
 allowed={pid for g in s.get('visit_recommendations',[]) for pid in g.get('place_ids',[])}-set(s['stop_ids'])
 rejected=set(ids)&allowed
 for group in s.get('visit_recommendations',[]):
  group['choices']=[c for c in group.get('choices',[]) if c['place_id'] not in rejected]
  group['place_ids']=[c['place_id'] for c in group['choices']]
 s['candidate_ids']=[pid for pid in s.get('candidate_ids',[]) if pid not in rejected]


def close_meal_alternatives(s,group):
 """Only a new explicit choice closes its same-meal alternatives."""
 retired={pid for g in s['meal_suggestions'] if g.get('day',1)==group.get('day',1) and g.get('kind')==group.get('kind') for pid in g.get('place_ids',[])}-{group['selected_id']}
 s['meal_suggestions']=[g for g in s['meal_suggestions'] if g is group or (g.get('day',1),g.get('kind'))!=(group.get('day',1),group.get('kind'))]
 pinned=set(s.get('selected_ids',[]))|set(s['stop_ids'])
 s['candidate_ids']=[pid for pid in s.get('candidate_ids',[]) if pid not in retired or pid in pinned]
 for key,ids in (s.get('nearby_recommendations') or {}).get('groups',{}).items():s['nearby_recommendations']['groups'][key]=[pid for pid in ids if pid not in retired or pid in pinned]
