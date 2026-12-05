import asyncio,copy,json
import httpx,pytest
from backend.app import agent
from backend.app.agent_plan import normalize_plan,resolve_day,PlanIssue
from backend.app.conversation_context import model_context
from test_chat_context_and_draft import trip

SCREENSHOT='接下来我想第二天在深圳玩一会然后下午返回莆田，选什么出行方式好'


def semantic_plan():
 return {'understanding':'保留已选去程，在行程第2天深圳短游，下午深圳返回莆田并比较交通。','goals':['第2天深圳短游','第2天下午返回莆田'],
 'tasks':[{'task_id':'search','intent':'search','city':'深圳','query':'公园','target_days':[2]},
 {'task_id':'visit','intent':'plan','use_search_results':True,'target_days':[2],'planning_goal':'第2天轻松玩一会，下午返程','depends_on':['search']},
 {'task_id':'return','intent':'transport','arrival_advice':True,'depends_on':['visit'],'transport_request':{'origin_city':'深圳','destination_city':'莆田','purpose':'return','day_reference':{'kind':'trip_day','day':2,'source_text':'第二天'},'not_before':'14:00'}}]}


def fake_model(monkeypatch,responses):
 seen=[];base=httpx.AsyncClient;active={}
 def handler(req):
  body=json.loads(req.content)
  name=body.get('response_format',{}).get('json_schema',{}).get('name')
  if name=='trip_time_constraints':
   payload=json.loads(body['messages'][1]['content']);times=[]
   for g in payload['goals']:
    index=int(g['goal_id'].split('-')[-1])-1;when=active['frame']['goals'][index]['when']
    times.append({'goal_id':g['goal_id'],'period':when.get('period','unspecified'),'exact_clock':when.get('exact_clock',''),'reason':'fixture','date_changed':True,'relation':when['relation'],'value':when.get('value'),'calendar_date':when.get('calendar_date',''),'segment_id':when.get('segment_id',''),'source_quote':when.get('source_quote','')})
   return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'times':times})}}]})
  if name=='trip_transport_intent':
   payload=json.loads(body['messages'][1]['content'])
   requests=[{'goal_id':g['goal_id'],'operation':'compare','purpose':'return','origin_city':'深圳','destination_city':'莆田','modes':[],'option_id':'','option_number':None,'question':'','reason':'fixture'} for g in payload['goals']]
   return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'requests':requests})}}]})
  seen.append(body)
  payload=copy.deepcopy(responses[min(len(seen)-1,len(responses)-1)])
  if payload.get('tasks'):
   route=payload['tasks'][-1]['transport_request'];bad_date=route.get('date')
   when={'relation':'calendar_date','calendar_date':bad_date,'source_quote':'第二天','date_changed':True} if bad_date else {'relation':'trip_ordinal','value':2,'source_quote':'第二天','date_changed':True,'period':'unspecified'}
   payload={'understanding':'第2天短游后深圳返回莆田','goals':[{'goal_id':'visit','effect':'request','action':'visit_plan','source_quote':'第二天','when':when,'arguments':{'query':'公园','city':'深圳'}},{'goal_id':'back','effect':'request','action':'transport_compare','source_quote':'第二天','when':{**when,'period':'afternoon'},'arguments':{'origin_city':'深圳','destination_city':'莆田','purpose':'return'},'depends_on':['visit']}]}
  active['frame']=payload
  return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(payload)}}]})
 monkeypatch.setattr(agent,'model_key',lambda:'fixture-key')
 monkeypatch.setattr(agent.httpx,'AsyncClient',lambda **kw:base(transport=httpx.MockTransport(handler),**kw))
 return seen


def test_online_agent_never_calls_rule_interpreters_and_resolves_second_day(monkeypatch):
 s=trip();s['mode']='live';s['trip_brief']['days']=1;before=copy.deepcopy(s)
 def forbidden(*args):raise AssertionError('Online agent invoked old text matching')
 monkeypatch.setattr(agent,'rule_decision',forbidden);monkeypatch.setattr(agent,'orchestrate_decision',forbidden)
 seen=fake_model(monkeypatch,[semantic_plan()])
 r=asyncio.run(agent.understand({'session':s,'text':SCREENSHOT,'refs':[]}));d=r['decision']
 assert r['agent_owned'] and not r.get('model_diagnostic') and len(seen)==1
 assert d.transport_request['day']==2 and d.transport_request['date']=='2026-12-04'
 assert d.brief_patch['days']==2 and d.profile_patch.date is None
 assert s['profile']==before['profile'] and s['stop_ids']==before['stop_ids']
 assert d.tasks[1].target_days==[2]
 payload=json.loads(seen[0]['messages'][1]['content'])
 assert 'turn_contract' not in payload and payload['temporal_context']['viewing_day']==1


def test_trip_second_day_is_not_calendar_tomorrow():
 s=trip()
 assert resolve_day({'kind':'trip_day','day':2},s)==2
 assert resolve_day({'kind':'calendar_date','date':'2026-12-03'},s)==1


def test_cross_midnight_arrival_next_day_uses_actual_arrival_day():
 s=trip();s['plan']={'stops':[{'place_id':'out-arr','day':1,'arrival_day_offset':1,'departure_day_offset':1}]}
 assert resolve_day({'kind':'relative_to_arrival','anchor_id':'outbound','offset':1},s)==3


def test_missing_temporal_anchor_is_not_defaulted_to_day_one():
 s=trip();raw=semantic_plan();raw['tasks']=raw['tasks'][-1:];raw['tasks'][0]['depends_on']=[];raw['tasks'][0]['transport_request'].pop('day_reference')
 s.pop('transport_request',None)
 with pytest.raises(PlanIssue,match='所属天'):normalize_plan(agent.parse_decision(json.dumps(raw)),s,SCREENSHOT)


def test_date_and_day_conflict_rejected_before_tools():
 s=trip();raw=semantic_plan();raw['tasks'][-1]['transport_request']['date']='2026-12-03'
 with pytest.raises(PlanIssue,match='日期冲突'):normalize_plan(agent.parse_decision(json.dumps(raw)),s,SCREENSHOT)


def test_structured_validation_feedback_repairs_model_plan_without_rules(monkeypatch):
 s=trip();s['mode']='live';bad=semantic_plan();bad['tasks'][-1]['transport_request']['date']='2026-11-03'
 seen=fake_model(monkeypatch,[bad,semantic_plan()])
 r=asyncio.run(agent.understand({'session':s,'text':SCREENSHOT,'refs':[]}))
 assert len(seen)==2 and r['decision'].transport_request['date']=='2026-12-04'
 assert '校验未通过' in seen[1]['messages'][-1]['content']


def test_ambiguous_object_only_clarifies_and_preserves_plan(monkeypatch):
 s=trip();before=copy.deepcopy(s)
 fake_model(monkeypatch,[{'understanding':'需要移动一个未明确的节点。','clarification':'你指的是哪个地点？请点选后再告诉我。','intent':'chat','reply':'你指的是哪个地点？'}])
 r=asyncio.run(agent.understand({'session':s,'text':'把它挪到第二天','refs':[]}))
 result=asyncio.run(agent.execute({'session':s,'text':'把它挪到第二天','decision':r['decision'],'refs':[],'agent_owned':True}))
 assert s['stop_ids']==before['stop_ids'] and s['profile']==before['profile'] and s['stop_settings']==before['stop_settings']
 assert '哪个地点' in result['answer'] and s['conversation_state']['pending_question']
 assert model_context(s,'指的是莲花山公园')['last_semantic_turn']['pending_request']=='把它挪到第二天'


def test_model_network_failure_does_not_execute_rule_guess(monkeypatch):
 s=trip();s['mode']='live';monkeypatch.setattr(agent,'model_key',lambda:'fixture-key');base=httpx.AsyncClient
 def fail(req):raise httpx.ConnectError('test unavailable')
 monkeypatch.setattr(agent.httpx,'AsyncClient',lambda **kw:base(transport=httpx.MockTransport(fail),**kw))
 r=asyncio.run(agent.understand({'session':s,'text':SCREENSHOT,'refs':[]}))
 assert r.get('model_diagnostic') and r['decision'].reply and not r['decision'].tasks and not r['decision'].transport_request


def test_only_second_day_free_node_uses_agent_scope():
 s=trip();raw={'day_reference':{'kind':'trip_day','day':2},'intent':'update','free_nodes':[{'content':'午休','minutes':30}]}
 d=normalize_plan(agent.parse_decision(json.dumps(raw)),s,'第二天加半小时午休')
 assert d.tasks[0].free_nodes[0].day==2


def test_independent_traffic_tasks_keep_directions_days_and_dependencies():
 s=trip();raw={'tasks':[{'task_id':'out','intent':'transport','arrival_advice':True,'transport_request':{'purpose':'outbound','origin_city':'莆田','destination_city':'深圳','day':1}}, {'task_id':'back','intent':'transport','arrival_advice':True,'transport_request':{'purpose':'return','origin_city':'深圳','destination_city':'莆田','day':2}}]}
 d=normalize_plan(agent.parse_decision(json.dumps(raw)),s,'分别比较去程和第二天返程')
 assert [t.transport_request['day'] for t in d.tasks]==[1,2]
 assert [t.transport_request['date'] for t in d.tasks]==['2026-12-03','2026-12-04']


def test_unrequested_profile_default_needs_agent_repair_not_overwrite():
 s=trip();raw=semantic_plan();raw['profile_patch']={'date':'2026-12-04'}
 with pytest.raises(PlanIssue,match='修改依据'):normalize_plan(agent.parse_decision(json.dumps(raw)),s,SCREENSHOT)


def test_explicit_budget_change_keeps_other_preferences_and_committed_transport():
 s=trip();raw={'intent':'update','brief_patch':{'budget_per_person':1500},'change_evidence':{'brief.budget_per_person':'预算改成1500'}}
 d=normalize_plan(agent.parse_decision(json.dumps(raw)),s,'预算改成1500，其他不动')
 assert d.brief_patch=={'budget_per_person':1500} and not d.stop_updates


def test_invalid_dependency_cycle_goes_back_to_agent():
 s=trip();raw=semantic_plan();raw['tasks'][0]['depends_on']=['return']
 with pytest.raises(PlanIssue,match='循环'):normalize_plan(agent.parse_decision(json.dumps(raw)),s,SCREENSHOT)
