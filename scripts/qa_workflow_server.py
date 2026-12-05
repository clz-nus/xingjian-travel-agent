"""Isolated browser QA server. Uses its own DB and deterministic map data; never model calls."""
import json
from pathlib import Path
import uvicorn
from backend.app import main,workspace,agent,cities,journeys,planning
from backend.app.storage import Store
from backend.app.providers import demo_places
root=Path(__file__).resolve().parents[1];out=root/'data/qa10';out.mkdir(exist_ok=True)
main.store=workspace.store=Store(out/'workflow-browser.db');main.locks={};main.turns={};agent.model_key=lambda:''
async def locate(city,mode='demo'):return {'city':city,'name':city,'location':[121.47,31.23] if city=='上海' else [120.15,30.27],'province':'上海' if city=='上海' else '浙江','source':'界面测试城市'}
async def search(query,city,mode,*args,**kwargs):
 if query!='高铁站':return []
 return [{**demo_places()[0],'id':'station:'+city,'name':'上海虹桥站' if city=='上海' else '杭州东站','city':city,'category':'交通设施;火车站','type_code':'150200','location':[121.3,31.2] if city=='上海' else [120.2,30.3]}]
async def route(a,b,mode='driving',data_mode='demo'):return {'duration_s':600,'distance_m':5000,'mode':mode,'points':[a,b],'source':'界面测试路线'}
cities.locate_city=locate;journeys.search_places=search;journeys.get_route=planning.get_route=route
s=main.store.create('demo');s['profile'].update(city='杭州',origin_city='上海');s['trip_brief'].update(days=2,styles=['休闲','舒适']);s['onboarding_completed']=True
p={**demo_places()[0],'id':'visit-keep','name':'保留的游玩点','photos':[]};s['place_archive'][p['id']]=p;s['stop_ids']=[p['id']];s['stop_settings'][p['id']]={'minutes':60,'day':1,'kind':'visit','source':'用户设置'}
s=main.store.save(s,0)
other=main.store.create('demo');other['profile']['city']='苏州';other['onboarding_completed']=True;other=main.store.save(other,0)
a=main.store.archive(s,'界面测试收藏')
(out/'browser-seed.json').write_text(json.dumps({'active_id':s['id'],'other_id':other['id'],'archive_id':a['id'],'storage_id':main.store.identity()}),encoding='utf-8')
uvicorn.run(main.app,host='127.0.0.1',port=8011,log_level='warning')
