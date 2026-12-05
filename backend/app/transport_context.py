"""Resolve transport direction and placement independently of the trip's destination."""
import re,uuid
from datetime import date,datetime,timedelta,timezone

NON_ACTIVITY={'station','airport','origin','end'}
def administrative(p):
 return bool(p.get('administrative_anchor') or re.search(r'城市中心|行政区划|行政地名|区县级地名|市级地名|省级地名',p.get('category','')) or str(p.get('type_code','')).startswith('1901'))

def area(value):return re.sub(r'市$','',value or '')
def regular_ids(s):
 managed={pid for r in s.get('applied_arrivals',{}).values() for pid in r.get('managed_ids',[])}
 return [pid for pid in s['stop_ids'] if pid not in managed and not administrative(s['place_archive'][pid]) and s['stop_settings'].get(pid,{}).get('kind','visit') not in NON_ACTIVITY]

def number(text):
 if text.isdigit():return int(text)
 units={'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
 if '十' in text:
  a,b=text.split('十',1);return (units.get(a,1)*10)+units.get(b,0)
 return units.get(text,0)

def requested_transport(s,text):
 from .cities import city_roles
 roles=city_roles(text);origin=roles.get('origin_city','');destination=roles.get('city','')
 from .offline_interpreter import stay_request
 stay=stay_request(s,text)
 scope_text=text
 returning=bool(re.search(r'返程|回程|返回|回去|回到|回[\u4e00-\u9fff]{2,8}',text))
 if returning:
  if re.search(r'不回|不返|取消返程|暂不返',text):return None
  clauses=re.split(r'[，,；;。]|然后',text)
  scope_text=next((c for c in reversed(clauses) if re.search(r'返程|回程|返回|回去|回到|回[\u4e00-\u9fff]{2,8}',c)),text)
  # A stay city and a return destination are separate roles. Later return
  # clauses must not inherit the earlier "在深圳玩" destination.
  return_roles=city_roles(scope_text)
  origin=return_roles.get('origin_city','')
  destination=return_roles.get('city','') if origin else ''
  if not destination:
   m=re.search(r'(?:回到|返回|回(?!程|去|家)|返程到|返程至)\s*([\u4e00-\u9fff]{2,8}?)(?=市?[，,。；;\s]|市?$|的交通|的方案|怎么|能|帮|安排|第)',scope_text)
   if m:destination=m[1]
  if any(destination.startswith(word) for word in ('酒店','住处','住宿','宾馆')):return None
  if not origin:origin=stay['city'] or s['profile'].get('city','')

 if not origin or not destination:
  m=re.search(r'(?:从|由)\s*([\u4e00-\u9fff]{2,10}?)\s*(?:出发)?\s*(?:回到|返回|回(?!程|去|家)|返程到|返程至)\s*([\u4e00-\u9fff]{2,10}?)(?=市?[，,。；;\s]|市?$|旅游|游玩|玩|的|第|方案|交通)',text)
  if m:origin,destination=m[1],m[2]
 if returning and not destination:
  m=re.search(r'(?:回到|返回|回(?!程|去|家)|返程到|返程至)\s*([\u4e00-\u9fff]{2,8}?)(?=市?[，,。；;\s]|市?$|的交通|的方案|怎么|第)',text)
  if m:destination=m[1]
  elif re.search('返程|回程|回家|回去|回到|返回',text):destination=s['profile'].get('origin_city','')
 if not origin and destination:origin=s['profile'].get('city','')
 if not origin or not destination or area(origin)==area(destination):return None
 ids=regular_ids(s);local=[pid for pid in ids if area(s['place_archive'][pid].get('city'))==area(origin)]
 # With visits already in the departure city, this is a subsequent leg, not a new holiday destination.
 subsequent=bool(local) or returning
 if not subsequent:return None
 purpose='return' if returning else 'transfer'
 previous=s.get('transport_request') or {}
 request_id=previous.get('id') if previous.get('purpose')==purpose and area(previous.get('origin_city'))==area(origin) and area(previous.get('destination_city'))==area(destination) and not re.search('再来一次|另外一段',text) else str(uuid.uuid4())
 last=max([stay.get('days') or s['trip_brief']['days'],*[s['stop_settings'].get(pid,{}).get('day',1) for pid in local]])
 day=previous['day'] if request_id==previous.get('id') and previous.get('day_explicit') else last if purpose=='return' else max([s.get('active_day',1),*[s['stop_settings'].get(pid,{}).get('day',1) for pid in local]])
 explicit=re.search(r'第\s*([一二三四五六七八九十两\d]+)\s*天',scope_text)
 if explicit:day=number(explicit[1])
 elif re.search('最后一天|最后1天|末日',scope_text):day=last
 elif re.search('当天|同一天',scope_text):day=s['active_day']
 exact=re.search(r'(\d{4})[-/](\d{1,2})[-/](\d{1,2})',scope_text)
 start=s['profile'].get('date','');when=''
 if exact:when=date(*map(int,exact.groups())).isoformat()
 else:
  m=re.search(r'(\d{1,2})月(\d{1,2})[日号]?',scope_text)
  if m:when=date(int(start[:4]) if start else datetime.now(timezone(timedelta(hours=8))).year,int(m[1]),int(m[2])).isoformat()
 if not when and re.search('今天|明天|后天',scope_text):
  offset=2 if '后天' in scope_text else 1 if '明天' in scope_text else 0
  when=(datetime.now(timezone(timedelta(hours=8))).date()+timedelta(days=offset)).isoformat()
 if when and start:day=(date.fromisoformat(when)-date.fromisoformat(start)).days+1
 if day<1 or day>14:raise ValueError('这段交通的日期超出当前行程可安排范围，请检查行程开始日期或指定第 1–14 天')
 position='after';anchor=''
 for pid in sorted(ids,key=lambda pid:len(s['place_archive'][pid]['name']),reverse=True):
  name=s['place_archive'][pid]['name']
  if name and name in scope_text:
   tail=scope_text.split(name,1)[1][:8]
   if re.search('之前|前面|前',tail):position='before';anchor=pid
   elif re.search('之后|结束后|后面|后',tail):position='after';anchor=pid
   if anchor:
    if not explicit and not when:day=s['stop_settings'].get(pid,{}).get('day',1)
    break
 if not anchor:
  same=[pid for pid in local if s['stop_settings'].get(pid,{}).get('day',1)==day]
  if same:anchor=same[-1]
  else:
   same=[pid for pid in ids if s['stop_settings'].get(pid,{}).get('day',1)==day]
   anchor=same[-1] if same else ''
 if re.search('当天开头|当天开始|早上先|先回|先返回',scope_text):position='start';anchor=''
 clock='';m=re.search(r'(\d{1,2}):([0-5]\d)',scope_text)
 if m:clock=f'{int(m[1]):02d}:{m[2]}'
 else:
  m=re.search(r'(早上|上午|中午|下午|晚上|夜里)?\s*([一二三四五六七八九十两\d]+)点(半)?',scope_text)
  if m:
   hour=number(m[2]);hour+=12 if m[1] in ('下午','晚上','夜里') and hour<12 else 0
   clock=f'{hour:02d}:{"30" if m[3] else "00"}'
 if not clock and not re.search('明早|早上|上午|早晨|中午|下午|晚上|夜里|晚间',scope_text):clock=previous.get('not_before','') if request_id==previous.get('id') else ''
 if not clock:
  if re.search('明早|早上|上午|早晨',scope_text):clock='09:00'
  elif '中午' in scope_text:clock='12:00'
  elif '下午' in scope_text:clock='14:00'
  elif re.search('晚上|夜里|晚间',scope_text):clock='18:00'
 if clock and int(clock[:2])>23:raise ValueError('交通出发时间应在 00:00–23:59 之间')
 return {'id':request_id,'origin_city':origin.removesuffix('市'),'destination_city':destination.removesuffix('市'),'purpose':purpose,'day_explicit':bool(previous.get('day_explicit') and request_id==previous.get('id') or explicit or when or anchor and any(s['place_archive'][pid]['name'] in text for pid in ids)),'explicit_anchor':bool(anchor and any(s['place_archive'][pid]['name'] in text for pid in ids)),'day':day,'position':position,'anchor_id':anchor,'not_before':clock,'date':when,'reason':'按你指定的位置安排' if explicit or when or anchor and any(s['place_archive'][pid]['name'] in text for pid in ids) else '返程接在最后一天已有安排之后' if purpose=='return' else '接在出发地已有安排之后'}

def placement(s,request=None):
 r=dict(request or s.get('transport_request') or {})
 if not r:return {'purpose':'outbound','day':s['active_day'],'position':'start','anchor_id':'','not_before':'','reason':'安排在当天游玩之前'}
 day=r.get('day',s['active_day'])
 if r.get('purpose')=='return' and not r.get('day_explicit'):
  day=max([s['trip_brief']['days'],*[s['stop_settings'].get(pid,{}).get('day',1) for pid in regular_ids(s)]])
 r['day']=day
 anchor=r.get('anchor_id','')
 if r.get('explicit_anchor') and anchor in s['stop_ids'] and s['stop_settings'].get(anchor,{}).get('day',1)!=day:raise ValueError('参照节点不在第 '+str(day)+' 天，请选择当天节点或先调整它的所属天')
 if anchor not in s['stop_ids'] or s['stop_settings'].get(anchor,{}).get('day',1)!=day:anchor=''
 if not anchor and r.get('position') not in ('start','before'):
  ids=[pid for pid in regular_ids(s) if s['stop_settings'].get(pid,{}).get('day',1)==day]
  anchor=ids[-1] if ids else ''
 r['time_explicit']=bool(r.get('not_before'))
 r['anchor_id']=anchor;r['anchor_name']=s['place_archive'].get(anchor,{}).get('name','')
 if not r.get('not_before') and anchor and r.get('position')=='after':
  stop=next((p for p in (s.get('plan') or {}).get('stops',[]) if p['place_id']==anchor),None)
  if stop:r['not_before']=stop.get('departure','')
 if anchor and r.get('position')=='after':
  stop=next((p for p in (s.get('plan') or {}).get('stops',[]) if p['place_id']==anchor),None)
  end=stop.get('departure','') if stop else ''
  if end:
   if r.get('time_explicit') and r.get('not_before') and end>r['not_before']:r['warning']='你指定 '+r['not_before']+' 出发，但「'+r['anchor_name']+'」预计 '+end+' 结束；请调整该交通段的位置或前序停留。'
   r['effective_departure']=max(end,r.get('not_before') or '')
 return r
