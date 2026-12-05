"""Isolated chat regression with the configured model and read-only live providers."""
import asyncio,copy,json,runpy,time
from datetime import timedelta
from backend.app import agent,planning
from backend.app.config import ROOT
from backend.app.ticket_services import now

async def main():
 fixture=runpy.run_path(str(ROOT/'tests/test_chat_context_and_draft.py'))
 s=fixture['trip']();s['id']='isolated-chat-context-probe';s['mode']='live';s['profile']['date']=(now().date()+timedelta(days=1)).isoformat()
 s['stop_settings']['out-arr']['journey']['date']=s['profile']['date']
 s['plan']=await planning.build_plan(s)
 old=copy.deepcopy(s);text=fixture['TEXT'];started=time.monotonic()
 understood=await agent.understand({'session':s,'text':text,'refs':[]})
 interpretation=round(time.monotonic()-started,1);d=understood['decision']
 assert understood['engine'] not in ('规则助手','行程助手'),understood.get('model_diagnostic')
 assert d.transport_request['origin_city']=='深圳' and d.transport_request['destination_city']=='莆田'
 assert d.transport_request['day']==2 and d.transport_request['not_before']=='14:00'
 assert any(t.intent=='plan' for t in d.tasks)
 result=await agent.execute({'session':s,'decision':d,'text':text,'refs':[]})
 assert s['profile']==old['profile'] and s['applied_arrivals']==old['applied_arrivals']
 assert s['stop_ids'][:2]==old['stop_ids']
 for pid in old['stop_ids']:
  assert s['stop_settings'][pid]['day']==1
  assert s['stop_settings'][pid]['minutes']==old['stop_settings'][pid]['minutes']
 arrival=s.get('arrival_options') or {}
 assert arrival.get('origin_city')=='深圳' and arrival.get('destination_city')=='莆田'
 assert arrival['date']==(now().date()+timedelta(days=2)).isoformat()
 assert arrival['placement']['day']==2 and s['active_day']==2
 visits=[p for p in s['plan']['stops'] if p['kind']=='visit']
 assert {p['day'] for p in visits}=={1,2}
 assert all(p['departure']<='14:00' for p in visits if p['day']==2)
 report={'engine':understood['engine'],'model_diagnostic':understood.get('model_diagnostic'),'interpretation_seconds':interpretation,'total_seconds':round(time.monotonic()-started,1),'request':text,'decision':d.model_dump(exclude_defaults=True),'task_report':s['task_report'],'preserved_outbound':True,'active_day':s['active_day'],'visits':[{'name':s['place_archive'][p['place_id']]['name'],**{k:p[k] for k in ('day','arrival','departure','minutes')}} for p in visits],'return_query':{k:arrival.get(k) for k in ('origin_city','destination_city','date','placement')},'return_options':[{'label':o.get('label'),'service':o.get('selected_service')} for o in arrival.get('options',[])],'answer':result['answer']}
 out=ROOT/'data/qa16';out.mkdir(exist_ok=True);(out/'live-chat-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({k:report[k] for k in ('engine','model_diagnostic','interpretation_seconds','total_seconds','preserved_outbound','active_day','visits','return_query')},ensure_ascii=True))

asyncio.run(main())
