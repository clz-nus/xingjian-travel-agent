"""A narrow semantic check for destructive whole-day replacement drafts."""
import json
import httpx
from .config import model_base,setting

async def review_replacement_scope(calls,s,text):
 from . import agent
 targets=[]
 for call in calls:
  if call['function']['name']!='revise_itinerary':continue
  args=json.loads(call['function']['arguments'])
  if args.get('replace_days'):targets.append((call,args))
 if not targets or not agent.model_key():return
 proposed=sorted({day for _,a in targets for day in a['replace_days']})
 try:
  async with agent.httpx.AsyncClient(timeout=8) as client:
   r=await client.post(model_base().rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+agent.model_key()},json={'model':setting('LLM_MODEL','gpt-4.1-mini'),'temperature':0,'max_tokens':250,'response_format':{'type':'json_object'},'messages':[{'role':'system','content':'只判断用户是否授权清空整天现有安排。返回JSON {"clear_days":[日序],"reason":"简短理由"}。clear_days只允许用户明确说取消/清空/替换当天全部现有安排的天；保留/照旧/不动不能清空。扩天、推迟返程、移动单个点都不是清空整天。无清空授权返回空数组。只从proposed_days选，不能新增。'},{'role':'user','content':json.dumps({'request':text,'proposed_days':proposed,'existing_days':s['trip_brief']['days']},ensure_ascii=False)}]})
   r.raise_for_status();result=json.loads(r.json()['choices'][0]['message']['content'])
  allowed=result['clear_days']
  if not isinstance(allowed,list) or any(type(day)!=int or day not in proposed for day in allowed):raise ValueError('Invalid clear-day review')
 except (httpx.HTTPError,ValueError,KeyError,TypeError):raise ValueError('清空整天的语义核对未完成，不能执行删除；请保留原安排后重试。') from None
 for call,args in targets:
  args['replace_days']=[day for day in args['replace_days'] if day in allowed]
  call['function']['arguments']=json.dumps(args,ensure_ascii=False)
