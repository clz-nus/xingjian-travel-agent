"""Model proposes grounded terminal combinations; providers verify every timetable."""
import asyncio,copy,hashlib,json,re,time
import httpx
from .config import model_key,model_base,setting
from .providers import search_places,distance_m,ProviderError
_cache={}

async def ask(system,payload):
 if not model_key():return None
 async with httpx.AsyncClient(timeout=9) as client:
  r=await client.post(model_base().rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+model_key()},json={'model':setting('LLM_MODEL','gpt-4.1-mini'),'response_format':{'type':'json_object'},'max_tokens':650,'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}]})
  r.raise_for_status();return json.loads(r.json()['choices'][0]['message']['content'])

async def prepare(state,a,b,modes,searcher=None):
 searcher=searcher or search_places
 from .terminals import terminal,canonical,unique_terminals,identity,nearby_airports
 pools={};errors=[]
 async def load(point,mode):
  if terminal(point,mode):return [canonical(point,mode)]
  query='高铁站' if mode=='rail' else '机场'
  found=await searcher(query,point.get('city') or state['profile']['city'],state['mode'])
  if mode=='rail' and state['mode']=='live' and len(unique_terminals(found,mode))<3:
   # Different POI keywords expose different stations; do not assume the nearest
   # downtown station carries the long-distance services.
   try:found+=await searcher('火车站',point.get('city') or '',state['mode'])
   except (ProviderError,ValueError):pass
  from .transport_geography import near_terminal
  items=[p for p in unique_terminals(found,mode) if near_terminal(point,p,mode)]
  if mode=='flight' and state['mode']=='live':
   try:items=unique_terminals(items+await nearby_airports(point,state['mode']),mode)
   except (ProviderError,ValueError):pass
  explicit_regions=' '.join(str(state['profile'].get(k,'')) for k in ('origin_city','city'))
  if mode=='flight' and not re.search('香港|澳门|台湾',explicit_regions):
   items=[p for p in items if p.get('iata') not in ('HKG','MFM','TPE','TSA','KHH','RMQ') and not re.search('香港|澳门|台湾',p.get('city','')+p.get('name',''))]
  items=[p for p in items if near_terminal(point,p,mode)]
  return sorted(items,key=lambda p:distance_m(point['location'],p['location']))[:6]
 jobs=[(mode,side,point) for mode in modes if mode in ('rail','flight') for side,point in (('from',a),('to',b))]
 values=await asyncio.gather(*(load(p,m) for m,side,p in jobs),return_exceptions=True)
 for (mode,side,p),value in zip(jobs,values):
  if isinstance(value,Exception):errors.append(mode+'：候选站点获取未完成');value=[]
  pools.setdefault(mode,{})[side]=value
 choices={}
 for mode,pool in pools.items():
  pairs=[(x,y) for x in pool.get('from',[]) for y in pool.get('to',[]) if identity(x,mode)!=identity(y,mode)]
  pairs.sort(key=lambda v:distance_m(a['location'],v[0]['location'])+distance_m(v[1]['location'],b['location']))
  # Include all destination hubs before spending the query budget on alternatives
  # at the same small station.
  chosen=[];seen_to=set()
  for x,y in pairs:
   key=identity(y,mode)
   if key not in seen_to:chosen.append((x,y));seen_to.add(key)
  chosen += [p for p in pairs if p not in chosen]
  choices[mode]=chosen
 result={'source':'规则备用规划','summary':'根据真实候选车站、周边机场和接驳距离编排，逐段核实班次。','pools':pools,'pairs':choices,'reasons':{},'errors':errors,'model_used':False,'version':3}
 if state['mode']!='live':return result
 payload={'origin':{k:a.get(k) for k in ('name','city','location')},'destination':{k:b.get(k) for k in ('name','city','location')},'profile':state['profile'],'preferences':state['trip_brief'],'terminals':{mode:{side:[{k:p.get(k) for k in ('id','name','city','iata','location')} for p in items] for side,items in pool.items()} for mode,pool in pools.items()}}
 key=hashlib.sha256(json.dumps({k:v for k,v in payload.items() if k!='profile'},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
 cached=_cache.get(key)
 if cached and time.monotonic()-cached[0]<300:
  response=cached[1]
 else:
  try:
   response=await ask('你是旅行交通规划师。先根据出发地点、目标地点、日期、最早出发时间、同行人与偏好规划交通搜索策略，不是只判断两市是否直飞。必须考虑长途主站、周边城市机场、动车+飞机、驾车+飞机的门到门接驳与换乘负担。只能从提供的候选站点ID中选择，不得编造车次、航班、票价或假定有直达。请输出 JSON {"summary":"简短规划思路","rail_pairs":[{"from_id":"候选ID","to_id":"候选ID","reason":"为什么查询这组站点"}],"flight_pairs":[同上]}。铁路最多3组、航空最多2组，避免只查询同一个近市中心车站，优先覆盖长途主站及合理周边机场。无直达时优先改查其他主站或空铁/地面接驳组合。不要假定跨境通行条件。模型只负责提议，实际班次由工具验证。',payload)
   if response:_cache[key]=(time.monotonic(),response)
  except (httpx.HTTPError,ValueError,KeyError,TypeError):response=None
 if not isinstance(response,dict):
  result['errors'].append('模型交通编排暂不可用，已采用候选站点规划并继续查询真实班次');return result
 for mode in choices:
  known_from={p['id']:p for p in pools[mode].get('from',[])};known_to={p['id']:p for p in pools[mode].get('to',[])};selected=[]
  raw_pairs=response.get(mode+'_pairs')
  for item in raw_pairs if isinstance(raw_pairs,list) else []:
   if not isinstance(item,dict):continue
   x=known_from.get(item.get('from_id'));y=known_to.get(item.get('to_id'))
   if not x or not y or identity(x,mode)==identity(y,mode):continue
   if (x,y) not in selected:selected.append((x,y));result['reasons'][x['id']+'|'+y['id']]='候选终点距目的地约 '+str(round(distance_m(b['location'],y['location'])/1000))+' 公里，具体可行性以班次和接驳核验为准'
  if selected:result['pairs'][mode]=selected+[p for p in choices[mode] if p not in selected]
  # Prefer a destination-local terminal to a neighbouring-city detour, even if
  # the model proposes the detour first. Coordinates, not model prose, decide.
  ordered=result['pairs'][mode]
  ordered.sort(key=lambda pair:(distance_m(b['location'],pair[1]['location'])>60000,distance_m(a['location'],pair[0]['location'])>60000))
 result.update(source='模型编排 + 地理范围校验',summary='围绕 '+a['city']+' 与 '+b['city']+' 的实际车站和合理周边机场编排；先核实直达及短接驳，排除远距离绕行。',model_used=True)
 while len(_cache)>60:_cache.pop(next(iter(_cache)))
 return result


def query_pairs(pairs,limit=6):
 from .terminals import identity
 chosen=[];seen_from=set();seen_to=set();remaining=list(enumerate(pairs))
 while remaining and len(chosen)<limit:
  position,pair=min(remaining,key=lambda row:(-(2*(identity(row[1][0],'rail') not in seen_from)+(identity(row[1][1],'rail') not in seen_to)),row[0]))
  remaining.remove((position,pair));chosen.append(pair)
  seen_from.add(identity(pair[0],'rail'));seen_to.add(identity(pair[1],'rail'))
 return chosen

async def rank(state,planning,options):
 # One model call proposes searches. Deterministic checks make the final
 # shortlist from provider facts, so an extra model cannot invent connections.
 dated=state['mode']=='live' and bool(state['profile'].get('date'))
 usable=[o for o in options if o.get('available') and (o['mode'] in ('driving','walking','transit') or o.get('selected_service') and not o.get('connection_pending') or not dated)]
 def duration(o):return (o.get('total_duration_range') or [None])[0] or (o.get('route') or {}).get('duration_minutes') or 100000
 direct=[o for o in usable if o['mode']=='rail' and o.get('selected_service')]
 baseline=min([duration(o) for o in direct] or [duration(o) for o in usable if o['mode']=='driving'] or [100000])
 usable=[o for o in usable if o['mode']!='flight' or duration(o)<=max(baseline*1.35,baseline+90)]
 usable.sort(key=lambda o:(0 if o.get('selected_service') else 1,-o.get('preference_score',0),duration(o),o.get('selected_service',{}).get('price') or 100000))
 counts={};chosen=[]
 for option in usable:
  mode=option['mode'];limit=2 if mode in ('rail','flight') else 1
  if counts.get(mode,0)>=limit:continue
  # Collapse multiple ground-access variants of the same flight.
  service=option.get('selected_service')
  if service and any(x.get('selected_service',{}).get('id')==service.get('id',service.get('service_number','')) for x in chosen):continue
  chosen.append(option);counts[mode]=counts.get(mode,0)+1
  if len(chosen)==5:break
 planning['recommendation_reason']='仅展示通过地理与时间校验的 '+str(len(chosen))+' 个方案；优先已核实班次，并比较两端接驳与候车的全程耗时。'
 planning['discarded_count']=len(options)-len(chosen)
 return chosen
