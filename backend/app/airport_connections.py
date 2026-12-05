"""Ground access alternatives to a neighbouring-city airport, with explicit provenance."""
import asyncio,copy,math
from datetime import datetime,timedelta
from .providers import get_route,search_places,distance_m,ProviderError
from .terminals import unique_terminals,identity,rail_name


def city(p):return p.get('city','').removesuffix('市')

def rough_rail(a,b):
 km=distance_m(a['location'],b['location'])/1000
 low=max(20,round(km*1.2/220*60));high=max(low+20,round(km*1.5/140*60+45));minutes=round((low+high)/2)
 return {'duration_s':minutes*60,'duration_minutes':minutes,'distance_m':km*1000,'points':[a['location'],b['location']],'source':'接驳铁路按距离粗估，未核实直达班次','duration_range':[low,high]}

async def road(a,b,state):
 r=await get_route(a['location'],b['location'],'driving',state['mode']);r['duration_minutes']=math.ceil(r['duration_s']/60)
 return {'from_id':a['id'],'to_id':b['id'],'mode':'driving','route':r}

async def access(a,b,state,rail_cache):
 if a['id']==b['id']:return [{'mode':'direct','nodes':[],'edges':[],'duration_range':[0,0],'notes':[]}]
 alternatives=[]
 try:
  edge=await road(a,b,state);minutes=edge['route']['duration_minutes']+10
  alternatives.append({'mode':'driving','nodes':[],'edges':[edge],'duration_range':[minutes,minutes],'notes':['地面驾车 / 打车约 '+str(edge['route']['duration_minutes'])+' 分钟，另预留 10 分钟缓冲；费用待核实']})
 except ProviderError:pass
 # Rail is useful only for cross-city access; no forced detour within one city.
 if not city(a) or not city(b) or city(a)==city(b):return alternatives
 try:
  for p in (a,b):
   if city(p) not in rail_cache:
    from .transport_geography import near_terminal
    rail_cache[city(p)]=[t for t in unique_terminals(await search_places('高铁站',city(p),state['mode']),'rail') if near_terminal(p,t,'rail')]
  pairs=[(x,y) for x in rail_cache[city(a)] for y in rail_cache[city(b)] if identity(x,'rail')!=identity(y,'rail')]
  if not pairs:return alternatives
  x,y=min(pairs,key=lambda pair:distance_m(a['location'],pair[0]['location'])+distance_m(pair[1]['location'],b['location']))
  start=await road(a,x,state) if a['id']!=x['id'] else None
  end=await road(y,b,state) if y['id']!=b['id'] else None
  route=rough_rail(x,y);service=None;notes=['先动车 / 高铁到机场周边城市，再换乘地面交通；铁路直达与时刻待核实']
  from .ticket_services import rail_enabled,train_services,now,TicketError
  date=state['profile'].get('date','')
  if rail_enabled() and date and now().date()<=datetime.strptime(date,'%Y-%m-%d').date()<=now().date()+timedelta(days=14):
   try:
    services=await asyncio.wait_for(train_services(x.get('terminal_name') or x['name'],y.get('terminal_name') or y['name'],date),timeout=15)
    earliest=minutes_at(state['profile'].get('start_time','09:00'))+45+(start['route']['duration_minutes']+10 if start else 0)
    service=next((s for s in sorted(services,key=lambda s:s['departure_time']) if s.get('availability')!='sold_out' and minutes_at(s['departure_time'])>=earliest and rail_name(s['from_name'])==rail_name(x['name']) and rail_name(s['to_name'])==rail_name(y['name'])),None)
    if services and not service:return alternatives
    if service:
     minutes=service['duration_minutes'];route.update(duration_minutes=minutes,duration_s=minutes*60,duration_range=[minutes,minutes],source=service['source']+' · '+service['service_number'])
     notes=['铁路接驳时刻来自查询结果；仍需与航班办理截止时间核对，尚未预订']
   except (TicketError,asyncio.TimeoutError) as exc:notes.append(str(exc) or '接驳铁路查询超时，未确认可衔接')
  journey={'mode':'rail','from_id':x['id'],'to_id':y['id'],'minutes':route['duration_minutes'],'pending':not bool(service),'source':route['source'],'official_url':'https://kyfw.12306.cn/otn/leftTicket/init'}
  if service:journey.update(service_id=service['id'],service_number=service['service_number'],departure_time=service['departure_time'],arrival_time=service['arrival_time'],date=service['date'])
  edges=([start] if start else [])+[{'from_id':x['id'],'to_id':y['id'],'mode':'rail','journey':journey,'route':route,'service':service}]+([end] if end else [])
  road_minutes=sum(e['route']['duration_minutes']+10 for e in edges if e['mode']=='driving')
  alternatives.append({'mode':'rail_driving','nodes':[{'place':x,'kind':'station','minutes':45},{'place':y,'kind':'station','minutes':20}],'edges':edges,'duration_range':[road_minutes+65+n for n in route['duration_range']],'notes':notes,'pending':not bool(service)})
 except (ProviderError,ValueError,KeyError):pass
 return alternatives


def minutes_at(time):return int(time[:2])*60+int(time[3:5])


def full_duration(option,departure,arrival,start):
 """Include scheduled waiting; rough rail remains explicitly uncertain."""
 x,y=option['terminals'];service=option.get('selected_service')
 nodes=departure['nodes']+[{'place':x,'minutes':option['wait_minutes']},{'place':y,'minutes':20}]+arrival['nodes']
 dwell={n['place']['id']:n['minutes'] for n in nodes}
 main_route=dict(option['route'])
 if option.get('pending') and option.get('duration_range'):main_route['duration_range']=option['duration_range']
 main={'from_id':x['id'],'to_id':y['id'],'mode':'flight','route':main_route,'pending':option.get('pending',False)}
 if service:main['journey']=service
 edges=departure['edges']+[main]+arrival['edges'];ranges=[];uncertain=False
 for side in (0,1):
  cursor=minutes_at(start);pending=False
  for edge in edges:
   cursor+=dwell.get(edge['from_id'],0)
   journey=edge.get('journey') or {};scheduled=journey.get('departure_time')
   if scheduled:
    dep=minutes_at(scheduled)
    if cursor>dep:
     if not pending:return None,False
     uncertain=True
    cursor=max(cursor,dep)
   route=edge['route'];interval=route.get('duration_range')
   minutes=interval[side] if interval else route['duration_minutes'] if route.get('duration_minutes') is not None else round(route['duration_s']/60)
   cursor+=minutes+(10 if edge['mode']=='driving' else 0)
   pending=pending or bool(journey.get('pending') or edge.get('pending'))
  cursor+=dwell.get(edges[-1]['to_id'],0)
  ranges.append(cursor-minutes_at(start))
 return ranges,uncertain

async def expand_airport_connections(state,a,b,options):
 result=[];cache={};access_cache={}
 for option in options:
  if option['mode']!='flight' or not option.get('available'):result.append(option);continue
  x,y=option['terminals']
  # Cross-city airport access is necessary even when a provider search returned it as nearby.
  key=(a['id'],x['id'])
  if key not in access_cache:access_cache[key]=await access(a,x,state,cache)
  key2=(y['id'],b['id'])
  if key2 not in access_cache:access_cache[key2]=await access(y,b,state,cache)
  starts,ends=access_cache[key],access_cache[key2]
  if not starts or not ends:
   option['notes'].append('地面接驳尚未查询成功，不能据此确认可赶上航班');option['connection_pending']=True;result.append(option);continue
  previous_count=len(result)
  for departure in starts:
   for arrival in ends:
    flight=option.get('selected_service');compatible=True
    # A real connecting train must arrive before the airport wait/check-in allowance begins.
    train=next((e['journey'] for e in departure['edges'] if e.get('journey',{}).get('departure_time')),None)
    if flight and train:
     last_road=sum(e['route']['duration_minutes']+10 for e in departure['edges'][next(i for i,e in enumerate(departure['edges']) if e['mode']=='rail')+1:])
     compatible=minutes_at(train['arrival_time'])+20+last_road+option['wait_minutes']<=minutes_at(flight['departure_time'])
    if not compatible:continue
    o=copy.deepcopy(option);kind='动车 + 地面接驳' if departure['mode']=='rail_driving' or arrival['mode']=='rail_driving' else '驾车 / 打车接驳'
    o['access_mode']=departure['mode']+'+'+arrival['mode'];o['label']+=' · '+kind
    o['connection_plan']={'departure':departure,'arrival':arrival}
    nodes=[a]+[n['place'] for n in departure['nodes']]+[x,y]+[n['place'] for n in arrival['nodes']]+[b]
    o['chain_preview']=[{'id':p['id'],'name':p.get('terminal_name',p['name'])} for i,p in enumerate(nodes) if not i or p['id']!=nodes[i-1]['id']]
    total,uncertain=full_duration(option,departure,arrival,state['profile'].get('start_time','09:00'))
    if total is None:continue
    o['total_duration_range']=total
    o['connection_pending']=bool(uncertain or departure.get('pending') or arrival.get('pending'))
    if uncertain:o['notes'].append('接驳铁路时刻尚未核实，可能无法赶上该航班，需重新核对或改用驾车接驳')
    o['notes']+=['完整链路含地面接驳、候车、候机与到达缓冲；不代表已确认可换乘']+departure['notes']+arrival['notes']
    result.append(o)
  if len(result)==previous_count:
   failed=copy.deepcopy(option);failed.update(available=False,error='当前出发时间、铁路接驳与候机预留无法衔接这些航班，请调整出发时刻或重新查询');result.append(failed)
 return result

async def apply_connection(state,o,a,b,day):
 from .state import revise_trip
 plan=o['connection_plan'];x,y=o['terminals'];service=o.get('selected_service');mode=o['mode']
 auto=plan['departure']['nodes']+[{'place':x,'kind':'airport','minutes':o['wait_minutes']},{'place':y,'kind':'airport','minutes':20}]+plan['arrival']['nodes']
 journey={'mode':mode,'from_id':x['id'],'to_id':y['id'],'minutes':o['route']['duration_minutes'],'pending':not bool(service),'source':o['route']['source'],'official_url':o['official_url']}
 if service:journey.update(service_id=service['id'],service_number=service['service_number'],departure_time=service['departure_time'],arrival_time=service['arrival_time'],date=service['date'])
 edges=plan['departure']['edges']+[{'from_id':x['id'],'to_id':y['id'],'mode':mode,'journey':journey}]+plan['arrival']['edges']
 ids=list(state['stop_ids']);index=ids.index(a);settings={};insert=[]
 for node in auto:
  p=node['place'];pid=p['id'];state['place_archive'][pid]=p
  if pid not in (a,b):
   if pid in ids:raise ValueError('接驳车站 / 机场已在其他位置，请先调整节点位置')
   if pid not in insert:insert.append(pid)
  old=state['stop_settings'].get(pid,{})
  duration=old['minutes'] if pid in (a,b) and old.get('source')=='用户设置' and old.get('minutes') is not None else node['minutes']
  settings[pid]={'day':day,'kind':node['kind'],'minutes':duration,'source':'用户设置' if duration!=node['minutes'] else '接驳等候预留，可修改'}
 for edge in edges:
  settings.setdefault(edge['to_id'],{}).update(transport=edge['mode'],journey=edge.get('journey'))
  schedule=edge.get('journey')
  if schedule and schedule.get('departure_time'):
   wait=settings.get(edge['from_id'],{}).get('minutes',0)
   settings.setdefault(edge['from_id'],{})['not_before']=(datetime.strptime(schedule['departure_time'],'%H:%M')-timedelta(minutes=wait)).strftime('%H:%M')
 ids[index+1:index+1]=insert
 await revise_trip(state,state['profile'],ids,settings)
