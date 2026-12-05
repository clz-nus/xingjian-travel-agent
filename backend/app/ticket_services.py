"""Rail via local 12306-mcp; flights retain the existing VariFlight provider."""
import asyncio,hashlib,json,math,re,sqlite3,time
from datetime import datetime,timedelta,timezone
import httpx
from .config import ROOT,setting,present

ENDPOINT='https://ai.variflight.com/servers/tripmatch/mcp'
SOURCE='飞常准 Tripmatch MCP'
TOOLS={'searchFlightsByDepArr':50,'getFlightPriceByCities':25}
_cache={};_locks={}
class TicketError(ValueError):pass

def enabled():return setting('VARIFLIGHT_TRIAL_ENABLED','false').lower()=='true' and present('VARIFLIGHT_API_KEY')
def now():return datetime.now(timezone(timedelta(hours=8)))

def usage(cost=0):
 path=ROOT/'data'/'traffic_usage.db';path.parent.mkdir(exist_ok=True,parents=True)
 key=hashlib.sha256(setting('VARIFLIGHT_API_KEY').encode()).hexdigest()[:20];day=now().date().isoformat()
 limit=max(0,min(int(setting('VARIFLIGHT_DAILY_POINT_LIMIT','200')),5000))
 with sqlite3.connect(path,timeout=10) as db:
  db.execute('CREATE TABLE IF NOT EXISTS usage(day TEXT,key TEXT,points INTEGER,PRIMARY KEY(day,key))')
  db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT points FROM usage WHERE day=? AND key=?',(day,key)).fetchone();spent=row[0] if row else 0
  total=db.execute('SELECT COALESCE(SUM(points),0) FROM usage WHERE key=?',(key,)).fetchone()[0]
  if cost and total+cost>5000:raise TicketError('已达到本项目每个试用 Key 的累计 5000 积分上限，停止查询；不会自动转为付费')
  if cost and spent+cost>limit:raise TicketError('已达到本项目当天的试用积分预算，停止查询；不会自动充值或切换付费服务')
  if cost:db.execute('INSERT OR REPLACE INTO usage VALUES (?,?,?)',(day,key,spent+cost))
 return {'local_daily_points':spent+cost,'daily_point_limit':limit,'local_total_points':total+cost,'total_point_limit':5000,'note':'仅统计本项目，不能代表平台剩余赠送额度；请使用未充值的试用账号'}

def status():
 return {'provider':'variflight','configured':present('VARIFLIGHT_API_KEY'),'trial_enabled':setting('VARIFLIGHT_TRIAL_ENABLED','false').lower()=='true',**(usage() if present('VARIFLIGHT_API_KEY') else {'local_daily_points':0,'daily_point_limit':int(setting('VARIFLIGHT_DAILY_POINT_LIMIT','200'))})}

def decode_response(response):
 if 'text/event-stream' in response.headers.get('content-type',''):
  values=[]
  for block in response.text.split('\n\n'):
   data='\n'.join(line[5:].strip() for line in block.splitlines() if line.startswith('data:'))
   if not data:continue
   try:values.append(json.loads(data))
   except ValueError:continue
  result=next((v for v in reversed(values) if isinstance(v,dict) and ('result' in v or 'error' in v)),None)
  if not result:raise TicketError('班次服务响应未完成，请稍后重试')
  return result
 return response.json()

async def rpc(client,method,params=None,rid=1):
 payload={'jsonrpc':'2.0','id':rid,'method':method}
 if params is not None:payload['params']=params
 try:
  response=await client.post(ENDPOINT,json=payload)
  if response.status_code in (401,403):raise TicketError('试用 Key 无效、赠送额度不足或账户受限；已停止查询，不进行充值')
  response.raise_for_status();data=decode_response(response)
 except (httpx.HTTPError,ValueError) as exc:
  if isinstance(exc,TicketError):raise
  raise TicketError('班次数据服务暂不可用，请稍后重试') from None
 if not isinstance(data,dict):raise TicketError('班次服务返回结构不完整')
 if data.get('error'):raise TicketError('班次服务拒绝了查询，请核对 Key 权限与查询参数')
 return data.get('result') or {}

async def call_tool(name,arguments):
 if name not in TOOLS:raise TicketError('不支持的交通查询工具')
 if not enabled():raise TicketError('尚未启用飞常准免费试用 Key')
 key=hashlib.sha256(setting('VARIFLIGHT_API_KEY').encode()).hexdigest()+name+json.dumps(arguments,sort_keys=True)
 async with _locks.setdefault(key,asyncio.Lock()):
  cached=_cache.get(key)
  if cached and time.monotonic()-cached[0]<600:return cached[1]
  headers={'Content-Type':'application/json','Accept':'application/json, text/event-stream','X-API-Key':setting('VARIFLIGHT_API_KEY'),'MCP-Protocol-Version':'2025-03-26'}
  async with httpx.AsyncClient(timeout=32,headers=headers) as client:
   await rpc(client,'initialize',{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'xingjian-travel','version':'0.9.0'}})
   # The provider documents a stateless Streamable HTTP endpoint.
   # Resolve the official tool schema: remote docs and npm 1.1 use different rail names.
   listed=await rpc(client,'tools/list',{},2)
   catalog={t.get('name'):t for t in listed.get('tools',[]) if isinstance(t,dict)}
   actual=name;params=dict(arguments)
   if name not in catalog:raise TicketError('数据源未提供该只读查询工具，已停止调用')
   usage(TOOLS[name])
   result=await rpc(client,'tools/call',{'name':actual,'arguments':params},3)
  if result.get('isError'):raise TicketError('班次提供方未完成查询，其他行程安排仍保留')
  data=result.get('structuredContent')
  if data is None:
   texts=[item.get('text','') for item in result.get('content',[]) if item.get('type')=='text']
   if not texts or any(t.startswith('Error executing tool') for t in texts):raise TicketError('班次提供方未返回可用结果')
   try:data=json.loads('\n'.join(texts))
   except ValueError:raise TicketError('提供方返回了非结构化摘要，未将其当作已核实班次') from None
  _cache[key]=(time.monotonic(),data)
  while len(_cache)>120:_cache.pop(next(iter(_cache)))
  return data

def rows(data):
 if isinstance(data,list):
  result=[]
  for item in data:
   if isinstance(item,dict):result.append(item)
  return result
 if not isinstance(data,dict):return []
 for key in ('trains','flights','tickets','flightInfo','list','rows','items','result','data','flightList','trainList','results','prices','flightPrices'):
  value=data.get(key)
  if isinstance(value,list):return rows(value)
  if isinstance(value,dict):
   nested=rows(value)
   if nested:return nested
 return [data] if any(k in data for k in ('trainNumber','train_number','trainCode','train_code','train_no','trainNo','station_train_code','flightNo','flight_no','FlightNo','fnum')) else []

def pick(row,*names):
 for name in names:
  v=row.get(name)
  if v is not None and v!='':return v
 return None

def number(value):
 try:
  n=float(str(value).replace('¥','').replace('￥','').replace(',',''));return n if math.isfinite(n) and n>=0 else None
 except (ValueError,TypeError):return None

def time_text(value):
 if value is None:return ''
 match=re.search(r'(?:T|\s|^)([0-2]\d:[0-5]\d)',str(value))
 return match[1] if match else ''

def duration_minutes(value):
 if value is None:return None
 text=str(value)
 if re.fullmatch(r'\d{1,3}:\d{2}',text):h,m=map(int,text.split(':'));return h*60+m
 if re.fullmatch(r'P(?:\d+D)?T.*',text):
  h=re.search(r'(\d+)H',text);m=re.search(r'(\d+)M',text);d=re.search(r'(\d+)D',text);return (int(d[1])*1440 if d else 0)+(int(h[1])*60 if h else 0)+(int(m[1]) if m else 0)
 h=re.search(r'(\d+)\s*(?:h|小时|时)',text,re.I);m=re.search(r'(\d+)\s*(?:m|分钟|分)',text,re.I)
 if h or m:return (int(h[1])*60 if h else 0)+(int(m[1]) if m else 0)
 return None

def normalize(data,mode,date):
 result=[];seen=set()
 for row in rows(data):
  no=pick(row,*(['train_no','trainNo','station_train_code','train_code','trainCode','train_number','trainNumber'] if mode=='rail' else ['flightNo','flight_no','FlightNo','fnum','flight_number']))
  dep=pick(row,'departure_station','departureStation','from_station_name','fromStation','from_station','departureName','depName','FlightDepAirport','dep_airport_name','departure')
  arr=pick(row,'arrival_station','arrivalStation','to_station_name','toStation','to_station','arrivalName','arrName','FlightArrAirport','arr_airport_name','arrival')
  start=time_text(pick(row,'departure_time','start_time','departureTime','dep_time','FlightScheduledDepTime','scheduled_departure','std','scheduledDepartureTime'))
  end=time_text(pick(row,'arrival_time','arrive_time','arrivalTime','arr_time','FlightScheduledArrTime','scheduled_arrival','sta','scheduledArrivalTime'))
  if not no or not start or not end:continue
  dep_date=str(pick(row,'departureDate','departure_date','train_date','FlightDate') or date)[:10]
  if dep_date!=date:continue
  length=duration_minutes(pick(row,'duration','run_time','duration_text','travel_time'))
  if length is None:
   a=sum(int(v)*n for v,n in zip(start.split(':'),(60,1)));b=sum(int(v)*n for v,n in zip(end.split(':'),(60,1)));length=(b-a)%1440
  if not length:continue
  identity=(mode,str(no),str(dep),str(arr),date,start)
  if identity in seen:continue
  seen.add(identity)
  prices=pick(row,'prices','seats','seat_prices','seatInfo')
  price=number(pick(row,'ticketPrice','price','min_price','minPrice','ticket_price','fare'))
  if price is None and isinstance(prices,list):
   known=[number(p.get('price')) for p in prices if isinstance(p,dict)];known=[n for n in known if n is not None];price=min(known) if known else None
  result.append({'id':hashlib.sha256(repr(identity).encode()).hexdigest()[:24],'mode':mode,'service_number':str(no),'from_name':str(dep or ''),'to_name':str(arr or ''),'date':date,'departure_time':start,'arrival_time':end,'duration_minutes':length,'price':price,'currency':'CNY','price_note':'单人参考票价，税费、儿童优惠和行李条件以承运人确认为准','seat_options':prices if isinstance(prices,(list,dict)) else [],'source':SOURCE,'queried_at':now().isoformat(),'live':True,'airline':pick(row,'airlineName','airline','FlightCompany'),'raw_from':pick(row,'dep','departure','from_station_code','FlightDepAirport','depAirport'),'raw_to':pick(row,'arr','arrival','to_station_code','FlightArrAirport','arrAirport')})
 return result

def rail_enabled():
 from .rail_mcp import enabled as rail_ready
 return rail_ready()

async def train_services(origin,destination,date):
 from .rail_mcp import train_services as query
 return await query(origin,destination,date)

def flight_enabled():
 from .flyai import selected,enabled as flyai_enabled
 return flyai_enabled() if selected() else enabled()

async def flight_services(origin_iata,destination_iata,date):
 from .flyai import selected,flight_services as flyai_flights
 if selected():return await flyai_flights(origin_iata,destination_iata,date)
 data=await call_tool('searchFlightsByDepArr',{'dep':origin_iata,'arr':destination_iata,'date':date,'limit':5,'offset':0,'detail':'full'})
 offers=normalize(data,'flight',date)
 # Flight prices are queried only when a timetable exists and the local trial budget permits it.
 if offers:
  cities={'PEK':'BJS','PKX':'BJS','PVG':'SHA'}
  try:
   quoted=rows(await call_tool('getFlightPriceByCities',{'dep_city':cities.get(origin_iata,origin_iata),'arr_city':cities.get(destination_iata,destination_iata),'dep_date':date}))
   for offer in offers:
    row=next((p for p in quoted if str(pick(p,'flightNo','flight_no','FlightNo','fnum') or '')==offer['service_number']),None)
    if not row:continue
    price=number(pick(row,'ticketPrice','price','min_price','minPrice','fare'))
    if price is not None:offer['price']=price
    offer['tax']=number(pick(row,'tax'));offer['fuel_surcharge']=number(pick(row,'oilfee','fuel_surcharge'))
  except TicketError:
   for offer in offers:offer['price_note']='时刻已返回；本次未取得可核实票价，未将未知价格写成 0'
 return offers

async def query_trip(state,options):
 from .flyai import selected as flyai_selected
 flight_provider='flyai' if flyai_selected() else 'variflight'
 p=state['profile'];date=p.get('date','');result={'provider':'12306-mcp+'+flight_provider,'source':'12306-mcp / '+('飞猪 FlyAI' if flight_provider=='flyai' else SOURCE),'status':'not_configured','offers':[],'queried_at':now().isoformat(),'message':'未配置免费试用 Key，当前仍是地图路线估算，未伪装成实时班次'}
 if not date:result.update(status='needs_date',message='已沿用你的同行人与偏好；查询真实车次 / 航班还需要本次出发日期');return result
 if not rail_enabled() and not flight_enabled():return result
 parsed=datetime.strptime(date,'%Y-%m-%d').date()
 if parsed<now().date():result.update(status='past_date',message='过去日期不用于查询当前在售票务，请修改本次出发日期');return result
 messages=[];jobs=[];rail_backups=[]
 if rail_enabled():
  if parsed<=now().date()+timedelta(days=14):
   pairs=[]
   for option in options:
    ts=option.get('terminals',[])
    if option.get('mode')=='rail' and option.get('available') and len(ts)==2:
     pair=tuple(t.get('terminal_name') or t['name'] for t in ts)
     if pair not in pairs:pairs.append(pair)
   jobs += [('rail',a,b) for a,b in pairs[:3]]
   rail_backups=[('rail',a,b) for a,b in pairs[3:6]]
  else:messages.append('铁路日期超出通常的预售窗口，未发起班次查询')
 pairs=[]
 for option in options:
  ts=option.get('terminals',[])
  if option.get('mode')=='flight' and option.get('available') and len(ts)==2:
   a,b=[t.get('iata') for t in ts]
   if a and b and (a,b) not in pairs:pairs.append((a,b))
 if pairs and not flight_enabled():messages.append('航班数据源尚未配置或启用，请在我的设置中配置飞猪 Key')
 if flight_enabled():jobs += [('flight',a,b) for a,b in pairs[:2]]
 async def query(job):
  mode,a,b=job
  try:
   offers=await asyncio.wait_for(train_services(a,b,date) if mode=='rail' else flight_services(a,b,date),timeout=15)
   return offers,None
  except asyncio.TimeoutError:return [],'查询超时，已停止等待本组数据'
  except TicketError as exc:return [],str(exc)
 values=await asyncio.gather(*(query(job) for job in jobs))
 if rail_backups and not any(offers for job,(offers,error) in zip(jobs,values) if job[0]=='rail'):
  extra=await asyncio.gather(*(query(job) for job in rail_backups))
  jobs+=rail_backups;values+=extra
 earliest=max(p.get('start_time','00:00'),now().strftime('%H:%M')) if parsed==now().date() else p.get('start_time','00:00')
 for (mode,a,b),(offers,error) in zip(jobs,values):
  offers=[o for o in offers if o.get('departure_time','')>=earliest]
  result['offers']+=offers
  provider='12306-mcp' if mode=='rail' else '飞猪' if flight_provider=='flyai' else '航班数据源'
  if error:messages.append(provider+'：'+a+' → '+b+'，'+error)
  elif not offers:messages.append(provider+'：'+a+' → '+b+' 在 '+date+' 未返回匹配'+('直达车次' if mode=='rail' else '直飞票源'))
 result['query_counts']={'rail':sum(j[0]=='rail' for j in jobs),'flight':sum(j[0]=='flight' for j in jobs)}
 if result['offers']:result.update(status='queried',message='已查询班次；铁路来自 12306-mcp，航班沿用原数据源。班次、余票和票价仍需出发前复核')
 else:result.update(status='unavailable' if messages else 'no_results',message='；'.join(messages) or '未查询到匹配班次，不代表一定没有线路')
 result['notes']=messages
 return result
