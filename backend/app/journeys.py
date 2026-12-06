"""Route alternatives with explicit provenance and unverified long-haul estimates."""
import asyncio,copy,math,time,uuid
from .providers import get_route,search_places,amap,ProviderError,distance_m

options_cache={}
RAIL_URL='https://kyfw.12306.cn/otn/leftTicket/init'
AIR_URL='https://www.airchina.com.cn/'

def province(p):
 codes={'11':'北京','12':'天津','13':'河北','14':'山西','15':'内蒙古','21':'辽宁','22':'吉林','23':'黑龙江','31':'上海','32':'江苏','33':'浙江','34':'安徽','35':'福建','36':'江西','37':'山东','41':'河南','42':'湖北','43':'湖南','44':'广东','45':'广西','46':'海南','50':'重庆','51':'四川','52':'贵州','53':'云南','54':'西藏','61':'陕西','62':'甘肃','63':'青海','64':'宁夏','65':'新疆','71':'台湾','81':'香港','82':'澳门'}
 raw=p.get('province') or ''
 for name in sorted(codes.values(),key=len,reverse=True):
  if raw.startswith(name):return name
 if p.get('adcode'):return codes.get(p['adcode'][:2],'')
 cities={'杭州':'浙江','宁波':'浙江','温州':'浙江','上海':'上海','北京':'北京','深圳':'广东','广州':'广东','珠海':'广东','惠州':'广东','东莞':'广东','佛山':'广东','南京':'江苏','苏州':'江苏','成都':'四川','重庆':'重庆','武汉':'湖北','西安':'陕西','长沙':'湖南','厦门':'福建','青岛':'山东'}
 return cities.get(p.get('city','').removesuffix('市'),'')

def scope(a,b):
 if a.get('city') and b.get('city') and a['city'].removesuffix('市')==b['city'].removesuffix('市'):return 'city'
 pa,pb=province(a),province(b)
 return 'province' if pa and pb and pa!=pb else 'intercity'

async def transit_route(a,b,mode):
 if mode=='demo':raise ProviderError('演示数据没有公交与地铁线路，请使用真实地图模式。','DEMO_TRANSIT')
 data=await amap.request('/v3/direction/transit/integrated',{'origin':','.join(map(str,a['location'])),'destination':','.join(map(str,b['location'])),'city':a.get('city') or b.get('city'),'cityd':b.get('city') or a.get('city'),'extensions':'all'})
 routes=data.get('route',{}).get('transits') or []
 if not routes:raise ProviderError('未查到该段公共交通方案。','NO_TRANSIT')
 r=routes[0];points=[];lines=[]
 for seg in r.get('segments',[]):
  for step in (seg.get('walking') or {}).get('steps',[]):
   for pair in (step.get('polyline') or '').split(';'):
    if ',' in pair:points.append([float(v) for v in pair.split(',')])
  for line in (seg.get('bus') or {}).get('buslines',[])[:1]:
   lines.append(line.get('name','公交'))
   for pair in (line.get('polyline') or '').split(';'):
    if ',' in pair:points.append([float(v) for v in pair.split(',')])
 return {'duration_s':float(r['duration']),'duration_minutes':math.ceil(float(r['duration'])/60),'distance_m':float(r.get('distance') or 0),'points':points,'mode':'transit','source':'高德公共交通估算 · '+' → '.join(lines),'cost':r.get('cost'),'buffer_minutes':10}

async def compare(state,from_id,to_id,*,selectable=True):
 started=time.monotonic()
 archive=state['place_archive'];a,b=archive[from_id],archive[to_id];region=scope(a,b);results=[]
 modes=['walking','driving','transit'] if region=='city' else ['driving','rail']+(['flight'] if region=='province' else [])
 requested_modes=(state.get('transport_request') or {}).get('modes')
 if requested_modes:modes=[m for m in modes if m in requested_modes]
 if not modes:raise ValueError('本路段没有与所请求交通方式匹配的可查询方案。')
 from .transport_planner import prepare,rank
 planning=await prepare(state,a,b,modes,searcher=search_places) if region!='city' else None
 for mode in modes:
  try:
   if mode in ('walking','driving','transit'):
    r=await transit_route(a,b,state['mode']) if mode=='transit' else await get_route(a['location'],b['location'],mode,state['mode'])
    r['duration_minutes']=math.ceil(r['duration_s']/60)
    results.append({'mode':mode,'available':True,'route':r,'cost':r.get('cost'),'label':'公交 / 地铁（按实际线路）' if mode=='transit' else '步行' if mode=='walking' else '驾车 / 打车','notes':['包含本段道路或公交耗时；打车费用、停车费仍需核实。']})
   else:
    from .transport_planner import query_pairs
    pairs=query_pairs(planning['pairs'].get(mode,[])) if mode=='rail' else planning['pairs'].get(mode,[])[:2]
    if not pairs:raise ProviderError('未找到可核实的两端车站或机场，请先手动选择。','NO_TERMINAL')
    for x,y in pairs:
     km=distance_m(x['location'],y['location'])/1000
     low=max(20,round(km*1.2/220*60)) if mode=='rail' else max(50,round(km/750*60))
     high=round(km*1.5/140*60+45) if mode=='rail' else round(low*1.5+30)
     high=max(high,low+20)
     planning_minutes=round((low+high)/2)
     results.append({'mode':mode,'available':True,'label':('动车 / 高铁' if mode=='rail' else '飞机')+' · '+x.get('terminal_name',x['name'])+' → '+y.get('terminal_name',y['name']),
      'route':{'duration_minutes':planning_minutes,'distance_m':km*1000,'source':'距离粗估，非班次查询','duration_s':planning_minutes*60,'points':[x['location'],y['location']]},
      'terminals':[x,y],'cost':None,'pending':True,'duration_range':[low,high],'wait_minutes':45 if mode=='rail' else 120,
      'official_url':RAIL_URL if mode=='rail' else AIR_URL,'planning_reason':planning['reasons'].get(x['id']+'|'+y['id'],''),'notes':['尚未核实直达班次，可能需要换乘；费用与余票待官方查询。',f'干线按距离粗估 {low}–{high} 分钟，不含两端接驳；出发等候预留 '+('45' if mode=='rail' else '120')+' 分钟，可修改。']})
  except (ProviderError,ValueError,KeyError) as exc:
   results.append({'mode':mode,'available':False,'error':getattr(exc,'message','该交通方式暂不可用')})
 from .terminals import unique_options
 results=unique_options(results)
 brief=state['trip_brief']
 ticket_result={'status':'not_requested','offers':[]}
 if state['mode']=='live' and scope(a,b)!='city':
  from .ticket_services import query_trip
  from datetime import date,timedelta
  profile={**state['profile'],'origin_city':a.get('city') or state['profile'].get('origin_city',''),'city':b.get('city') or state['profile']['city']}
  day=state.get('stop_settings',{}).get(to_id,{}).get('day',state.get('active_day',1))
  if profile.get('date') and not from_id.startswith('city-'):profile['date']=(date.fromisoformat(profile['date'])+timedelta(days=day-1)).isoformat()
  departure=next((stop.get('departure') for stop in (state.get('plan') or {}).get('stops',[]) if stop['place_id']==from_id),None)
  if departure:profile['start_time']=departure
  from .ticket_services import now
  if profile.get('date')==now().date().isoformat():profile['start_time']=max(profile.get('start_time','09:00'),now().strftime('%H:%M'))
  ticket_result=await query_trip({**state,'profile':profile},results)
  from .terminals import rail_name
  expanded=[]
  route_jobs={}
  for option in results:
   if not option.get('terminals') or not option.get('available'):continue
   x,y=option['terminals']
   # Only fetch access for terminal pairs that actually returned a service.
   if not any(v['mode']==option['mode'] and (rail_name(v['from_name'])==rail_name(x['name']) and rail_name(v['to_name'])==rail_name(y['name']) if option['mode']=='rail' else v.get('raw_from')==x.get('iata') and v.get('raw_to')==y.get('iata')) for v in ticket_result.get('offers',[])):continue
   for start,end in [(a,x)]+([(y,b)] if option['mode']=='rail' else []):
    if start['id']!=end['id']:
     key=(tuple(start['location']),tuple(end['location']))
     if key not in route_jobs:route_jobs[key]=get_route(start['location'],end['location'],'driving',state['mode'])
  access_results=dict(zip(route_jobs,await asyncio.gather(*route_jobs.values(),return_exceptions=True)))
  async def access_route(start,end):
   result=access_results.get((tuple(start),tuple(end)))
   if isinstance(result,Exception):raise result
   return result if result is not None else await get_route(start,end,'driving',state['mode'])
  for option in results:
   if not option.get('terminals') or not option.get('available'):expanded.append(option);continue
   x,y=option['terminals'];services=[]
   for service in ticket_result.get('offers',[]):
    if service['mode']!=option['mode']:continue
    if option['mode']=='rail':matches=rail_name(service['from_name'])==rail_name(x['name']) and rail_name(service['to_name'])==rail_name(y['name'])
    else:matches=(service.get('raw_from')==x.get('iata') or service['from_name'] in (x.get('iata'),x.get('name'))) and (service.get('raw_to')==y.get('iata') or service['to_name'] in (y.get('iata'),y.get('name')))
    if matches:services.append(service)
   if services and all(v.get('availability')=='sold_out' for v in services):
    option.update(available=False,error='查询到的匹配车次暂无可用席位，请调整日期或车站');expanded.append(option);continue
   services=[v for v in services if v.get('availability')!='sold_out']
   if not services:
    option['notes'].append(('12306-mcp 未返回该站点组合的匹配车次' if option['mode']=='rail' else '航班数据源未返回该机场组合的匹配班次')+'；仅保留路线估算。');expanded.append(option);continue
   base_start=profile.get('start_time','09:00');earliest=int(base_start[:2])*60+int(base_start[3:])+option.get('wait_minutes',0)
   access_minutes=0;egress_minutes=0
   try:
    if a['id']!=x['id']:
     access=await access_route(a['location'],x['location']);earliest+=math.ceil(access['duration_s']/60)+10;access_minutes=math.ceil(access['duration_s']/60)+10
   except ProviderError:access_minutes=None;option['notes'].append('出发地到车站 / 机场的接驳尚待核实')
   if option['mode'] in ('rail','flight'):
    services=[v for v in services if int(v['departure_time'][:2])*60+int(v['departure_time'][3:])>=earliest]
    if not services:
     option.update(available=False,error='这些班次无法衔接前序活动与候车预留，请调整出发时间或查询其他班次');expanded.append(option);continue
   if option['mode']=='rail' and b['id']!=y['id']:
    try:
     egress=await access_route(y['location'],b['location']);egress_minutes=math.ceil(egress['duration_s']/60)+10
    except ProviderError:egress_minutes=None
   for service in sorted(services,key=lambda o:o['departure_time'])[:2 if option['mode']=='rail' else 1]:
    current=copy.deepcopy(option);current.update(pending=False,selected_service=service,live_services=services,price=service.get('price'),cost=service.get('price'),label=service['service_number']+' · '+x.get('terminal_name',x['name'])+' → '+y.get('terminal_name',y['name']))
    current['route'].update(duration_minutes=service['duration_minutes'],duration_s=service['duration_minutes']*60,source=service['source']+' · '+service['service_number'])
    current['notes']=[n for n in current['notes'] if '粗估' not in n and '未核实直达' not in n]
    if option['mode']=='rail' and access_minutes is not None and egress_minutes is not None:
     total=access_minutes+option['wait_minutes']+service['duration_minutes']+20+egress_minutes
     current['total_duration_range']=[total,total];current['ground_minutes']=access_minutes+egress_minutes
     current['notes'].append('两端地图接驳约 '+str(access_minutes+egress_minutes)+' 分钟，加候车 '+str(option['wait_minutes'])+' 分钟与到达缓冲 20 分钟，全程约 '+str(total)+' 分钟；票价未包含接驳费用')
    if access_minutes is None or (option['mode']=='rail' and egress_minutes is None):current['connection_pending']=True
    current['notes'].append('班次时刻来自数据源查询，票价 / 余票随时变化；尚未预订')
    expanded.append(current)
  results=expanded
 if state['mode']=='live':
  if profile.get('date'):
   results=[o for o in results if o['mode'] in ('driving','walking','transit') or o.get('selected_service')]
  from .airport_connections import expand_airport_connections
  access_state={**state,'profile':profile} if scope(a,b)!='city' else state
  results=await expand_airport_connections(access_state,a,b,results)
 for o in results:
  notes=o.setdefault('notes',[])
  notes.extend(p['connection_note'] for p in o.get('terminals',[]) if p.get('connection_note'))
  if o['mode']=='transit' and ('经济' in brief.get('styles',[]) or brief.get('budget_per_person') and brief['budget_per_person']<500):notes.append('结合经济偏好，可优先比较公共交通费用，具体换乘以返回线路为准。')
  if o['mode']=='walking' and o.get('route') and o['route']['duration_minutes']>min(45,brief.get('walking_limit_minutes',120)):notes.append('连续步行偏长，不优先推荐；可按本次步行耐受选择坐车。')
  if o['mode']=='rail' and (brief.get('seniors') or brief.get('children')):notes.append('老人或儿童同行，可优先比较铁路与驾车；减少长时间步行，车站换乘设施仍需核实。')
  if brief.get('pets') and o['mode'] in ('rail','flight','transit'):notes.append('携宠限制、托运或准入条件需向承运人确认，不能按普通乘客直接套用。')
  if brief.get('accessibility'):notes.append('请核实该路段的无障碍设施及接驳条件。')
  score=0
  if o.get('available'):
   minutes=(o.get('route') or {}).get('duration_minutes') or 0
   if o['mode']=='rail' and (brief.get('seniors') or brief.get('children')):score+=4
   if '舒适' in brief.get('styles',[]) and o['mode']=='rail':score+=3
   if o['mode']=='driving' and minutes>300:score-=6;notes.append('长时间驾车需额外规划休息与驾驶分工，不优先当作最舒适方案')
   if o['mode']=='walking' and minutes>brief.get('walking_limit_minutes',120):score-=8
   if o.get('selected_service'):
    score+=10 if not o.get('connection_pending') else 3
    hour=int(o['selected_service']['departure_time'][:2])
    if hour<7 and (brief.get('seniors') or brief.get('children')):score-=4;notes.append('出发较早，结合老人 / 儿童同行，不优先推荐，仍可按你的作息调整')
   if '经济' in brief.get('styles',[]) and o.get('cost') is None:notes.append('尚无可核实的全程价格，不能据此认定最便宜')
  o['preference_score']=score
  o['option_id']=str(uuid.uuid4())
  if selectable:
   options_cache[o['option_id']]={'sid':state['id'],'revision':state['revision'],'from_id':from_id,'to_id':to_id,'option':copy.deepcopy(o),'created':time.monotonic()}
 if selectable:
  while len(options_cache)>200:options_cache.pop(next(iter(options_cache)))
 results.sort(key=lambda o:(not o.get('available'),-o.get('preference_score',0)))
 if planning:
  results=await rank(state,planning,results)
  planning['elapsed_seconds']=round(time.monotonic()-started,1)
 if results and results[0].get('available'):
  uncertain=ticket_result.get('status') in ('unavailable','no_results') and results[0]['mode']=='driving' and results[0]['route']['duration_minutes']>300
  results[0]['recommended']=not uncertain
  if uncertain and planning:planning['recommendation_reason']='铁路和航班本轮尚未取得合适结果；不能据此认定长途驾车更好，可更换车站或稍后重查。'
 from .personalization import advice
 from .transport_choices import publish
 result={'from_id':from_id,'to_id':to_id,'scope':region,'base_revision':state['revision'],'options':results,'ticket_query':ticket_result,'preference_advice':advice(brief),'route_planning':({k:v for k,v in planning.items() if k not in ('pairs','pools','reasons')} if planning else None)}
 if selectable:return publish(state,result)
 for number, option in enumerate(results,1):
  option.pop('option_id',None)
  option['number']=number
 result.pop('base_revision')
 return result

async def apply_journey(state,action):
 from .state import revise_trip
 a,b=action.get('from_id'),action.get('to_id')
 if action.get('action')=='compare':
  result=await compare(state,a,b)
  lines=[o.get('label',o['mode'])+'：'+((o.get('selected_service',{}).get('departure_time','')+'—'+o.get('selected_service',{}).get('arrival_time','')+' · ' if o.get('selected_service') else '距离暂估 ' if o.get('pending') else '地图估算 ')+str(o['route']['duration_minutes'])+' 分钟' if o.get('route') else o.get('error','待查询'))+'；方案ID '+o['option_id'] for o in result['options']]
  state['journey_options']=result
  for option in result['options']:options_cache[option['option_id']]['revision']=state['revision']+1
  state['messages'].append({'role':'assistant','text':'此段可选方案（请按标注区分查询班次与距离估算）：\n'+'\n'.join(lines),'engine':'交通比较'})
  return
 entry=options_cache.get(action.get('option_id'))
 if not entry or entry['sid']!=state['id'] or (entry.get('basis')!=__import__('backend.app.transport_choices',fromlist=['basis']).basis(state) if entry.get('basis') else entry['revision']!=state['revision']) or time.monotonic()-entry['created']>900:raise ValueError('交通方案已变化，请重新比较后选择')
 if entry['from_id']!=a or entry['to_id']!=b:raise ValueError('交通方案与所选路段不匹配')
 o=entry['option'];mode=o['mode']
 if not o.get('available'):raise ValueError('该方案暂不可用')
 ids=list(state['stop_ids']);i=ids.index(a)
 if b not in ids or ids.index(b)<=i:raise ValueError('当前两个节点不再相邻，请重新查询')
 from .transport_context import administrative
 end=ids.index(b)
 if any(not administrative(state['place_archive'][pid]) for pid in ids[i+1:end]):raise ValueError('当前两个节点不再相邻，请重新查询')
 if end>i+1:ids[i+1:end]=[];state['stop_ids']=ids
 day=state['stop_settings'].get(b,{}).get('day',1);settings={}
 if o.get('connection_plan'):
  from .airport_connections import apply_connection
  return await apply_connection(state,o,a,b,day)
 if mode in ('walking','driving','transit'):
  settings[b]={'transport':mode,'journey':None}
 else:
  chain=[]
  for index,p in enumerate(o['terminals']):
   pid=p['id'];state['place_archive'][pid]=p
   if pid not in (a,b):
    if pid in ids:raise ValueError('选定的车站或机场已在其他位置，请先调整节点位置后再选择方案')
    chain.append(pid)
   settings[pid]={'day':day,'kind':'station' if mode=='rail' else 'airport','minutes':o['wait_minutes'] if index==0 else 20,'source':'接驳等候预留，可修改','transport':'driving','journey':None}
  if a in settings:
   settings[a].pop('transport',None);settings[a].pop('journey',None)
   old=state['stop_settings'].get(a,{})
   if old.get('source')=='用户设置' and old.get('minutes') is not None:settings[a]['minutes']=old['minutes']
  departure,arrival=[p['id'] for p in o['terminals']]
  service=o.get('selected_service')
  if service:
   from datetime import datetime,timedelta
   before=(datetime.strptime(service['departure_time'],'%H:%M')-timedelta(minutes=o['wait_minutes']))
   settings[departure]['not_before']=before.strftime('%H:%M')
  journey={'mode':mode,'from_id':departure,'to_id':arrival,'minutes':o['route']['duration_minutes'],'pending':not bool(service),'source':o['route']['source'],'official_url':o['official_url']}
  if service:journey.update(service_id=service['id'],service_number=service['service_number'],departure_time=service['departure_time'],arrival_time=service['arrival_time'],date=service['date'])
  settings[arrival].update(transport=mode,journey=journey)
  if b!=arrival:settings[b]={'transport':'driving','journey':None}
  ids[i+1:i+1]=chain
 await revise_trip(state,state['profile'],ids,settings)

def timeline_endpoints(places, ids, index):
 a, b = places[ids[index-1]], places[ids[index]]
 if a.get('virtual') and not b.get('virtual'):
  from .transport_context import administrative
  a = next((places[pid] for pid in reversed(ids[:index]) if not places[pid].get('virtual')),
           a if administrative(a) else b)
 return a, b


async def timeline_route(state,ids,index,mode,route_getter=None):
 route_getter=route_getter or get_route
 places=state['place_archive'] if state.get('place_archive') else {p['id']:p for p in state['places']}
 a,b=timeline_endpoints(places,ids,index)
 if b.get('virtual'):
  return {'duration_s':0,'distance_m':0,'points':[],'mode':'rest','source':'自由节点，原地停留','buffer_minutes':0}
 if a['id']==b['id']:return {'duration_s':0,'distance_m':0,'points':[],'mode':'rest','source':'开始行程','buffer_minutes':0}
 journey=state.get('stop_settings',{}).get(b['id'],{}).get('journey')
 if mode in ('rail','flight'):
  if not journey or journey.get('from_id')!=a['id']:raise ProviderError('干线节点已变化，请重新比较铁路或飞机方案。','INVALID_JOURNEY')
  if journey.get('date') and journey['date']!=(state.get('planning_date') or state['profile'].get('date')):raise ProviderError('行程日期或所属天已修改，请重新查询该班次。','SERVICE_DATE_CHANGED')
  return {'duration_s':journey['minutes']*60,'distance_m':distance_m(a['location'],b['location']),'points':[a['location'],b['location']],'mode':mode,'source':journey['source']+(' · 班次待核实' if journey.get('pending',True) else ' · 查询时刻，尚未预订'),'pending':journey.get('pending',True),'scheduled_departure':journey.get('departure_time'),'service_number':journey.get('service_number'),'buffer_minutes':0}
 if distance_m(a['location'],b['location'])<20:return {'duration_s':0,'duration_minutes':0,'distance_m':0,'points':[a['location']],'mode':mode,'source':'同一地点，无需额外交通','buffer_minutes':0}
 if mode=='transit':return await transit_route(a,b,state['mode'])
 if scope(a,b)!='city':mode='driving'
 return await route_getter(a['location'],b['location'],mode,state['mode'])
