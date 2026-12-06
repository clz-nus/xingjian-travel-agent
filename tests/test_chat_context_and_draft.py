import asyncio,copy,json
import httpx,pytest
from backend.app import agent,cities,planning,visit_draft
from backend.app.state import normalize,replace_candidates
from backend.app.providers import demo_places
from backend.app.transport_context import requested_transport,placement
from backend.app.conversation_context import model_context

TEXT='然后我希望在深圳玩两天，第二天下午返回莆田，能帮我安排一下吗'


def trip():
 base=demo_places()[0]
 dep={**base,'id':'out-dep','name':'莆田站','city':'莆田','category':'交通设施;火车站','location':[119.07,25.35]}
 arr={**dep,'id':'out-arr','name':'深圳北站','city':'深圳','location':[114.03,22.61]}
 settings={dep['id']:{'day':1,'kind':'station','minutes':45,'source':'用户设置','not_before':'09:00'},arr['id']:{'day':1,'kind':'station','minutes':20,'source':'用户设置','transport':'rail','journey':{'mode':'rail','from_id':dep['id'],'to_id':arr['id'],'minutes':300,'pending':False,'source':'fixture actual service','departure_time':'09:45','arrival_time':'14:45','date':'2026-12-03','service_number':'D-OUT'}}}
 s=normalize({'id':'chat-context-test','mode':'demo','revision':0,'profile':{'origin_city':'莆田','city':'深圳','date':'2026-12-03','start_time':'09:00','end_time':'22:00','transport':'driving'},'places':[dep,arr],'place_archive':{dep['id']:dep,arr['id']:arr},'stop_ids':[dep['id'],arr['id']],'stop_settings':settings,'messages':[],'plan':None,'active_day':1,'trip_brief':{'days':2,'adults':2,'seniors':1,'styles':['休闲','舒适']}})
 s['applied_arrivals']={'outbound':{'origin_city':'莆田','destination_city':'深圳','day':1,'placement':{'purpose':'outbound','day':1},'label':'D-OUT 莆田→深圳北','managed_ids':[dep['id'],arr['id']]}}
 s['transport_request']={'id':'old-outbound','purpose':'outbound','origin_city':'莆田','destination_city':'深圳','day':1,'day_explicit':True,'position':'start'}
 return s


def patch_providers(monkeypatch):
 async def road(a,b,mode,data_mode):return {'duration_s':600,'duration_minutes':10,'distance_m':2000,'points':[a,b],'source':'fixture map','mode':mode}
 async def search(query,city,mode,*args,**kwargs):
  return [{**demo_places()[0],'id':'visit-'+str(i),'name':city+'游玩点'+str(i),'city':city,'category':'公园','average_visit_minutes':90,'average_visit_source':'fixture average','location':[114.03+i*.001,22.61]} for i in range(4)]
 async def weather(s):return {'city':s['profile']['city'],'days':[],'source':'fixture'}
 monkeypatch.setattr(planning,'get_route',road);monkeypatch.setattr(visit_draft,'get_route',road)
 monkeypatch.setattr(agent,'search_places',search);monkeypatch.setattr(agent,'trip_weather',weather)
 return road


@pytest.mark.parametrize('text',[
 TEXT,'在深圳玩2天，第二天下午回莆田，帮我规划一下',
 '我在深圳玩两天，最后一天下午返回，帮我安排一下',
 '请规划深圳两天行程，第二天14:00从深圳返回莆田',
 '先在深圳玩两天，然后第二天下午回去，能帮我安排吗'])
def test_stay_and_return_are_independent_tasks(text):
 s=trip();d=agent.rule_decision({'session':s,'text':text,'refs':[]})
 r=d.transport_request
 assert (r['origin_city'],r['destination_city'],r['day'],r['not_before'])==('深圳','莆田',2,'14:00')
 assert d.profile_patch.city in (None,'深圳') and d.profile_patch.date is None
 assert any(t.intent=='search' and t.city=='深圳' for t in d.tasks)
 assert any(t.intent=='plan' and t.use_search_results for t in d.tasks)
 assert any(t.arrival_advice for t in d.tasks)
 assert d.selected_place_ids is None


def test_return_period_does_not_inherit_first_day_visit_period():
 s=trip();r=requested_transport(s,'第一天上午去公园，第二天下午返回莆田')
 assert r['day']==2 and r['not_before']=='14:00'
 assert not requested_transport(s,'第二天回酒店休息')


def test_followup_return_change_keeps_explicit_day():
 s=trip();s['trip_brief']['days']=4;s['transport_request']=requested_transport(s,'第二天下午从深圳回莆田')
 r=requested_transport(s,'回程改为晚上')
 assert r['day']==2 and r['not_before']=='18:00' and r['destination_city']=='莆田'
 s['transport_request']=r
 r=requested_transport(s,'再查一下返程')
 assert r['day']==2 and r['not_before']=='18:00'


def test_model_context_separates_committed_from_visible_choices():
 s=trip();s['messages']=[{'role':'user','text':'旧预算1000，旧日期随便'},{'role':'assistant','text':'旧去程候选班次列表'}]
 c=model_context(s,TEXT)
 assert 'turn_contract' not in c
 assert c['temporal_context']['viewing_day']==1
 assert c['temporal_context']['day_calendar'][1]['date']=='2026-12-04'
 assert c['committed_transport'][0]['label'].startswith('D-OUT')
 assert '旧预算' not in json.dumps(c,ensure_ascii=False)
 assert c['temporal_context']['planned_days']==2


def test_even_wrong_model_plan_cannot_reapply_outbound_or_drop_visits(monkeypatch):
 s=trip();captured={};client_class=httpx.AsyncClient
 wrong={'intent':'transport','profile_patch':{'city':'莆田','origin_city':'深圳','date':'2026-12-04','start_time':'14:00'},'active_day':1,'stop_updates':[{'place_id':'out-dep','day':2}],
 'journey_action':{'action':'apply','option_id':'old-outbound'},'tasks':[{'intent':'transport','arrival_advice':True}]}
 def handler(req):
  captured.update(json.loads(req.content));return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(wrong)}}]})
 monkeypatch.setattr(agent,'model_key',lambda:'fixture-key');monkeypatch.setattr(agent.httpx,'AsyncClient',lambda **kw:client_class(transport=httpx.MockTransport(handler),**kw))
 result=asyncio.run(agent.understand({'session':s,'text':TEXT,'refs':[]}));d=result['decision']
 assert not d.transport_request and not d.profile_patch.model_fields_set
 assert not d.journey_action and not d.stop_updates
 assert result.get('model_diagnostic') and d.reply and result['agent_owned']
 payload=json.loads(captured['messages'][1]['content'])
 assert 'turn_contract' not in payload
 assert payload['committed_transport'][0]['day']==1


def test_exact_compound_execution_preserves_outbound_plans_both_days_and_queries_return(monkeypatch):
 s=trip();patch_providers(monkeypatch);before=copy.deepcopy(s);seen=[]
 async def compare(state,a,b,*,selectable):
  seen.append((state['profile'].copy(),state['place_archive'][a]['city'],state['place_archive'][b]['city']))
  return {'from_id':a,'to_id':b,'options':[{'option_id':'return-choice','mode':'rail','available':True,'label':'D-RETURN 深圳北→莆田','route':{'duration_minutes':250},'selected_service':{'service_number':'D-RETURN','departure_time':'16:00','arrival_time':'20:10','duration_minutes':250,'date':state['profile']['date']}}]}
 async def locate(city,mode):return {'city':city,'location':[114.03,22.61] if city=='深圳' else [119.07,25.35],'province':'广东' if city=='深圳' else '福建'}
 monkeypatch.setattr(cities,'compare',compare);monkeypatch.setattr(cities,'locate_city',locate)
 async def run():
  s['plan']=await planning.build_plan(s)
  d=agent.rule_decision({'session':s,'text':TEXT,'refs':[]})
  return await agent.execute({'session':s,'decision':d,'text':TEXT,'refs':[]})
 result=asyncio.run(run())
 assert s['profile']==before['profile']
 assert s['applied_arrivals']==before['applied_arrivals']
 for pid,pref in before['stop_settings'].items():
  assert s['stop_settings'][pid]['day']==pref['day']
  assert s['stop_settings'][pid]['minutes']==pref['minutes']
  assert s['stop_settings'][pid].get('journey')==pref.get('journey')
 visits=[p for day in s['plan']['days'] for p in day['stops'] if p['place_id'].startswith('visit-')]
 assert not visits and s['stop_ids']==before['stop_ids']
 assert {g['day'] for g in s['visit_recommendations']}=={1,2}
 assert all(len(g['choices'])>=3 for g in s['visit_recommendations'])
 outbound_arrival=next(p for p in s['plan']['stops'] if p['place_id']=='out-arr')['departure']
 assert all(p['arrival']>=outbound_arrival for p in visits if p['day']==1)
 assert all(p['departure']<='14:00' for p in visits if p['day']==2)
 assert seen[0][0]['date']=='2026-12-04' and seen[0][0]['start_time']=='14:00'
 assert seen[0][1:]==('深圳','莆田')
 assert s['arrival_options']['origin_city']=='深圳' and s['arrival_options']['destination_city']=='莆田'
 assert s['arrival_options']['placement']['day']==2 and s['active_day']==2
 assert '当前游玩安排' in result['answer'] and 'D-RETURN' in result['answer']
 assert 'D-OUT' not in result['answer']
 assert not s['pending_insertions']
 assert all(t['status']=='done' for t in s['task_report'])


def test_return_only_does_not_add_unasked_visits():
 s=trip();d=agent.rule_decision({'session':s,'text':'只查第二天下午从深圳回莆田的高铁','refs':[]})
 assert not any(t.intent in ('search','plan') for t in d.tasks)
 assert d.transport_request['day']==2


@pytest.mark.parametrize('intent',['multi_task','compound','itinerary_planning'])
def test_compound_model_wrapper_keeps_all_tasks(intent):
 d=agent.parse_decision(json.dumps({'intent':intent,'tasks':[{'intent':'search_places','city':'深圳','query':'公园'},{'intent':'plan_itinerary','use_search_results':True},{'intent':'compare_transport','arrival_advice':True}]}))
 assert [t.intent for t in d.tasks]==['search','plan','transport']


def test_unknown_unsupported_operation_still_rejected():
 with pytest.raises(ValueError):agent.parse_decision(json.dumps({'intent':'unsupported_delete_everything'}))


def test_no_search_results_does_not_claim_station_only_plan_is_complete(monkeypatch):
 s=trip();patch_providers(monkeypatch)
 with pytest.raises(ValueError,match='游玩地点'):asyncio.run(visit_draft.draft_visits(s,[]))
