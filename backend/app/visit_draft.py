"""Fill real free time with retrieved visits without replacing committed nodes."""
import copy,math
from .providers import get_route,ProviderError,distance_m
from .duration_estimator import initialize_durations
from .transport_context import administrative,area


def minutes(value):
 h,m=map(int,value.split(':'));return h*60+m


async def draft_visits(s,places,target_days=None,goal="",earliest=""):
 if s['mode']=='live':
  from .visit_agent import plan_visits
  return await plan_visits(s,places,target_days or list(range(1,s['trip_brief']['days']+1)),goal,earliest)
 return await offline_draft(s,places,target_days,earliest)


async def offline_draft(s,places,target_days=None,earliest=""):
 city=area(s['profile']['city']);days=s['trip_brief']['days'];target_days=target_days or list(range(1,days+1));known=set(s['stop_ids'])
 options=[p for p in places if p['id'] not in known and not p.get('virtual') and not administrative(p) and area(p.get('city',''))==city and not any(w in p.get('category','') for w in ('餐','饮品','酒店','交通设施','机场'))]
 options=list({p['id']:p for p in options}.values())[:min(days*2,16)]
 from .trip_brief import stop_activity
 existing_visits=[pid for pid in s['stop_ids'] if stop_activity(s,{'place_id':pid})=='visit']
 if not options and not existing_visits:raise ValueError('尚未检索到本次目的地可用于规划的游玩地点')
 temp=copy.deepcopy(s);temp['stop_ids']=[p['id'] for p in options]
 await initialize_durations(temp)
 route=s.get('transport_request') or {};settings={};added={};notes=[]
 timeline={d['day']:d for d in (s.get('plan') or {}).get('days',[])}
 returning={pid for r in s.get('applied_arrivals',{}).values() if (r.get('placement') or {}).get('purpose')=='return' for pid in r.get('managed_ids',[])}
 for day in target_days:
  old=[pid for pid in s['stop_ids'] if s['stop_settings'].get(pid,{}).get('day',1)==day]
  stop_times={p['place_id']:p for p in timeline.get(day,{}).get('stops',[])}
  prefix=[pid for pid in old if pid not in returning]
  cursor=max([minutes(earliest or s['profile']['start_time']),*[minutes(stop_times[pid]['departure'])+stop_times[pid].get('departure_day_offset',0)*1440 for pid in prefix if pid in stop_times]])
  deadline=minutes(s['profile']['end_time'])
  if route.get('purpose')=='return' and route.get('day')==day and route.get('not_before'):
   deadline=min(deadline,minutes(route['not_before']))
  if returning.intersection(old):deadline=min(deadline,*[minutes(stop_times[pid]['arrival']) for pid in old if pid in returning and pid in stop_times])
  active=timeline.get(day,{}).get('assessment',{}).get('active_minutes',0)
  budget=max(0,round(s['trip_brief']['max_daily_hours']*60)-active)
  previous=s['place_archive'][prefix[-1]] if prefix else None
  quota=min(2,max(1,math.ceil(len(options)/max(1,days-day+1))))
  added[day]=[]
  for _ in range(quota):
   if not options:break
   ordered=sorted(options,key=lambda p:distance_m(previous['location'],p['location'])) if previous else list(options)
   picked=None
   # Try a few nearby choices rather than forcing a distant attraction into a small gap.
   for p in ordered[:3]:
    pref=temp['stop_settings'][p['id']];duration=pref['minutes'];travel=0
    mode=s['profile'].get('transport','walking')
    if previous and mode=='walking' and (s['trip_brief']['seniors'] or s['trip_brief']['children']) and distance_m(previous['location'],p['location'])>2000:mode='driving'
    if previous:
     try:leg=await get_route(previous['location'],p['location'],mode,s['mode']);travel=math.ceil(leg['duration_s']/60)+10
     except ProviderError:continue
    if cursor+travel+duration>deadline or travel+duration>budget:continue
    picked=(p,pref,duration,travel,mode);break
   if not picked:break
   p,pref,duration,travel,mode=picked
   settings[p['id']]={**pref,'day':day,'kind':'visit','transport':mode,**({'not_before':earliest} if earliest else {})}
   added[day].append(p['id']);options.remove(p);previous=p
   cursor+=travel+duration;budget-=travel+duration
  if route.get('purpose')=='return' and route.get('day')==day and route.get('not_before'):
   notes.append('第 '+str(day)+' 天游玩预留在 '+route['not_before']+' 返程出发意向之前；车站接驳和候车仍按真实班次核对。')
 ids=[]
 for day in range(1,days+1):
  old=[pid for pid in s['stop_ids'] if s['stop_settings'].get(pid,{}).get('day',1)==day]
  index=next((i for i,pid in enumerate(old) if pid in returning),len(old))
  ids+=old[:index]+added.get(day,[])+old[index:]
 if not settings and options:notes.append('现有交通或固定安排已占用可用时段，未强行塞入景点；可调整出发时刻、停留或天数后再补排。')
 return ids,settings,notes


def overview(s):
 from .trip_brief import stop_activity
 lines=[]
 for day in (s.get('plan') or {}).get('days',[]):
  visits=[p for p in day['stops'] if stop_activity(s,p)=='visit']
  detail='；'.join(p['arrival']+'–'+p['departure']+' '+s['place_archive'][p['place_id']]['name'] for p in visits) or '暂无可排入的游玩点'
  lines.append('第 '+str(day['day'])+' 天'+('（'+day['date']+'）' if day.get('date') else '')+'：'+detail+'。')
 return '\n'.join(lines)
