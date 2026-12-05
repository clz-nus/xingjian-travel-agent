"""Validate whole transport terminals and collapse entrances / platform aliases."""
import asyncio,copy,json,re
from pathlib import Path
from .providers import distance_m,search_places
ROOT=Path(__file__).resolve().parents[1]/'resources'
RAIL=json.loads((ROOT/'rail_stations.json').read_text(encoding='utf-8'))['stations']
AIRPORTS=json.loads((ROOT/'airports.json').read_text(encoding='utf-8'))['airports']

BAD_RAIL=r'公交|巴士|地铁|轻轨|汽车站|长途客运|停车|出入口|进站口|出站口|售票|候车室|候车厅|广场|建设中|规划中|停用|接客|上车点|派出所|便利店|酒店|餐厅'
BAD_AIR=r'公交|巴士|地铁|机场快线|大巴|专线|停车|售票|航空公司|货运|物流|派出所|酒店|餐厅|便利店|军用|建设中|规划中|停用|废弃'

def rail_name(name):
 name=re.sub(r'[（(].*?[)）]','',name).strip()
 for suffix in ('火车站','高铁站','铁路站','车站','站'):
  if name.endswith(suffix):
   candidate=name[:-len(suffix)]
   if candidate in RAIL:return candidate
 return name if name in RAIL else re.sub(r'(?:火车站|高铁站|站)$','',name)

def airport_record(place):
 loc=place.get('location')
 if not loc:return None
 closest=min(AIRPORTS,key=lambda a:distance_m(loc,a['location']))
 return closest if distance_m(loc,closest['location'])<15000 else None

def terminal(place,mode):
 name=place.get('name','');category=place.get('category','');code=place.get('type_code','')
 if mode=='rail':
  if re.search(BAD_RAIL,name+' '+category):return False
  return str(code).startswith('1502') or any(w in category for w in ('火车站','铁路客运','高铁站')) or (rail_name(name) in RAIL and name.endswith(('站','火车站','高铁站')))
 if re.search(BAD_AIR,name+' '+category):return False
 return str(code).startswith('1501') or any(w in category for w in ('飞机场','民用机场','航站楼')) or bool(re.search(r'机场(?:T\d+航站楼|\d+号航站楼|航站楼)?$',name))

def identity(place,mode):
 if mode=='rail':
  base=rail_name(place['name']);record=RAIL.get(base)
  return 'rail:'+(record['code'] if record else base)
 record=airport_record(place)
 if record:return 'airport:'+record['iata']
 return 'airport:'+re.sub(r'(?:[Tt]\d+|[一二三四五六七八九\d]+号)?航站楼.*$','',place['name'])

def canonical(place,mode):
 p=copy.deepcopy(place);p['terminal_key']=identity(p,mode)
 if mode=='rail':
  base=rail_name(p['name']);record=RAIL.get(base)
  if record:p.update(rail_station_name=base,rail_station_code=record['code'],terminal_name=base+'站')
 else:
  record=airport_record(p)
  if record:p.update(iata=record['iata'])
 p.setdefault('terminal_name',p['name'])
 return p

def unique_terminals(places,mode):
 groups={}
 for p in places:
  if not terminal(p,mode):continue
  p=canonical(p,mode);key=p['terminal_key']
  score=(100 if p.get('type_code') in ('150200','150100') else 0)+(30 if p['name']==p['terminal_name'] else 0)-len(p['name'])-(15 if '航站楼' in p['name'] else 0)
  if key not in groups or score>groups[key][0]:groups[key]=(score,p)
 return [p for _,p in groups.values()]

async def nearby_airports(anchor,mode):
 """When a city has no airport, look near at most two nearby registered airports."""
 registry=sorted(AIRPORTS,key=lambda a:distance_m(anchor['location'],a['location']))
 records=[a for a in registry if distance_m(anchor['location'],a['location'])<160000][:2]
 values=await asyncio.gather(*(search_places('机场',anchor.get('city') or '',mode,r['location'],5000) for r in records),return_exceptions=True)
 results=[]
 for found in values:
  if isinstance(found,Exception):continue
  for p in unique_terminals(found,'flight'):
   p['connection_note']='位于周边城市机场，需另计跨市接驳，不能视作本市直飞出发点'
   results.append(p)
 return unique_terminals(results,'flight')

def unique_options(options):
 seen=set();out=[]
 for option in options:
  if not option.get('available') or not option.get('terminals'):out.append(option);continue
  key=(option['mode'],*(identity(p,option['mode']) for p in option['terminals']))
  if key in seen:continue
  seen.add(key);out.append(option)
 return out
