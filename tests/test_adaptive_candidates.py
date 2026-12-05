import asyncio,copy
from backend.app import agent,browse_context
from backend.app.personalization import relevant_candidates
from backend.app.recommendations import stage
from backend.app.meal_dependencies import refresh_meal_dependencies
from backend.app.conversation_reply import facts,response_format
from test_chat_context_and_draft import trip,patch_providers


def venues(s,count=9,category='公园'):
 base=s['place_archive']['out-arr'];loc=base['location']
 return [{**base,'id':'candidate-'+str(i),'name':category+str(i),'category':category,'location':[loc[0]+i*.0001,loc[1]]} for i in range(count)]


def test_relevance_pool_varies_with_quality_and_preserves_unique_order():
 rows=[{'id':str(i),'recommendation_score':10 if i<9 else 0} for i in range(15)]
 assert [p['id'] for p in relevant_candidates(rows+[rows[0]])]==[str(i) for i in range(9)]
 assert len(relevant_candidates([{'id':str(i)} for i in range(20)]))==12
 assert len(relevant_candidates(rows[:2]))==2
 assert relevant_candidates([])==[]


def test_visits_and_reply_facts_keep_more_than_five_candidates():
 s=trip();ps=venues(s)
 rows=stage(s,ps,[2])[0]['choices']
 assert len(rows)==9 and not any(p['id'] in s['stop_ids'] for p in ps)
 payload=facts({'text':'多给一些相关备选','decision':agent.Decision()}, {'session':s,'executed_tasks':[]},copy.deepcopy(s))
 assert len(payload['visit_recommendations'][0]['choices'])==9
 assert response_format(payload)['json_schema']['schema']['properties']['venue_recommendations']['maxItems']==8


def test_meal_initial_query_and_route_refresh_share_dynamic_pool(monkeypatch):
 s=trip();patch_providers(monkeypatch);ps=venues(s,15,'餐厅');calls=[]
 async def search(*a,**kw):calls.append(a);return ps
 monkeypatch.setattr(agent,'search_places',search)
 asyncio.run(agent.find_meals(s,[agent.MealRequest(kind='lunch',day=2,anchor_id='out-arr',anchor_policy='explicit')],[]))
 group=s['meal_suggestions'][0]
 assert len(group['place_ids'])==12 and len(calls)==1
 payload=facts({'text':'午餐','decision':agent.Decision()}, {'session':s,'executed_tasks':[]},s)
 assert len(payload['meal_recommendations'][0]['choices'])==12
 import backend.app.meal_dependencies as dependencies
 monkeypatch.setattr(dependencies,'search_places',search)
 asyncio.run(refresh_meal_dependencies(s,force=True))
 assert len(s['meal_suggestions'][0]['place_ids'])==12 and len(calls)==2


def test_map_nearby_keeps_all_nine_relevant_candidates(monkeypatch):
 s=trip();ps=venues(s);pid=s['stop_ids'][0];s['trip_brief']['auto_recommendations']=True
 s['place_archive'][pid]['details_loaded']=True
 async def search(*a,**kw):return ps
 monkeypatch.setattr(browse_context,'search_places',search)
 result=asyncio.run(browse_context.browse(s,pid))
 assert all(len(ids)==9 for ids in result['groups'].values())
 browse_context.contexts.pop(result['context_token'],None)


def test_amap_requests_larger_pool_in_a_single_query(monkeypatch):
 from backend.app.providers import Amap
 api=Amap();calls=[]
 async def request(path,params):calls.append(params);return {'pois':[]}
 monkeypatch.setattr(api,'request',request)
 asyncio.run(api.search('餐厅','深圳'))
 assert len(calls)==1 and calls[0]['page_size']==20
