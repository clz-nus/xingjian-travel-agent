"""Frozen transport choices shared by cards, ordinal chat requests and plan mutations."""
import copy,hashlib,json,re,time,uuid
from .trip_brief import signature

latest={}

def basis(s):
 return signature({k:s.get(k) for k in ('branch_id','profile','trip_brief','stop_ids','stop_settings','transport_request')})

def publish(s,result,scope='leg'):
 from .journeys import options_cache
 result['base_revision']=s['revision']
 result['selection_scope']=scope;result['selection_basis']=basis(s);result['selection_created']=time.time();result['day']=(result.get('placement') or {}).get('day',s.get('active_day',1))
 for index,o in enumerate(result.get('options',[])):
  o['number']=index+1
  o['choice_key']=signature({'route':{k:o.get(k) for k in ('label','mode','access_mode','selected_service')},'placement':result.get('placement',{})})
  o['option_id']=o.get('option_id') or str(uuid.uuid4())
  options_cache[o['option_id']]={'sid':s['id'],'revision':s['revision'],
                                'from_id':result.get('from_id'),'to_id':result.get('to_id'),
                                'created':time.monotonic(),'basis':result['selection_basis'],
                                'scope':scope,'endpoints':copy.deepcopy(result.get('endpoints',[])),
                                'option':copy.deepcopy(o),'day':result['day'],
                                'placement':copy.deepcopy(result.get('placement',{}))}
 while len(options_cache)>200:options_cache.pop(next(iter(options_cache)))
 latest[s['id']]=copy.deepcopy(result)
 while len(latest)>120:latest.pop(next(iter(latest)))
 return result

def catalog(s):
 for result in (latest.get(s['id']),s.get('arrival_options'),s.get('journey_options')):
  if result and result.get('selection_basis')==basis(s) and 0<=time.time()-result.get('selection_created',0)<900:return result
 return None

def requested_choice(s,text):
 clauses=[c for c in re.split(r'[，,；;。]|而是|然后|同时|再帮我',text) if re.search(r'应用|采用|选用|选择|使用|就用|帮我选|(?:选|用)第?[一二三四五六七八九十两\d]+',c)]
 if clauses:text=clauses[-1].strip()
 if re.search(r'不要|不想|暂不|不应用|别用|取消应用',text):return None
 if re.search(r'餐厅|餐馆|午餐|晚餐|美食|酒店|景点|地点|节点|位置|偏好|日期|天数|时间|预算|人数',text) and not re.search(r'方案|交通|动车|高铁|航班|飞机',text):return None
 if not re.search(r'应用|采用|选用|选择|使用|帮我选|就用|(?:选|用)第?[一二三四五六七八九十两\d]+|用.{0,10}方案|确定.{0,8}方案',text):return None
 if not re.search(r'方案|交通|动车|高铁|飞机|航班|步行|公交|驾车|打车',text) and not re.search(r'(?:选|用)第?[一二三四五六七八九十两\d]+',text) and text.strip() not in ('应用','应用吧','就用这个','采用这个','采用'):return None
 result=catalog(s)
 if not result:return {'action':'select','option_id':'','message':'目前没有可应用的有效方案，请在交通安排中重新比较，再选择编号或点击应用。'}
 options=result.get('options',[]);match=re.search(r'(?:第\s*|方案\s*|选用\s*|选择\s*|用\s*|选\s*)([一二三四五六七八九十两\d]+)(?:\s*个|\s*种|\s*号)?',text)
 if match:
  word=match[1];n=int(word) if word.isdigit() else ({'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10}.get(word,0) if '十' not in word or word=='十' else (10 if word.startswith('十') else {'二':20,'三':30}.get(word[0],0))+{'一':1,'二':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}.get(word[-1],0))
  if n<1 or n>len(options):return {'action':'select','option_id':'','message':'没有这个编号，请按当前交通卡片的方案编号选择。'}
  chosen=options[n-1]
 else:
  focused=result.get('focused_option_id')
  if focused and re.search(r'这个|当前|应用$|应用吧$|采用$',text):return {'action':'select','option_id':focused,'message':''}
  mode='rail' if re.search('动车|高铁|铁路',text) else 'flight' if re.search('飞机|航空|航班',text) else 'driving' if re.search('驾车|打车|坐车',text) else 'walking' if '步行' in text else 'transit' if re.search('公交|地铁',text) else ''
  matching=[o for o in options if o.get('available') and (not mode or o['mode']==mode)]
  if re.search('推荐|优先',text):matching=[o for o in matching if o.get('recommended')]
  if len(matching)!=1:return {'action':'select','option_id':'','message':'请确认要应用的方案编号，例如“应用第一个方案”；当前有多个可选方案。'}
  chosen=matching[0]
 return {'action':'select','option_id':chosen.get('option_id',''),'message':''}

def restore_entry(s,option_id):
 from .journeys import options_cache
 entry=options_cache.get(option_id)
 if entry:return entry
 result=catalog(s)
 if not result:return None
 option=next((o for o in result.get('options',[]) if o.get('option_id')==option_id),None)
 if not option:return None
 age=time.time()-result['selection_created']
 entry={'sid':s['id'],'revision':s['revision'],'basis':result['selection_basis'],'scope':result.get('selection_scope','leg'),'from_id':result['from_id'],'to_id':result['to_id'],'option':copy.deepcopy(option),'endpoints':copy.deepcopy(result.get('endpoints',[])),'day':result.get('day',s['active_day']),'placement':copy.deepcopy(result.get('placement',{})),'created':time.monotonic()-age}
 options_cache[option_id]=entry
 return entry

async def apply_selected(s,option_id,from_id='',to_id='',record_message=True):
 from .journeys import options_cache,apply_journey
 entry=restore_entry(s,option_id)
 if not entry:raise ValueError('交通方案已过期，请重新比较后再应用。')
 if entry['sid']!=s['id'] or entry.get('basis')!=basis(s) or time.monotonic()-entry['created']>900:raise ValueError('行程或方案已变化，请重新比较后再应用。')
 if not entry['option'].get('available'):raise ValueError('该方案暂不可用，请选择其他方案。')
 if from_id and (from_id!=entry['from_id'] or to_id!=entry['to_id']):raise ValueError('方案与当前路段不匹配')
 candidate=copy.deepcopy(s);o=copy.deepcopy(entry['option'])
 if entry.get('scope')=='arrival':
  where=entry.get('placement') or {};day=where.get('day',entry.get('day',s['active_day']))
  segment_key=(s.get('transport_request') or {}).get('id') or 'outbound:'+entry['endpoints'][0]['city']+':'+entry['endpoints'][1]['city']
  previous=s.get('applied_arrivals',{}).get(segment_key,{})
  previous_key=segment_key
  if not previous:
   for key,record in s.get('applied_arrivals',{}).items():
    points=[(s['stop_settings'].get(pid,{}).get('kind'),s['place_archive'].get(pid,{}).get('city')) for pid in record.get('managed_ids',[])]
    if ('origin',entry['endpoints'][0]['city']) in points and ('end',entry['endpoints'][1]['city']) in points:previous=record;previous_key=key;break
  old_ids=set(previous.get('managed_ids',[]))
  candidate['stop_ids']=[pid for pid in candidate['stop_ids'] if pid not in old_ids]
  endpoints=copy.deepcopy(entry.get('endpoints') or [])
  if len(endpoints)!=2:raise ValueError('城市起终点已失效，请重新比较。')
  from .transport_context import administrative
  anchor=where.get('anchor_id','');position=where.get('position','start')
  mapping={};ids=[]
  for index,p in enumerate(endpoints):
   old=p['id'];p['id']='arrival:'+str(uuid.uuid4());mapping[old]=p['id'];p['name']+=' · '+('出发点' if index==0 else '抵达点')
   p['administrative_anchor']=True
   if index==0 and position=='after' and anchor in candidate['stop_ids'] and candidate['place_archive'][anchor].get('city','').removesuffix('市')==p.get('city','').removesuffix('市'):
    p['location']=candidate['place_archive'][anchor]['location'];p['virtual']=True
   p['description']='暂按城市中心定位，可在行程中替换为实际车站、酒店或其他地点。';p['suggested_minutes']=0
   candidate['place_archive'][p['id']]=p;ids.append(p['id'])
   candidate['stop_settings'][p['id']]={'day':day,'kind':'origin' if index==0 else 'end','minutes':0,'source':'城市交通范围，不是游玩节点','transport':'driving','not_before':(where.get('not_before') or None) if index==0 and where.get('time_explicit') else None,'note':p['name']}
  def remap(v):
   if isinstance(v,dict):return {k:remap(x) for k,x in v.items()}
   if isinstance(v,list):return [remap(x) for x in v]
   return mapping.get(v,v) if isinstance(v,str) else v
  # Repeated visits to the same station are different itinerary occurrences.
  atoms=list(o.get('terminals',[]))
  for side in (o.get('connection_plan') or {}).values():atoms += [n['place'] for n in side.get('nodes',[])]
  instances={}
  for p in atoms:
   if p['id'] in candidate['stop_ids'] and p['id'] not in mapping:instances[p['id']]='transit:'+str(uuid.uuid4())
  mapping.update(instances)
  o=remap(o)
  def instance_metadata(v):
   if isinstance(v,dict):
    old=next((k for k,new in instances.items() if v.get('id')==new),None)
    if old:v.update(original_place_id=old,details_loaded=True)
    for value in v.values():instance_metadata(value)
   elif isinstance(v,list):
    for item in v:instance_metadata(item)
  instance_metadata(o)
  same=[pid for pid in candidate['stop_ids'] if candidate['stop_settings'].get(pid,{}).get('day',1)==day]
  if anchor and anchor in candidate['stop_ids']:index=candidate['stop_ids'].index(anchor)+(0 if position=='before' else 1)
  elif position=='start':index=candidate['stop_ids'].index(same[0]) if same else next((i for i,pid in enumerate(candidate['stop_ids']) if candidate['stop_settings'].get(pid,{}).get('day',1)>day),len(candidate['stop_ids']))
  else:index=candidate['stop_ids'].index(same[-1])+1 if same else next((i for i,pid in enumerate(candidate['stop_ids']) if candidate['stop_settings'].get(pid,{}).get('day',1)>day),len(candidate['stop_ids']))
  candidate['stop_ids'][index:index]=ids
  candidate['active_day']=day
  candidate['trip_brief']['days']=max(candidate['trip_brief']['days'],day)
  token=str(uuid.uuid4());options_cache[token]={**entry,'option':o,'from_id':ids[0],'to_id':ids[1],'revision':candidate['revision'],'basis':basis(candidate),'created':time.monotonic()}
  await apply_journey(candidate,{'action':'apply','from_id':ids[0],'to_id':ids[1],'option_id':token})
  managed=[pid for pid in candidate['stop_ids'] if pid not in s['stop_ids'] or pid in ids]
  candidate.setdefault('applied_arrivals',{}).pop(previous_key,None)
  candidate['applied_arrivals'][segment_key]={'origin_city':endpoints[0]['city'],'destination_city':endpoints[1]['city'],'placement':where,'segment_key':segment_key,'choice_key':o['choice_key'],'label':o['label'],'managed_ids':managed,'day':day}
 else:
  await apply_journey(candidate,{'action':'apply','from_id':entry['from_id'],'to_id':entry['to_id'],'option_id':option_id})
 candidate['last_applied_transport']={'token':str(uuid.uuid4()),'label':o.get('label',o['mode']),'scope':entry.get('scope','leg'),'day':candidate['active_day'],'warning':entry.get('placement',{}).get('warning','')}
 if record_message:candidate['messages'].append({'role':'assistant','engine':'交通安排','text':'已应用「'+o.get('label',o['mode'])+'」，接驳节点、等候和行程时间已同步。'+('当前包含距离估算，实际班次仍需核实。' if o.get('pending') or o.get('connection_pending') else '')})
 s.clear();s.update(candidate)
 return candidate


def focus_choice(s,option_id):
 from .journeys import options_cache
 entry=restore_entry(s,option_id);result=catalog(s)
 if not entry or not result or entry['sid']!=s['id'] or entry.get('basis')!=basis(s):raise ValueError('讨论的方案已变化，请重新比较')
 result['focused_option_id']=option_id;latest[s['id']]=copy.deepcopy(result)
 return {'focused_option_id':option_id}
