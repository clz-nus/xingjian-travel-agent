"""End-to-end online agent probe using an isolated one-day trip and read-only sources."""
import asyncio,copy,json,runpy,time
from backend.app import agent,planning
from backend.app.config import ROOT

async def main():
 fixture=runpy.run_path(str(ROOT/'tests/test_chat_context_and_draft.py'));s=fixture['trip']();s['id']='isolated-agent19-flow';s['mode']='live';s['trip_brief']['days']=1;s['plan']=await planning.build_plan(s)
 before=copy.deepcopy(s);text='帮我安排第二天上午在深圳轻松玩一会，并比较下午返回莆田的交通，第一天已定去程别动';started=time.monotonic();trace=[]
 understood=await agent.understand({'session':s,'text':text,'refs':[],'diagnostic_sink':trace});d=understood['decision']
 report={'text':text,'engine':understood['engine'],'model_diagnostic':understood.get('model_diagnostic'),'interpretation_seconds':round(time.monotonic()-started,1),'decision':d.model_dump(exclude_defaults=True),'trace':trace}
 out=ROOT/'data/qa19';out.mkdir(exist_ok=True)
 (out/'flow-before-state.json').write_text(json.dumps(before,ensure_ascii=False),encoding='utf-8')
 try:
  assert understood.get('agent_owned') and not understood.get('model_diagnostic')
  assert d.transport_request['day']==2 and d.transport_request['date']=='2026-12-04'
  result=await agent.execute({'session':s,'text':text,'refs':[],'decision':d,'agent_owned':True})
  assert s['profile']==before['profile'] and s['trip_brief']['days']==2
  assert s['stop_ids'][:2]==before['stop_ids']
  for pid in before['stop_ids']:
   assert s['stop_settings'][pid]==before['stop_settings'][pid]
  visits=[p for p in s['plan']['stops'] if p['kind']=='visit']
  assert visits==[], 'Unchosen activities were added to the itinerary'
  suggestions=[g for g in s.get('visit_recommendations',[]) if g['day']==2]
  assert suggestions and len(suggestions[0]['choices'])>=3, 'Missing alternative visit recommendations'
  r=s['arrival_options'];assert (r['origin_city'],r['destination_city'],r['date'])==('深圳','莆田','2026-12-04')
  assert r['placement']['day']==2 and s['active_day']==2
  rail=[o for o in r['options'] if o['mode']=='rail' and o.get('selected_service')]
  assert rail,'No verified rail alternative returned'
  report.update(passed=True,total_seconds=round(time.monotonic()-started,1),task_report=s['task_report'],recommendations=suggestions,visits=[{'name':s['place_archive'][p['place_id']]['name'],**{k:p[k] for k in ('day','arrival','departure','minutes')}} for p in visits],return_query={k:r.get(k) for k in ('origin_city','destination_city','date','placement','ticket_query')},options=[{'label':o.get('label'),'service':o.get('selected_service')} for o in r['options']],answer=result['answer'])
  s['messages'] += [{'role':'user','text':text},{'role':'assistant','text':result['answer'],'engine':understood['engine']}]
  (out/'flow-after-state.json').write_text(json.dumps(s,ensure_ascii=False),encoding='utf-8')
 except Exception as exc:report.update(passed=False,error=type(exc).__name__+': '+str(exc))
 (out/'live-flow-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({k:report.get(k) for k in ('passed','error','engine','model_diagnostic','interpretation_seconds','total_seconds','visits','options')},ensure_ascii=True))

asyncio.run(main())
