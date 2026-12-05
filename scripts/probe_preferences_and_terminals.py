"""Isolated real model + AMap regression for saved preferences and terminal dedup."""
import asyncio,json,re
from pathlib import Path
from backend.app import agent
from backend.app.state import normalize
from backend.app.trip_brief import current_memory

async def run():
 s=normalize({'id':'preference-isolated-check','revision':0,'mode':'live','profile':{'city':'深圳','origin_city':'莆田','date':'','start_time':'09:00','end_time':'22:00','transport':'walking'},'places':[],'stop_ids':[],'messages':[],'plan':None})
 s['trip_brief'].update(days=3,adults=2,seniors=1,children=1,styles=['休闲','舒适'],dietary='清淡',walking_limit_minutes=40)
 s['onboarding_completed']=True;s['current_memory']=current_memory(s)
 before=dict(s['trip_brief']);text='我要从莆田出发去深圳旅游，推荐一些适合我们的景点，并比较动车和飞机方案。'
 d=await agent.understand({'session':s,'text':text,'refs':[]})
 print('Model interpretation completed',flush=True)
 result=await agent.execute({'session':s,'decision':d['decision'],'text':text,'refs':[],'progress':lambda text:print(text,flush=True)})
 options=s.get('arrival_options',{}).get('options',[]);rail=[o for o in options if o['mode']=='rail' and o.get('available')]
 report={'engine':d.get('engine'),'warning':d.get('warning',''),'brief_preserved':all(s['trip_brief'][k]==before[k] for k in ('days','adults','seniors','children','styles','dietary','walking_limit_minutes')),'brief':s['trip_brief'],'tasks':s.get('task_report'),'places':[{'name':s['place_archive'][pid]['name'],'reasons':s['place_archive'][pid].get('recommendation_reasons',[])} for pid in s['candidate_ids']],'options':[{'mode':o['mode'],'label':o.get('label'),'available':o['available'],'notes':o.get('notes',[]),'error':o.get('error'),'access_mode':o.get('access_mode'),'chain_preview':o.get('chain_preview'),'total_duration_range':o.get('total_duration_range')} for o in options],'ticket_status':s.get('arrival_options',{}).get('ticket_query',{}).get('status'),'answer':result['answer']}
 path=Path(__file__).resolve().parents[1]/'data/qa09';path.mkdir(exist_ok=True);(path/'live-preferences.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 assert report['brief_preserved'],report['brief']
 assert report['places'],'Preference-aware discovery returned no places'
 assert not re.search(r'请问.*(?:天数|同行人数)|有无特别偏好',report['answer'])
 assert all(not re.search(r'公交站|地铁站|停车场',o.get('label','')) for o in rail)
 labels=[o['label'] for o in rail];assert len(labels)==len(set(labels))
 flights=[o for o in options if o['mode']=='flight' and o.get('available')]
 assert flights and any('rail_driving' in o.get('access_mode','') for o in flights) and any(o.get('access_mode')=='driving+driving' for o in flights)
 print(json.dumps({k:v for k,v in report.items() if k not in ('answer','brief','places')},ensure_ascii=True))
asyncio.run(run())
