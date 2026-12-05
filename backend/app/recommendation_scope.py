"""Semantic scope check only for mixed transport/activity drafts."""
import json
import httpx
from .config import model_base,setting

async def review_activity_scope(calls,s,text):
 from . import agent
 transport=any(c['function']['name'] in ('compare_transport','update_transport','apply_transport') for c in calls)
 optional=[c for c in calls if c['function']['name'] in ('plan_visits','find_places')]
 if not transport or not optional or not agent.model_key():return calls
 try:
  async with agent.httpx.AsyncClient(timeout=8) as client:
   r=await client.post(model_base().rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+agent.model_key()},json={'model':setting('LLM_MODEL','gpt-4.1-mini'),'temperature':0,'max_tokens':250,'response_format':{'type':'json_object'},'messages':[{'role':'system','content':'判断同一句交通问题中，用户是否另外要求推荐游玩地点。返回JSON {"keep_call_ids":[],"reason":"理由"}。只允许保留用户另行要求的游玩/地点检索调用；不需要游览、直接回去、不用安排等否定必须生效。问火车班次或哪个车站更近属于交通查询，不需要生成景点推荐。若明确先玩再比较交通，才保留对应游玩调用。只从给定IDs选择，不能新增工具或改变用户安排。'},{'role':'user','content':json.dumps({'request':text,'optional_calls':optional},ensure_ascii=False)}]})
   r.raise_for_status();keep=json.loads(r.json()['choices'][0]['message']['content'])['keep_call_ids']
  if not isinstance(keep,list) or any(i not in {c['id'] for c in optional} for i in keep):raise ValueError('Invalid scope review')
 except (httpx.HTTPError,ValueError,KeyError,TypeError):keep=[]
 return [c for c in calls if c not in optional or c['id'] in keep]
