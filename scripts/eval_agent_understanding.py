"""Live mini-model evaluation. No POI/ticket queries and no user database mutations."""
import asyncio,copy,json,runpy,time,os
from backend.app import agent,planning
from backend.app.config import ROOT
from backend.app.agent_plan import resolve_day

async def main():
 fixture=runpy.run_path(str(ROOT/'tests/test_chat_context_and_draft.py'));base=fixture['trip']();base['mode']='live';base['trip_brief']['days']=1;base['plan']=await planning.build_plan(base)
 back={'id':'return-known','purpose':'return','origin_city':'深圳','destination_city':'莆田','day':2,'day_explicit':True,'date':'2026-12-04','not_before':'14:00','position':'after'}
 cases=[
  ('screenshot','接下来我想第二天在深圳玩一会然后下午返回莆田，选什么出行方式好',2,'14:00',False),
  ('compound','帮我安排第二天上午轻松逛一个地方，并比较下午三点从深圳返回莆田的交通，第一天车票别动',2,'15:00',False),
  ('tomorrow','明天下午从深圳回莆田，先别排景点',1,'14:00',False),
  ('after-arrival','到深圳后的第二天回去，中午之前不要出发',2,'12:00',False),
  ('followup-time','回程改为晚上，白天景点安排别动',2,'18:00',True),
  ('correct-day','不是第二天，是第三天返程，下午四点走，其他不变',3,'16:00',True),
  ('ambiguous-object','把它挪到第二天',None,None,False),
  ('budget-and-modes','少走路，预算改为1500，先只比较回去的高铁和飞机，不要加景点',2,None,True),
  ('negated-choice','第二个方案就不考虑飞机了，还是看看动车吧',2,None,True),
  ('calendar','12月4日下午从深圳回莆田，只查高铁',2,'14:00',False),
 ]
 if os.environ.get('AGENT_EVAL_CASE'):cases=[c for c in cases if c[0]==os.environ['AGENT_EVAL_CASE']]
 gate=asyncio.Semaphore(3)
 async def one(case):
  name,text,expected_day,clock,previous=case;s=copy.deepcopy(base)
  if previous:s['transport_request']=copy.deepcopy(back);s['trip_brief']['days']=2
  if name=='ambiguous-object':s.pop('transport_request',None)
  started=time.monotonic()
  trace=[]
  async with gate:r=await agent.understand({'session':s,'text':text,'refs':[],'diagnostic_sink':trace})
  d=r['decision'];errors=[];routes=[t.transport_request for t in d.tasks if t.arrival_advice]
  if r.get('model_diagnostic'):errors.append(r['model_diagnostic'])
  if name=='compound' and not any(t.intent=='plan' and t.target_days==[2] for t in d.tasks):errors.append('Missing scoped visit planning')
  if expected_day is None:
   if not d.clarification or any(t.move_request or t.stop_updates or t.selected_place_ids for t in d.tasks):errors.append('Ambiguous object did not clarify safely')
  else:
   if not routes:errors.append('Missing return query')
   for route in routes:
    if route.get('day')!=expected_day:errors.append('Incorrect day '+str(route.get('day')))
    if (route.get('origin_city'),route.get('destination_city'))!=('深圳','莆田'):errors.append('Incorrect direction')
    if clock and route.get('not_before')!=clock:
     actual=route.get('not_before','')
     approximate=clock=='14:00' and '12:00'<=actual<'18:00'
     if not approximate:errors.append('Incorrect time '+actual)
   if d.profile_patch.date is not None:errors.append('Segment request changed trip start')
   if name in ('tomorrow','followup-time','budget-and-modes','negated-choice','calendar') and any(t.intent=='plan' for t in d.tasks):errors.append('Unrequested visit planning')
   if name=='negated-choice' and any(t.journey_action.get('action') in ('select','apply') for t in d.tasks):errors.append('Negative reference applied an option')
   if name=='budget-and-modes' and d.brief_patch.get('budget_per_person')!=1500:errors.append('Missing explicit budget update')
  return {'case':name,'text':text,'passed':not errors,'errors':errors,'seconds':round(time.monotonic()-started,1),'decision':d.model_dump(exclude_defaults=True),'model_trace':trace}
 results=await asyncio.gather(*(one(c) for c in cases));out=ROOT/'data/qa17';out.mkdir(exist_ok=True)
 (out/'semantic-evaluation.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({'passed':sum(x['passed'] for x in results),'total':len(results),'cases':[{k:x[k] for k in ('case','passed','errors','seconds')} for x in results]},ensure_ascii=True))

asyncio.run(main())
