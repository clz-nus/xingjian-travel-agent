"""Isolated return-placement browser QA, no external provider or model calls."""
import asyncio,json
from pathlib import Path
import uvicorn
from backend.app import main,workspace,agent,cities,journeys,planning
from backend.app.storage import Store
from backend.app.state import normalize
from backend.app.providers import demo_places
root=Path(__file__).resolve().parents[1];out=root/'data/qa11';out.mkdir(exist_ok=True)
main.store=workspace.store=Store(out/'return-browser.db');main.locks={};main.turns={};agent.model_key=lambda:''
async def route(a,b,mode='driving',data_mode='demo'):return {'duration_s':600,'duration_minutes':10,'distance_m':4000,'points':[a,b],'mode':mode,'source':'界面测试路线'}
async def locate(city,mode='demo'):return {'city':city,'name':city,'province':'广东' if city=='深圳' else '福建','location':[114.06,22.56] if city=='深圳' else [119.07,25.35],'source':'界面测试城市'}
async def search(query,city,mode,*args,**kw):
 if query!='高铁站':return []
 return [{**demo_places()[0],'id':'station:'+city,'name':'深圳北站' if city=='深圳' else '莆田站','city':city,'category':'交通设施;火车站','type_code':'150200','location':[114.03,22.61] if city=='深圳' else [119.07,25.35],'photos':[]}]
journeys.get_route=planning.get_route=route;journeys.search_places=search;cities.locate_city=locate
s=main.store.create('demo');s['profile'].update(city='深圳',origin_city='莆田',date='2026-12-01');s['trip_brief'].update(days=3,styles=['休闲','舒适']);s['onboarding_completed']=True
p={**demo_places()[0],'id':'v1','name':'深圳人才公园','city':'深圳','location':[114.02,22.53],'photos':[]};q={**p,'id':'v3','name':'莲花山公园','location':[114.06,22.56]}
s['place_archive']={'v1':p,'v3':q};s['stop_ids']=['v1','v3'];s['stop_settings']={'v1':{'day':1,'minutes':60,'kind':'visit','source':'用户设置'},'v3':{'day':3,'minutes':90,'kind':'visit','source':'用户设置'}};normalize(s);s['plan']=asyncio.run(planning.build_plan(s));s=main.store.save(s,s['revision'])
(out/'browser-seed.json').write_text(json.dumps({'active_id':s['id'],'storage_id':main.store.identity()}),encoding='utf-8')
uvicorn.run(main.app,host='127.0.0.1',port=8012,log_level='warning')
