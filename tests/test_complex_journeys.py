import asyncio,copy
import pytest
from backend.app.state import revise_trip,normalize
from backend.app import planning
from backend.app.conversation_context import dialogue_context
from test_itinerary_revision import fixture
from test_chat_context_and_draft import patch_providers


def prepared(monkeypatch):
 s=fixture();patch_providers(monkeypatch);s['plan']=asyncio.run(planning.build_plan(s));normalize(s);return s


def test_switching_ground_mode_does_not_replace_committed_rail_with_road(monkeypatch):
 s=prepared(monkeypatch);before=copy.deepcopy(s['stop_settings']['out-arr']['journey'])
 asyncio.run(revise_trip(s,{**s['profile'],'transport':'walking'},s['stop_ids']))
 assert s['stop_settings']['out-arr']['transport']=='rail'
 assert s['stop_settings']['out-arr']['journey']==before
 leg=next(x for x in s['plan']['legs'] if x['to_id']=='out-arr')
 assert leg['mode']=='rail' and leg['duration_minutes']==300
 assert s['plan']['walking_m']<10000


def test_manual_duration_change_invalidates_marked_arrangement(monkeypatch):
 s=prepared(monkeypatch);s['confirmed']=True;s['confirmed_at']='old-mark'
 asyncio.run(revise_trip(s,s['profile'],s['stop_ids'],{'old-visit':{'minutes':135,'source':'用户设置'}}))
 assert s['stop_settings']['old-visit']['minutes']==135
 assert not s['confirmed'] and s['confirmed_at'] is None


def test_rejected_day_shrink_is_atomic_and_keeps_return_and_meals(monkeypatch):
 s=prepared(monkeypatch);before=copy.deepcopy(s)
 with pytest.raises(ValueError,match='超出'):asyncio.run(revise_trip(s,s['profile'],s['stop_ids'],brief_patch={'days':1}))
 assert s==before


def test_preferences_preserve_user_specified_stay_and_train(monkeypatch):
 s=prepared(monkeypatch)
 asyncio.run(revise_trip(s,s['profile'],s['stop_ids'],{'old-visit':{'minutes':85,'source':'用户设置'}}))
 asyncio.run(revise_trip(s,s['profile'],s['stop_ids'],brief_patch={'styles':['经济'],'dietary':'不吃辣'}))
 assert s['stop_settings']['old-visit']['minutes']==85
 assert s['stop_settings']['out-arr']['journey']['service_number']=='D-OUT'


def test_web_knowledge_only_turn_keeps_followup_context_without_venue_candidates():
 s=fixture();s['messages']=[{'role':'user','text':'英歌舞是什么，先介绍即可'},{'role':'assistant','text':'英歌舞是民俗表演，旧报道不代表现在举办。','sources':[{'title':'文化资料','url':'https://example.org/culture'}]}]
 s['web_research']={'query':'英歌舞','summary':'英歌舞是民俗表演','sources':[{'id':'w1','title':'文化资料','url':'https://example.org/culture'}]}
 s['visit_recommendations']=[];s['meal_suggestions']=[]
 context=dialogue_context(s)
 assert context['recent_dialogue'][-1]['text'].startswith('英歌舞')
 assert context['recent_knowledge']['query']=='英歌舞'


def test_reapplying_unchanged_arrangement_keeps_mark(monkeypatch):
 s=prepared(monkeypatch)
 asyncio.run(revise_trip(s,s['profile'],s['stop_ids']))
 s['confirmed']=True;s['confirmed_at']='existing-mark'
 asyncio.run(revise_trip(s,s['profile'],s['stop_ids']))
 assert s['confirmed'] and s['confirmed_at']=='existing-mark'


def test_switching_ground_mode_preserves_flight_and_clears_road_override(monkeypatch):
 s=prepared(monkeypatch)
 s['stop_settings']['out-arr']['transport']='flight'
 s['stop_settings']['out-arr']['journey']['mode']='flight'
 s['stop_settings']['old-visit']['transport']='driving'
 asyncio.run(revise_trip(s,{**s['profile'],'transport':'walking'},s['stop_ids']))
 assert s['stop_settings']['out-arr']['transport']=='flight'
 assert s['stop_settings']['old-visit']['transport'] is None


def test_update_and_compare_same_return_are_one_query():
 import json
 from backend.app.native_agent import decode
 from backend.app.semantic_agent import compile_meaning
 from backend.app.agent_plan import normalize_plan
 s=fixture()
 timing={'reference':'trip_ordinal','value':2,'period':'evening'}
 calls=[{'id':'update','function':{'name':'update_transport','arguments':json.dumps({'timing':timing,'modes':['rail']})}},{'id':'compare','function':{'name':'compare_transport','arguments':json.dumps({'origin_city':'深圳','destination_city':'莆田','purpose':'return','timing':timing,'modes':['rail']})}}]
 text='第二天晚上回莆田，先比较高铁，不要应用'
 d=normalize_plan(compile_meaning(decode(calls,s,text),s,text,[],'2026-12-04'),s,text)
 routes=[t for t in d.tasks if t.arrival_advice]
 assert len(routes)==1 and routes[0].transport_request['day']==2


def test_conflicting_move_target_and_original_day_rejected():
 from backend.app.semantic_agent import Meaning,Goal,TimeMeaning,compile_meaning
 from backend.app.agent_plan import PlanIssue
 s=fixture()
 g=Goal(goal_id='move',effect='request',action='node_move',subject_ids=['old-visit'],subject_basis='named',source_quote='原第二天公园移到第三天',when=TimeMeaning(relation='trip_ordinal',value=2,clock_is_bound=True),arguments={'day':3,'position':'end'})
 with pytest.raises(PlanIssue,match='目标天'):compile_meaning(Meaning(understanding='移动',goals=[g]),s,'原第二天公园移到第三天',[],'2026-12-04')


def test_failed_knowledge_search_does_not_discard_independent_duration_edit(monkeypatch):
 from backend.app import agent,travel_research
 s=prepared(monkeypatch)
 async def fail(request):return {'query':request['query'],'status':'unavailable','message':'查询超时','sources':[]}
 monkeypatch.setattr(travel_research,'search_web',fail)
 d=agent.Decision(tasks=[agent.DecisionStep(task_id='edit',intent='update',stop_updates=[agent.StopUpdate(place_id='old-visit',minutes=70)]),agent.DecisionStep(task_id='web',web_research={'query':'当地文化','day':2,'nearby':False})])
 asyncio.run(agent.execute({'session':s,'text':'缩短到70分钟，另外介绍当地文化','decision':d,'refs':[],'agent_owned':True}))
 assert s['stop_settings']['old-visit']['minutes']==70
 assert s['web_research']['status']=='unavailable' and not s.get('knowledge_recommendations')


@pytest.mark.parametrize('allowed', [[],[2]])
def test_semantic_clear_day_check_distinguishes_preserve_from_replace(monkeypatch,allowed):
 import json,httpx
 from backend.app import agent
 from backend.app.revision_consent import review_replacement_scope
 real=httpx.AsyncClient
 async def handler(req):return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'clear_days':allowed,'reason':'范围核对'})}}]})
 monkeypatch.setattr(agent,'model_key',lambda:'fixture')
 monkeypatch.setattr(agent.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
 calls=[{'id':'edit','function':{'name':'revise_itinerary','arguments':json.dumps({'total_days':3,'replace_days':[2],'return_day':3})}}]
 asyncio.run(review_replacement_scope(calls,fixture(),'扩天，第二天照旧' if not allowed else '取消第二天全部安排'))
 assert json.loads(calls[0]['function']['arguments'])['replace_days']==allowed


def test_api_manual_edit_chat_edit_history_and_stale_request_sequence(client,monkeypatch):
 from backend.app import main,agent
 patch_providers(monkeypatch)
 created=client.post('/api/v1/conversations',json={'mode':'demo'}).json()
 s=fixture();s['id']=created['id'];s=main.store.save(s,0);path='/api/v1/conversations/'+s['id']
 # Move one node while extending days in the same atomic manual revision.
 r=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':s['stop_ids'],'brief_patch':{'days':3},'stop_settings':{'old-visit':{'day':3}}})
 assert r.status_code==200,r.text
 s=r.json();old_revision=s['revision']
 async def invoke(payload):
  d=agent.Decision(tasks=[agent.DecisionStep(task_id='edit',intent='update',stop_updates=[agent.StopUpdate(place_id='old-visit',minutes=80 if '80' in payload['text'] else 60,source='用户设置')])])
  return {**await agent.execute({**payload,'decision':d,'agent_owned':True}),'engine':'controlled-complex-test'}
 monkeypatch.setattr(main.graph,'ainvoke',invoke)
 def send(text,edit=''):
  nonlocal s
  response=client.post(path+'/turns',json={'expected_revision':s['revision'],'text':text,'client_request_id':text,'edit_message_id':edit,'references':[]})
  assert response.status_code==200,response.text
  events=client.get('/api/v1/turns/'+response.json()['turn_id']+'/events').text
  assert 'turn.completed' in events,events
  s=client.get(path).json()
 send('把原公园缩短到60分钟')
 message=next(m['id'] for m in s['messages'] if m['role']=='user')
 moved=client.post(path+'/move-stop',json={'expected_revision':s['revision'],'place_id':'old-visit','day':2,'position':'end'})
 assert moved.status_code==200,moved.text
 s=moved.json();assert s['stop_settings']['old-visit']['day']==2
 stale=client.post(path+'/move-stop',json={'expected_revision':old_revision,'place_id':'old-visit','day':1,'position':'end'})
 assert stale.status_code==409 and main.store.get(s['id'])['revision']==s['revision']
 # Editing the earlier chat must discard the later manual move as well.
 send('把原公园缩短到80分钟',message)
 assert s['stop_settings']['old-visit']['minutes']==80 and s['stop_settings']['old-visit']['day']==3
 assert all('60分钟' not in m['text'] and '移到第 2 天' not in m['text'] for m in s['messages'])
 assert s['stop_settings']['out-arr']['journey']['service_number']=='D-OUT'
 before_undo=s['revision'];send('撤销')
 assert s['revision']==before_undo+1 and s['stop_settings']['old-visit']['day']==3
 assert s['stop_settings']['old-visit']['minutes'] not in (60,80)


def test_duration_only_operation_does_not_reset_existing_node_to_day_one(monkeypatch):
 from backend.app import agent
 s=prepared(monkeypatch)
 d=agent.Decision(tasks=[agent.DecisionStep(task_id='duration',intent='update',stop_updates=[agent.StopUpdate(place_id='old-visit',minutes=100)])])
 asyncio.run(agent.execute({'session':s,'decision':d,'text':'只改停留100分钟','refs':[],'agent_owned':True}))
 assert s['stop_settings']['old-visit']['minutes']==100 and s['stop_settings']['old-visit']['day']==2
