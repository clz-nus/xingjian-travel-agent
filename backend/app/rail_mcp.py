"""Read-only local 12306-mcp adapter; no commercial key or paid fallback."""
import asyncio,copy,json,os,shutil,subprocess,time
from datetime import date,timedelta
from .config import ROOT,setting

SOURCE='12306-mcp · 12306 查询'
_cache={}
_gate=asyncio.Semaphore(2)
def enabled():return setting('RAIL_MCP_ENABLED','true').lower()=='true'
def status():
 return {'provider':'12306-mcp','enabled':enabled(),'installed':(ROOT/'services/rail/node_modules/12306-mcp/build/index.js').is_file(),'node_available':bool(shutil.which('node')),'requires_key':False}
def invoke(payload):
 from .ticket_services import TicketError
 script=ROOT/'services/rail/query.mjs';node=shutil.which('node')
 if not node or not status()['installed']:raise TicketError('12306-mcp 尚未安装，请在 services/rail 目录运行 npm ci --ignore-scripts')
 allowed={'PATH','SYSTEMROOT','WINDIR','TEMP','TMP','USERPROFILE','HOME','APPDATA','LOCALAPPDATA','NODE_EXTRA_CA_CERTS','HTTP_PROXY','HTTPS_PROXY','NO_PROXY'}
 env={k:v for k,v in os.environ.items() if k.upper() in allowed}
 try:
  result=subprocess.run([node,str(script)],input=json.dumps(payload,ensure_ascii=False)+'\n',text=True,encoding='utf-8',capture_output=True,timeout=22,cwd=ROOT/'services/rail',env=env,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
  data=json.loads(result.stdout.strip())
 except subprocess.TimeoutExpired:raise TicketError('12306 查询超时，请稍后重试；当前方案仍为待核实估算') from None
 except (OSError,ValueError):raise TicketError('12306-mcp 暂不可用，请检查网络后重试') from None
 if not data.get('ok'):raise TicketError('12306-mcp 查询失败，未将失败响应当作真实班次')
 return data

def normalize(rows,query_date):
 from .ticket_services import normalize as normalize_services,number
 prepared=[]
 for row in rows:
  # train_no is an internal ID; start_train_code is the passenger-facing D/G number.
  if not str(row.get('start_train_code','')).startswith(('D','G','C')):continue
  seats=[]
  for seat in row.get('prices') or []:
   num=str(seat.get('num',''));available=num in ('有','充足') or num.isdigit() and int(num)>0
   seats.append({'name':seat.get('seat_name',''),'price':number(seat.get('price')),'remaining':num,'available':available})
  sellable=[p['price'] for p in seats if p['available'] and p['price'] is not None]
  prepared.append({**row,'train_no':row['start_train_code'],'departure_station':row.get('from_station'),'arrival_station':row.get('to_station'),'departure_time':row.get('start_time'),'arrival_time':row.get('arrive_time'),'departureDate':row.get('start_date',query_date),'duration':row.get('lishi'),'seats':seats,'prices':seats,'price':min(sellable) if sellable else None})
 services=normalize_services(prepared,'rail',query_date)
 for service in services:
  service['source']=SOURCE;service['price_note']='12306 查询时参考票价与余票，尚未预订；出票前以 12306 为准'
  service['availability']='available' if any(p['available'] for p in service['seat_options']) else 'sold_out' if service['seat_options'] else 'unknown'
  # A sold-out seat price is not a currently purchasable minimum fare.
  known=[p['price'] for p in service['seat_options'] if p['available'] and p['price'] is not None]
  service['price']=min(known) if known else None
 return services

async def train_services(origin,destination,query_date):
 from .ticket_services import TicketError,now
 from .terminals import rail_name
 if not enabled():raise TicketError('铁路查询已暂停，当前仅保留路线估算')
 try:day=date.fromisoformat(query_date)
 except ValueError:raise TicketError('查询车次需要有效的出发日期') from None
 if not now().date()<=day<=now().date()+timedelta(days=14):raise TicketError('铁路日期超出可查询窗口，请选择未来 15 天内日期')
 a,b=rail_name(origin),rail_name(destination)
 if not a or not b:raise TicketError('查询车次需要实际出发站和到达站')
 key=(a,b,query_date)
 async with _gate:
  entry=_cache.get(key)
  if entry and time.monotonic()-entry[0]<300:return copy.deepcopy(entry[1])
  data=await asyncio.to_thread(invoke,{'origin':a,'destination':b,'date':query_date})
  offers=[o for o in normalize(data['rows'],query_date) if rail_name(o['from_name'])==a and rail_name(o['to_name'])==b]
  _cache[key]=(time.monotonic(),offers)
  while len(_cache)>120:_cache.pop(next(iter(_cache)))
  return copy.deepcopy(offers)
