"""Read a legacy trip into an isolated database for position-save browser regression.
No user session is saved, and no model or map provider is called.
"""
import asyncio,copy,json
from pathlib import Path
import uvicorn
from backend.app import main,workspace,agent,journeys,planning,duration_estimator
from backend.app.storage import Store
original=main.store
source=None
for row in original.list_sessions():
 s=original.get(row['id'])
 if s.get('applied_arrivals') and not s.get('transport_request') and s['trip_brief']['days']>=2:
  source=s;break
if source is None:raise RuntimeError('No legacy transport trip to reproduce')
root=Path(__file__).resolve().parents[1];out=root/'data/qa11fix';out.mkdir(exist_ok=True)
main.store=workspace.store=Store(out/'legacy-position.db');main.locks={};main.turns={}
agent.model_key=duration_estimator.model_key=lambda:''
async def route(a,b,mode='driving',data_mode='demo'):
 return {'duration_s':600,'duration_minutes':10,'distance_m':4000,'points':[a,b],'mode':mode,'source':'隔离测试路线'}
journeys.get_route=planning.get_route=route
new=main.store.create('demo');s=copy.deepcopy(source);s.update(id=new['id'],revision=0,mode='demo',onboarding_completed=True)
record=next(r for r in s['applied_arrivals'].values() if any(i in s['stop_ids'] and s['stop_settings'].get(i,{}).get('kind')=='station' for i in r.get('managed_ids',[])))
pid=next(i for i in record['managed_ids'] if i in s['stop_ids'] and s['stop_settings'].get(i,{}).get('kind')=='station')
s['active_day']=s['stop_settings'][pid]['day'];s=main.store.save(s,0)
(out/'seed.json').write_text(json.dumps({'active_id':s['id'],'storage_id':main.store.identity(),'name':s['place_archive'][pid]['name'],'managed_ids':record['managed_ids'],'revision':s['revision']},ensure_ascii=False),encoding='utf-8')
uvicorn.run(main.app,host='127.0.0.1',port=8012,log_level='warning')
