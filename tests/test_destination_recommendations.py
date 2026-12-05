import asyncio,copy,json
import pytest
from backend.app import agent,planning
from backend.app.providers import demo_places,Amap
from backend.app.recommendations import stage,enrich
from backend.app.personalization import rank_visits,rank_meals,personalize,quality_score
from backend.app.conversation_reply import facts,VenueRecommendation
from backend.app.native_agent import decode
from backend.app.semantic_agent import compile_meaning
from backend.app.meal_dependencies import refresh_meal_dependencies,planned_anchor
from test_chat_context_and_draft import trip,patch_providers


def setup():
 s=trip();s['trip_brief']['days']=3;s['active_day']=3;s['stop_settings']['out-arr']['day']=3
 base=s['place_archive']['out-arr']
 rows=[{**base,'id':'gz-museum','name':'广州城市博物馆','city':'广州市','category':'博物馆','location':[113.32,23.12],'rating':'4.8'},
       {**base,'id':'gz-park','name':'广州某公园','city':'广州','category':'公园','location':[113.31,23.13],'rating':'4.1'},
       {**base,'id':'sz-park','name':'深圳近站公园','city':'深圳','category':'公园','location':[114.031,22.61]}]
 return s,rows


def test_city_search_never_uses_other_city_reference_and_stages_same_destination(monkeypatch):
 s,rows=setup();patch_providers(monkeypatch);calls=[]
 async def search(q,city,mode,near=None,radius=1500):calls.append((city,near));return rows
 monkeypatch.setattr(agent,'search_places',search)
 d=agent.Decision(tasks=[agent.DecisionStep(task_id='search',intent='search',city='广州',query='景点',target_days=[3],search_scope='nearby',recommendation_only=True),agent.DecisionStep(task_id='suggest',intent='plan',depends_on=['search'],target_days=[3],use_search_results=True,recommendation_only=True)])
 before=copy.deepcopy(s['stop_ids'])
 asyncio.run(agent.execute({'session':s,'text':'从深圳到广州，在广州玩','refs':['out-arr'],'decision':d,'agent_owned':True}))
 assert calls==[('广州',None)]
 g=s['visit_recommendations'][0]
 assert g['city']=='广州' and set(g['place_ids'])=={'gz-museum','gz-park'}
 assert all(c['distance_m'] is None and '深圳北站' not in c['reason'] for c in g['choices'])
 assert s['profile']['city']=='深圳' and s['stop_ids']==before


def test_broad_city_search_does_not_become_nearby_even_with_local_stop(monkeypatch):
 s,rows=setup();patch_providers(monkeypatch);calls=[]
 async def search(q,city,mode,near=None,radius=1500):calls.append(near);return rows[-1:]
 monkeypatch.setattr(agent,'search_places',search)
 d=agent.Decision(intent='search',city='深圳',query='景点',target_days=[3],recommendation_only=True)
 asyncio.run(agent.execute_one({'session':s,'text':'深圳有哪些好玩的','refs':['out-arr'],'decision':d}))
 assert calls==[None]


def test_explicit_nearby_keeps_valid_same_city_anchor(monkeypatch):
 s,rows=setup();patch_providers(monkeypatch);calls=[]
 async def search(q,city,mode,near=None,radius=1500):calls.append(near);return rows[-1:]
 monkeypatch.setattr(agent,'search_places',search)
 d=agent.Decision(intent='search',city='深圳',query='公园',target_days=[3],search_scope='nearby',recommendation_only=True)
 asyncio.run(agent.execute_one({'session':s,'text':'北站附近公园','refs':['out-arr'],'decision':d}))
 assert calls==[s['place_archive']['out-arr']['location']]


def test_stage_rejects_wrong_city_and_uses_only_target_day_anchors():
 s,rows=setup();s['place_archive']['gz-arr']={**rows[0],'id':'gz-arr','name':'广州南站','category':'交通设施'}
 s['stop_ids'].append('gz-arr');s['stop_settings']['gz-arr']={'day':2,'kind':'station','minutes':20}
 g=stage(s,rows,[3],city='广州')[0]
 assert set(g['place_ids'])=={'gz-museum','gz-park'}
 assert all(c['distance_m'] is None for c in g['choices'])
 s['stop_settings']['gz-arr']['day']=3
 assert all(c['distance_m'] is not None for c in stage(s,rows,[3],city='广州')[0]['choices'])


def test_sights_prioritize_request_then_quality_distance_is_only_tiebreaker():
 places=[{'id':'near','recommendation_score':5,'rating':'3.8','nearby_distance_m':100}, {'id':'quality','recommendation_score':5,'rating':'4.8','nearby_distance_m':25000}, {'id':'match','recommendation_score':10,'rating':'4.0','nearby_distance_m':35000}]
 assert [p['id'] for p in rank_visits(places)]==['match','quality','near']
 assert [p['id'] for p in rank_visits([{**p,'rating':'4.0','recommendation_score':5} for p in places])]==['near','quality','match']
 assert all(quality_score({'rating':v})==0 for v in (None,'unknown','nan','inf',99))


def test_dining_weights_distance_more_strongly_but_preserves_hard_preference():
 s,rows=setup();anchor=rows[0]
 ps=[{**rows[0],'id':'near','location':[113.321,23.12],'recommendation_score':0,'rating':'4.0'}, {**rows[0],'id':'far','location':[113.33,23.12],'recommendation_score':0,'rating':'4.9'}]
 assert rank_visits(ps)[0]['id']=='far'
 assert rank_meals(copy.deepcopy(ps),anchor)[0]['id']=='near'
 ps[1]['recommendation_score']=5
 assert rank_meals(ps,anchor)[0]['id']=='far'


def test_city_dining_remains_in_destination_on_refresh(monkeypatch):
 s,rows=setup();patch_providers(monkeypatch);calls=[]
 food=[{**rows[0],'id':'gz-food','category':'餐厅','name':'广州粤菜馆'},{**rows[-1],'id':'sz-food','category':'餐厅'}]
 async def search(q,city,mode,near=None,radius=1500):calls.append((city,near));return food
 monkeypatch.setattr(agent,'search_places',search)
 asyncio.run(agent.find_meals(s,[agent.MealRequest(kind='lunch',day=3,city='广州',search_scope='city')],['out-arr']))
 g=s['meal_suggestions'][0]
 assert g['city']=='广州' and g['place_ids']==['gz-food'] and not g['anchor_id']
 import backend.app.meal_dependencies as deps
 monkeypatch.setattr(deps,'search_places',search)
 s['plan']=asyncio.run(planning.build_plan(s))
 asyncio.run(refresh_meal_dependencies(s,force=True))
 assert calls==[('广州',None),('广州',None)] and g['place_ids']==['gz-food']
 assert planned_anchor(s,g) is None


def test_native_city_scope_survives_compilation():
 s,_=setup();args={'city':'广州','days':[3],'goal':'广州特色游玩','timing':{'reference':'trip_ordinal','value':3,'period':'unspecified'}}
 food={'action':'search','meal_kind':'lunch','city':'广州','search_scope':'city','query':'粤菜','timing':args['timing']}
 calls=[{'id':'v','function':{'name':'plan_visits','arguments':json.dumps(args)}},{'id':'m','function':{'name':'food','arguments':json.dumps(food)}}]
 d=compile_meaning(decode(calls,s,'去广州玩和吃饭'),s,'去广州玩和吃饭',[],'2026-12-04')
 assert all(t.city=='广州' for t in d.tasks if t.intent in ('search','plan'))
 assert next(t for t in d.tasks if t.intent=='search').search_scope=='city'
 meal=next(m for t in d.tasks for m in t.meal_requests)
 assert meal.city=='广州' and meal.search_scope=='city'


def test_reply_receives_destination_and_quality_and_orders_real_ids_only():
 s,rows=setup();stage(s,rows,[3],city='广州')
 data=facts({'text':'广州有什么特色好玩的','decision':agent.Decision()},{'session':s,'executed_tasks':[]},s)
 assert data['visit_recommendations'][0]['city']=='广州'
 assert all(c['city'].startswith('广州') and c['rating'] for c in data['visit_recommendations'][0]['choices'])
 enrich(s,[VenueRecommendation(place_id='gz-park',day=3,minutes=60,reason='备选')],['gz-museum','gz-park'])
 assert s['visit_recommendations'][0]['place_ids']==['gz-museum','gz-park']
