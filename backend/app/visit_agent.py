"""The visit agent selects actual POIs; map-backed simulation validates its proposal."""
import copy,json,math
from datetime import datetime
import httpx
from pydantic import BaseModel,Field
from typing import Literal
from .config import setting,model_base
from .providers import ProviderError
from .transport_context import area,administrative
from .capability_client import calculate_plan as build_plan


class Visit(BaseModel):
 place_id:str
 day:int=Field(ge=1,le=14)
 minutes:int=Field(ge=5,le=720)
 transport:Literal['walking','driving']='driving'
 reason:str=Field(max_length=400)
 not_before:str=''

class Proposal(BaseModel):
 stops:list[Visit]=Field(default_factory=list,max_length=12)
 explanation:str=''


def minutes(value):
 h,m=map(int,value.split(':'));return h*60+m


def merge(s,proposal,earliest=""):
 ids=list(s['stop_ids']);settings={};seen=set()
 return_ids={pid for r in s.get('applied_arrivals',{}).values() if (r.get('placement') or {}).get('purpose')=='return' for pid in r.get('managed_ids',[])}
 for item in proposal.stops:
  if item.place_id in seen:raise ValueError('同一个游玩点重复加入。')
  seen.add(item.place_id)
  daily=[pid for pid in ids if s['stop_settings'].get(pid,settings.get(pid,{})).get('day',1)==item.day]
  index=next((ids.index(pid) for pid in daily if pid in return_ids),ids.index(daily[-1])+1 if daily else next((i for i,pid in enumerate(ids) if s['stop_settings'].get(pid,settings.get(pid,{})).get('day',1)>item.day),len(ids)))
  ids.insert(index,item.place_id)
  settings[item.place_id]={'day':item.day,'minutes':item.minutes,'transport':item.transport,'source':'助手建议','kind':'visit','note':item.reason,**({'not_before':item.not_before or earliest} if item.not_before or earliest else {})}
 return ids,settings


async def plan_visits(s,places,target_days,goal,earliest=""):
 from . import agent
 if not agent.model_key():raise ProviderError('游玩编排模型未配置，本轮尚未加入新地点。','AGENT_UNAVAILABLE')
 pool={p['id']:p for p in places if p['id'] not in s['stop_ids'] and not p.get('virtual') and not administrative(p) and area(p.get('city'))==area(s['profile']['city']) and not any(w in p.get('category','') for w in ('餐','饮品','酒店','交通设施','机场'))}
 if not pool:raise ValueError('本轮尚未取得可用于补排的真实游玩地点。')
 from .conversation_context import model_context
 payload={'goal':goal,'earliest_visit_start':earliest,'target_days':target_days,'profile':s['profile'],'preferences':s['trip_brief'],'fixed_itinerary':model_context(s,''),'return_request':s.get('transport_request',{}),'candidate_places':[{k:p.get(k) for k in ('id','name','city','category','location','opening','description','average_visit_minutes','recommendation_reason')} for p in list(pool.values())[:16]]}
 messages=[{'role':'system','content':'你是游玩行程编排agent。只选candidate_places的真实ID，在target_days中按顺序补排，保留fixed_itinerary全部已确定节点。根据goal、同行人偏好、实际到达时间、返程出发意向、地点距离与开放时间选择数量、地点和停留时长，不能机械每天两个。用户说玩一会时只安排适量短停留；下午返程则留接驳和候车时间。未知营业/票价不可编造。只返回JSON {"stops":[{"place_id":"真实ID","day":目标天,"minutes":5到720,"transport":"walking或driving","reason":"具体理由"}],"explanation":"建议与必要的不确定性"}。如果没有足够时间则stops为空并解释原因。建议分钟不是官方平均，用户后续可修改。'}, {'role':'user','content':json.dumps(payload,ensure_ascii=False)}]
 for attempt in range(2):
  try:
   async with agent.httpx.AsyncClient(timeout=15) as client:
    response=await client.post(model_base().rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+agent.model_key()},json={'model':setting('LLM_MODEL','gpt-4.1-mini'),'messages':messages,'response_format':{'type':'json_object'},'max_tokens':1100})
    response.raise_for_status();content=response.json()['choices'][0]['message']['content']
   proposal=Proposal.model_validate_json(content)
   if any(v.place_id not in pool or v.day not in target_days for v in proposal.stops):raise ValueError('引用了不存在的候选或不在本轮目标天内。')
   ids,settings=merge(s,proposal,earliest)
   trial=copy.deepcopy(s);trial['stop_ids']=ids
   for pid,pref in settings.items():trial['stop_settings'][pid]={**trial['stop_settings'].get(pid,{}),**pref}
   trial_plan=await build_plan(trial)
   problems=[];r=s.get('transport_request') or {}
   for stop in trial_plan['stops']:
    if stop['place_id'] not in settings:continue
    deadline=r.get('not_before') if r.get('purpose')=='return' and r.get('day')==stop['day'] else s['profile']['end_time']
    if deadline and (stop.get('departure_day_offset',0)>0 or stop['departure']>deadline):problems.append(s['place_archive'][stop['place_id']]['name']+' 第'+str(stop['day'])+'天结束于'+stop['departure']+'，越过可用时段'+deadline)
    if stop.get('transport_pending'):problems.append('到 '+s['place_archive'][stop['place_id']]['name']+' 的路程尚未核实，不能认定时间可行。')
   old={p['place_id']:p for p in (s.get('plan') or {}).get('stops',[])}
   fixed={pid for rec in s.get('applied_arrivals',{}).values() for pid in rec.get('managed_ids',[])}
   for stop in trial_plan['stops']:
    if stop['place_id'] in fixed and stop['place_id'] in old and stop['departure']!=old[stop['place_id']]['departure']:problems.append('新增安排改变了已确定交通时间：'+stop['place_id'])
   if problems:raise ValueError('；'.join(problems))
   notes=[proposal.explanation] if proposal.explanation else []
   if not proposal.stops:notes.append('当前时间窗口没有足够空间，尚未加入新游玩节点。')
   return ids,settings,notes
  except (ValueError,KeyError,TypeError) as exc:
   if attempt==0:
    messages += [{'role':'assistant','content':content if 'content' in locals() else '{}'}, {'role':'user','content':'地图及时间线校验反馈：'+str(exc)[:900]+'。请减少/更换/重排本轮建议，保留固定节点；不能满足时返回空stops并说明。'}];continue
   raise ProviderError('游玩建议未通过时间或地点校验，本轮未添加这些节点：'+str(exc)[:300],'AGENT_PLAN_INVALID') from None
  except httpx.HTTPError:raise ProviderError('游玩编排模型暂未完成，本轮未添加新节点，可保留其他已完成修改后重试。','AGENT_UNAVAILABLE') from None
