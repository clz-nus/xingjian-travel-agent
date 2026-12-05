"""Real model / map probe without saving user conversations."""
import asyncio,json
from pathlib import Path
from backend.app import agent,planning
from backend.app.state import normalize
from backend.app.providers import demo_places
from backend.app.transport_context import administrative
from backend.app.transport_choices import apply_selected

async def run():
 p={**demo_places()[0],'id':'v1','name':'深圳人才公园','city':'深圳','location':[113.943,22.517],'photos':[]};q={**p,'id':'v3','name':'莲花山公园','location':[114.056,22.555]}
 s=normalize({'id':'return-isolated-probe','revision':0,'mode':'demo','profile':{'city':'深圳','origin_city':'莆田','date':'','start_time':'09:00','end_time':'22:00','transport':'walking'},'place_archive':{'v1':p,'v3':q},'places':[p,q],'stop_ids':['v1','v3'],'stop_settings':{'v1':{'day':1,'kind':'visit','minutes':60,'source':'用户设置'},'v3':{'day':3,'kind':'visit','minutes':90,'source':'用户设置'}},'messages':[],'plan':None,'trip_brief':{'days':3,'styles':['休闲','舒适']},'onboarding_completed':True})
 s['plan']=await planning.build_plan(s);s['mode']='live';before=dict(s['profile'])
 text='我要从深圳回莆田，帮我比较合适的交通方案'
 decision=await agent.understand({'session':s,'text':text,'refs':[]});print('Model interpretation complete',flush=True)
 result=await agent.execute({'session':s,'text':text,'refs':[],'decision':decision['decision'],'progress':lambda p:print(p,flush=True)})
 shown=s.get('arrival_options',{});option=next(o for o in shown.get('options',[]) if o['mode']=='rail' and o.get('available'))
 await apply_selected(s,option['option_id'])
 report={'model':decision['engine'],'profile_preserved':s['profile']==before,'placement':shown.get('placement'),'query_date':shown.get('date'),'visible_stops':[{'name':s['place_archive'][pid]['name'],'day':s['stop_settings'][pid]['day']} for pid in s['stop_ids'] if not administrative(s['place_archive'][pid])],'active_day':s['active_day'],'finish_time':s['plan']['finish_time'],'finish_day_offset':s['plan'].get('finish_day_offset'), 'tasks':s.get('task_report')}
 path=Path(__file__).resolve().parents[1]/'data/qa11';path.mkdir(exist_ok=True);(path/'live-return-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=True))
 assert report['profile_preserved'] and s['active_day']==3 and shown['placement']['anchor_id']=='v3'
 assert s['stop_ids'].index('v3')<next(i for i,pid in enumerate(s['stop_ids']) if s['stop_settings'][pid].get('kind')=='station')
asyncio.run(run())
