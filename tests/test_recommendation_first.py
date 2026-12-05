import asyncio,copy,json
import httpx,pytest
from backend.app import agent,planning
from backend.app.recommendations import stage,enrich,refresh,available_slots
from backend.app.conversation_reply import VenueRecommendation
from backend.app.native_agent import decode
from backend.app.semantic_agent import compile_meaning
from backend.app.agent_plan import normalize_plan
from backend.app.providers import demo_places,Amap,ProviderError
from test_chat_context_and_draft import trip,patch_providers


def candidates():
 return [{**demo_places()[0],'id':'alt-'+str(i),'name':'备选公园'+str(i),'category':'公园','city':'深圳','location':[114.04+i*.002,22.61],'average_visit_minutes':60+i*10} for i in range(5)]


def test_recommendations_do_not_commit_or_simulate_routes(monkeypatch):
 s=trip();patch_providers(monkeypatch)
 async def search(*a,**kw):return candidates()
 def forbidden(*a,**kw):raise AssertionError('Unchosen recommendations must not invoke full visit scheduling')
 monkeypatch.setattr(agent,'search_places',search)
 from backend.app import visit_draft
 monkeypatch.setattr(visit_draft,'draft_visits',forbidden)
 before=copy.deepcopy(s);previews=[]
 d=agent.Decision(tasks=[agent.DecisionStep(task_id='find',intent='search',query='公园',city='深圳',target_days=[2],recommendation_only=True),agent.DecisionStep(task_id='recommend',intent='plan',target_days=[2],use_search_results=True,recommendation_only=True,depends_on=['find'])])
 r=asyncio.run(agent.execute({'session':s,'text':'推荐几个，先让我挑','refs':[],'decision':d,'agent_owned':True,'publish':lambda state:previews.append(copy.deepcopy(state['visit_recommendations']))}))
 assert s['stop_ids']==before['stop_ids'] and s['stop_settings']==before['stop_settings']
 assert not s['pending_insertions'] and len(s['visit_recommendations'][0]['choices'])>=3
 assert previews and '备选公园' in r['answer'] and '本轮任务' not in r['answer']


def test_user_choice_is_the_only_new_stop_and_reuses_suggested_duration(monkeypatch):
 s=trip();patch_providers(monkeypatch);places=candidates()
 for p in places:s['place_archive'][p['id']]=p
 stage(s,places,[2])
 enrich(s,[VenueRecommendation(place_id='alt-1',day=2,minutes=80,reason='和已选区域相近，适合轻松散步')])
 text='把备选公园1加入第二天第一站'
 calls=[{'id':'choose','function':{'name':'choose_place','arguments':json.dumps({'place_id':'alt-1','timing':{'reference':'trip_ordinal','value':2,'period':'unspecified'},'position':'start'})}}]
 d=normalize_plan(compile_meaning(decode(calls,s,text),s,text,[],'2026-12-02'),s,text)
 asyncio.run(agent.execute({'session':s,'text':text,'refs':[],'decision':d,'agent_owned':True}))
 assert [pid for pid in s['stop_ids'] if pid.startswith('alt-')]==['alt-1']
 assert s['stop_settings']['alt-1']['minutes']==80 and s['stop_settings']['alt-1']['day']==2
 assert all(c['place_id']!='alt-1' for g in s['visit_recommendations'] for c in g['choices'])


def test_generic_recommendation_is_not_permission_to_choose_a_restaurant():
 s=trip();s['place_archive']['food']={**demo_places()[0],'id':'food','name':'某某餐厅','category':'餐饮'}
 calls=[{'id':'meal','function':{'name':'food','arguments':json.dumps({'action':'choose','meal_kind':'lunch','place_id':'food','timing':{'reference':'trip_ordinal','value':2,'period':'noon'}})}}]
 m=decode(calls,s,'帮我找几个午餐备选',[])
 assert m.goals[0].action=='meal_search' and 'place_id' not in m.goals[0].arguments


def test_reordering_cannot_smuggle_unselected_recommendations_into_plan():
 s=trip();s['place_archive']['alt']=candidates()[0]
 calls=[{'id':'reorder','function':{'name':'manage_trip','arguments':json.dumps({'action':'reorder','values':{'place_ids':s['stop_ids']+['alt']}})}}]
 with pytest.raises(ValueError,match='新增地点'):decode(calls,s,'帮我推荐几个')


def test_available_slots_exclude_committed_activities_and_return_window():
 s=trip();s['plan']={'stops':[{'place_id':'out-arr','day':2,'arrival':'09:00','departure':'10:30'}]};s['transport_request']={'purpose':'return','day':2,'not_before':'14:00'}
 assert available_slots(s,2)==[{'start':'10:30','end':'22:00','minutes':690}]


def test_recommendations_use_distance_and_current_preferences():
 s=trip();ps=candidates();s['stop_ids']=['out-arr'];s['stop_settings']['out-arr']['day']=2
 ps[0]['location']=[115,23];ps[0]['name']='远方博物馆';ps[0]['category']='博物馆';s['trip_brief']['interests']=['博物馆']
 for p in ps:s['place_archive'][p['id']]=p
 groups=stage(s,ps,[2]);rows=groups[0]['choices']
 assert len(rows)>=3 and rows[0]['place_id']=='alt-0'  # explicit museum interest outweighs proximity
 assert all(c['distance_m'] is not None and '深圳北站' in c['reason'] for c in rows)
 s['trip_brief']['dietary']='素食';refresh(s)
 assert groups[0]['status']=='closed' and not s['visit_recommendations']


def test_amap_network_waits_can_overlap_without_removing_launch_limit(monkeypatch):
 from backend.app import providers
 monkeypatch.setattr(providers,'present',lambda name:True);monkeypatch.setattr(providers,'setting',lambda name:'fixture')
 real=httpx.AsyncClient;active=0;peak=0;calls=0
 async def handler(req):
  nonlocal active,peak,calls
  calls+=1;active+=1;peak=max(peak,active)
  await asyncio.sleep(.55);active-=1
  return httpx.Response(200,json={'status':'1','pois':[]})
 monkeypatch.setattr(providers.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
 async def run():
  api=Amap()
  await asyncio.gather(*(api.request('/v5/place/text',{'keywords':str(i)}) for i in range(3)))
  await asyncio.gather(*(api.request('/v5/place/text',{'keywords':'same'}) for _ in range(3)))
 asyncio.run(run())
 assert 2<=peak<=3 and calls==4


def test_shared_amap_failure_is_not_treated_as_success(monkeypatch):
 from backend.app import providers
 monkeypatch.setattr(providers,'present',lambda name:True);monkeypatch.setattr(providers,'setting',lambda name:'fixture');real=httpx.AsyncClient
 async def handler(req):await asyncio.sleep(.02);return httpx.Response(200,json={'status':'0','infocode':'10001'})
 monkeypatch.setattr(providers.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
 async def run():
  api=Amap();return await asyncio.gather(api.request('/query',{}),api.request('/query',{}),return_exceptions=True)
 assert all(isinstance(r,ProviderError) for r in asyncio.run(run()))


def test_complementary_agent_queries_keep_multiple_categories():
 s=trip();ps=candidates()
 for i,p in enumerate(ps):
  p['discovery_queries']=['博物馆'];p['category']='博物馆';p['name']='博物馆'+str(i)
 parks=[{**ps[0],'id':'park-'+str(i),'name':'散步公园'+str(i),'category':'公园','discovery_queries':['公园']} for i in range(3)]
 s['trip_brief']['interests']=['博物馆']
 rows=stage(s,ps+parks,[2])[0]['choices']
 categories=[s['place_archive'][c['place_id']]['category'] for c in rows]
 assert len(rows)==8 and categories.count('公园')>=2 and categories.count('博物馆')>=2


def test_no_school_or_committed_venue_internal_square_as_alternative():
 s=trip();ps=candidates()
 ps[0]['name']='育才二小藏书票博物馆'
 chosen={**ps[1],'id':'chosen','name':'深圳湾公园'}
 s['place_archive']['chosen']=chosen;s['stop_ids'].append('chosen')
 ps[2]['name']='深圳湾公园风筝广场'
 ids=stage(s,ps,[2])[0]['place_ids']
 assert 'alt-0' not in ids and 'alt-2' not in ids and 'chosen' not in ids


def test_reply_requires_complete_recommendation_fields_and_actual_ids():
 from backend.app.conversation_reply import response_format
 payload={'visit_recommendations':[{'choices':[{'place_id':'one'},{'place_id':'two'},{'place_id':'three'}]}]}
 fmt=response_format(payload);schema=fmt['json_schema']['schema']
 assert fmt['json_schema']['strict'] is True
 assert schema['properties']['venue_recommendations']['minItems']==3
 assert set(schema['required'])==set(schema['properties'])
 assert schema['$defs']['VenueRecommendation']['properties']['place_id']['enum']==['one','two','three']
 assert set(schema['$defs']['VenueRecommendation']['required'])=={'place_id','day','minutes','reason'}
