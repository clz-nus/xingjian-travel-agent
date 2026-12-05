"""Fliggy FlyAI flight search using the pinned official CLI; no booking commands."""
import asyncio,copy,hashlib,json,os,re,shutil,subprocess,tempfile,time
from datetime import datetime,timedelta
from pathlib import Path
from urllib.parse import urlparse
from .config import ROOT,setting,present
SOURCE='飞猪 FlyAI'
_cache={}
_lock=asyncio.Semaphore(2)
CLI=ROOT/'services/flyai/node_modules/@fly-ai/flyai-cli/dist/flyai-bundle.cjs'
def selected():return setting('FLYAI_ENABLED','false').lower()=='true'
def enabled():return selected() and present('FLYAI_API_KEY')
def status():return {'enabled':selected(),'configured':present('FLYAI_API_KEY'),'installed':CLI.is_file(),'provider':'flyai'}
def safe_url(value):
 try:
  parsed=urlparse(str(value));host=parsed.hostname or ''
  return str(value) if parsed.scheme=='https' and any(host==d or host.endswith('.'+d) for d in ('fliggy.com','taobao.com','fly.ai','alitrip.com')) else ''
 except ValueError:return ''
def invoke(origin,destination,date):
 from .ticket_services import TicketError
 key=setting('FLYAI_API_KEY');node=shutil.which('node')
 if not enabled():raise TicketError('请先保存飞猪 API Key 并启用飞猪航班查询')
 if not node or not CLI.is_file():raise TicketError('飞猪官方客户端未安装，请在 services/flyai 运行 npm ci --ignore-scripts')
 allowed={'PATH','SYSTEMROOT','WINDIR','TEMP','TMP','APPDATA','LOCALAPPDATA','NODE_EXTRA_CA_CERTS','HTTP_PROXY','HTTPS_PROXY','NO_PROXY'}
 env={k:v for k,v in os.environ.items() if k.upper() in allowed}
 data=ROOT/'data';data.mkdir(exist_ok=True)
 # The official CLI reads ~/.flyai/config.json. Give it an isolated temporary
 # profile instead of putting secrets in arguments or altering the user's CLI config.
 with tempfile.TemporaryDirectory(prefix='flyai-',dir=data) as tmp:
  folder=Path(tmp)/'.flyai';folder.mkdir();cfg=folder/'config.json'
  cfg.write_text(json.dumps({'FLYAI_API_KEY':key}),encoding='utf-8')
  device=data/'flyai-device-id'
  if device.is_file():shutil.copyfile(device,folder/'device-id')
  env.update(HOME=tmp,USERPROFILE=tmp)
  args=[node,str(CLI),'search-flight','--origin',origin,'--destination',destination,'--dep-date',date,'--journey-type','1','--sort-type','6']
  try:
   result=subprocess.run(args,env=env,capture_output=True,text=True,encoding='utf-8',timeout=22,cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
   if (folder/'device-id').is_file() and not device.is_file():shutil.copyfile(folder/'device-id',device)
  except subprocess.TimeoutExpired:raise TicketError('飞猪查询超时，请稍后重试') from None
  except OSError:raise TicketError('飞猪客户端无法启动，请检查 Node.js 与依赖安装') from None
  if result.returncode:
   if '401' in result.stderr or '403' in result.stderr:raise TicketError('飞猪 Key 无效、未实名、额度不足或权限受限，请检查飞猪控制台')
   raise TicketError('飞猪查询失败，请稍后重试；未切换到其他收费数据源')
  try:payload=json.loads(result.stdout)
  except ValueError:raise TicketError('飞猪未返回可读取的结构化结果') from None
  if isinstance(payload,dict) and payload.get('status') in (1,'1') and re.search(r'暂无.*票源|未查询到.*航班|暂无.*航班|没有.*航班',str(payload.get('message',''))):
   return {'status':0,'data':{'itemList':[]},'systemMessage':'飞猪本次未返回匹配票源，不代表该线路一定没有航班'}
  if not isinstance(payload,dict) or payload.get('status') not in (0,'0'):raise TicketError('飞猪未完成航班查询，请检查账号权限与出发日期')
  return payload

def normalize(payload,origin,destination,date):
 from .ticket_services import normalize as services
 rows=[];links={}
 data=payload.get('data')
 if not isinstance(data,dict) or not isinstance(data.get('itemList'),list):
  from .ticket_services import TicketError
  raise TicketError('飞猪返回的航班列表结构不完整，请稍后重试')
 for item in data['itemList']:
  if not isinstance(item,dict):continue
  for journey in item.get('journeys') or []:
   segments=journey.get('segments') or []
   # Existing itinerary choices represent one direct airport-to-airport leg.
   if len(segments)!=1:continue
   segment=segments[0]
   if segment.get('depStationCode')!=origin or segment.get('arrStationCode')!=destination:continue
   try:
    start=datetime.fromisoformat(segment['depDateTime']);end=datetime.fromisoformat(segment['arrDateTime'])
   except (ValueError,KeyError,TypeError):continue
   if start.date().isoformat()!=date or end<=start:continue
   no=segment.get('marketingTransportNo');length=round((end-start).total_seconds()/60)
   if not no:continue
   rows.append({'flightNo':no,'departureName':segment.get('depStationName') or origin,'arrivalName':segment.get('arrStationName') or destination,'departure_time':start.strftime('%H:%M'),'arrival_time':end.strftime('%H:%M'),'departureDate':date,'duration':f'{length//60}:{length%60:02d}','price':item.get('adultPrice'),'dep':origin,'arr':destination,'airline':segment.get('marketingTransportName')})
   links.setdefault((str(no),start.strftime('%H:%M')),{'booking_url':safe_url(item.get('jumpUrl')),'arrival_date':end.date().isoformat()})
 result=services(rows,'flight',date)
 for service in result:
  service.update(source=SOURCE,**links.get((service['service_number'],service['departure_time']),{}))
  service['price_note']='飞猪查询时成人参考价；税费、行李及退改规则请在详情页核实，尚未预订'
  hint=payload.get('systemMessage')
  if isinstance(hint,str):service['platform_hint']=hint[:500].replace(setting('FLYAI_API_KEY') or '\x00','[已隐藏]')
 return result

async def flight_services(origin,destination,date):
 from .ticket_services import TicketError,now
 try:day=datetime.strptime(date,'%Y-%m-%d').date()
 except ValueError:raise TicketError('飞猪查询需要有效出发日期') from None
 if day<now().date():raise TicketError('请用今天或未来的出发日期查询航班')
 if not enabled():raise TicketError('请先配置并启用飞猪 API Key')
 key=(hashlib.sha256(setting('FLYAI_API_KEY').encode()).hexdigest(),origin,destination,date)
 async with _lock:
  cached=_cache.get(key)
  if cached and time.monotonic()-cached[0]<300:return copy.deepcopy(cached[1])
  payload=await asyncio.to_thread(invoke,origin,destination,date)
  result=normalize(payload,origin,destination,date)
  _cache[key]=(time.monotonic(),result)
  while len(_cache)>100:_cache.pop(next(iter(_cache)))
  return copy.deepcopy(result)
