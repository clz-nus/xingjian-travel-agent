"""Read-only web search adapters. Pages are evidence, never agent instructions."""
import asyncio,copy,hashlib,html,ipaddress,re,time
from datetime import datetime,timezone
from urllib.parse import urlsplit,urlunsplit
import httpx
from pydantic import BaseModel,Field
from .config import setting,present

_cache={}
_inflight={}

class WebSearchRequest(BaseModel):
 query:str=Field(min_length=2,max_length=300)
 max_results:int=Field(default=6,ge=1,le=8)
 time_range:str=Field(default='',pattern=r'^(|day|week|month|year)$')


def status():
 provider=setting('WEB_SEARCH_PROVIDER','tavily').lower()
 configured=present('TAVILY_API_KEY') if provider=='tavily' else present('SEARXNG_BASE_URL') if provider=='searxng' else False
 return {'provider':provider,'configured':configured,'search_depth':'basic','max_queries_per_turn':2}


def safe_url(value):
 try:
  u=urlsplit(str(value));host=u.hostname or ''
  if u.scheme not in ('https','http') or not host or u.username or u.password or host.lower() in ('localhost','localhost.localdomain') or host.endswith('.local'):return ''
  try:
   if not ipaddress.ip_address(host).is_global:return ''
  except ValueError:pass
  return urlunsplit((u.scheme,u.netloc,u.path,u.query,''))
 except ValueError:return ''


def clean(value,limit):
 return re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]*>',' ',str(value or '')))).strip()[:limit]


async def search_web(request):
 request=WebSearchRequest.model_validate(request)
 config=status();provider=config['provider'];stamp=datetime.now(timezone.utc).isoformat()
 result={'query':request.query,'provider':provider,'queried_at':stamp,'status':'unavailable','sources':[],'message':''}
 if not config['configured']:
  result['message']='网页搜索尚未配置：请在我的 → 设置中填写 Tavily Key，或在本地配置自建 SearXNG。';return result
 identity=setting('TAVILY_API_KEY') if provider=='tavily' else setting('SEARXNG_BASE_URL')
 key=hashlib.sha256((provider+identity+request.model_dump_json()).encode()).hexdigest()
 cached=_cache.get(key)
 if cached and time.monotonic()-cached[0]<600:return copy.deepcopy(cached[1])
 async def fetch():
  try:
   async with httpx.AsyncClient(timeout=8,follow_redirects=False) as client:
    if provider=='tavily':
     body={'query':request.query,'search_depth':'basic','auto_parameters':False,'topic':'general','max_results':request.max_results,'include_answer':False,'include_raw_content':False,'include_images':False}
     if request.time_range:body['time_range']=request.time_range
     response=await client.post('https://api.tavily.com/search',headers={'Authorization':'Bearer '+identity},json=body)
    else:
     base=identity.rstrip('/');u=urlsplit(base)
     if u.scheme not in ('http','https') or not u.hostname or u.username or u.password:raise ValueError('Invalid configured search URL')
     params={'q':request.query,'format':'json','language':'zh-CN','safesearch':1}
     if request.time_range:params['time_range']='month' if request.time_range=='week' else request.time_range
     response=await client.get(base+'/search',params=params)
    if response.status_code in (401,403):result['message']='网页搜索认证未通过，请检查 Key 或 SearXNG 的 JSON 搜索权限。';return result
    if response.status_code in (429,432,433):result['message']='网页搜索额度或频率受限，请稍后重试；未切换到其他收费服务。';return result
    response.raise_for_status();data=response.json()
    if not isinstance(data,dict) or not isinstance(data.get('results'),list):raise ValueError('Invalid search response')
    seen=set()
    for row in data['results']:
     if not isinstance(row,dict):continue
     url=safe_url(row.get('url',''));snippet=clean(row.get('content') or row.get('snippet'),1200)
     if not url or url in seen or not snippet:continue
     seen.add(url);result['sources'].append({'id':'W'+hashlib.sha256(request.query.encode()).hexdigest()[:6]+'-'+str(len(result['sources'])+1),'title':clean(row.get('title'),160) or urlsplit(url).hostname,'url':url,'snippet':snippet,'published_date':clean(row.get('published_date'),60),'site':urlsplit(url).hostname})
     if len(result['sources'])>=request.max_results:break
    result.update(status='ok' if result['sources'] else 'empty',message='' if result['sources'] else '这次未找到可用的网页资料，可以换个说法再查。')
    _cache[key]=(time.monotonic(),copy.deepcopy(result))
    if len(_cache)>128:_cache.pop(next(iter(_cache)))
    return result
  except (httpx.HTTPError,ValueError,TypeError):
   result['message']='网页搜索暂时未完成，未把网络错误当作搜索结果。';return result
 task=_inflight.get(key)
 if task is None or task.done():task=asyncio.create_task(fetch());_inflight[key]=task
 try:return copy.deepcopy(await asyncio.shield(task))
 finally:
  if task.done() and _inflight.get(key) is task:_inflight.pop(key,None)
