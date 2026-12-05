import asyncio,copy,json
import httpx
from backend.app import agent
from backend.app.native_agent import decode,TOOLS
from backend.app.semantic_agent import compile_meaning
from backend.app.agent_plan import normalize_plan
from test_chat_context_and_draft import trip


def call(name,args,key='c1'):
 return {'id':key,'type':'function','function':{'name':name,'arguments':json.dumps(args,ensure_ascii=False)}}


def test_online_planner_uses_native_tools_and_saved_profile(monkeypatch):
 s=trip();s['mode']='live';seen=[];base=httpx.AsyncClient
 def handler(req):
  body=json.loads(req.content);seen.append(body)
  return httpx.Response(200,json={'model':'fixture-mini','choices':[{'message':{'role':'assistant','content':None,'tool_calls':[call('compare_transport',{'origin_city':'莆田','destination_city':'深圳','purpose':'outbound','timing':{'reference':'calendar_date','date':'2026-12-03','period':'unspecified'}})]}}]})
 monkeypatch.setattr(agent,'model_key',lambda:'fixture-key');monkeypatch.setattr(agent.httpx,'AsyncClient',lambda **kw:base(transport=httpx.MockTransport(handler),**kw))
 trace=[];r=asyncio.run(agent.understand({'session':s,'text':'帮我找去深圳的出行方式','refs':[],'diagnostic_sink':trace}))
 assert seen[0]['messages'][-1]['role']=='user' and seen[0]['messages'][-1]['content']=='帮我找去深圳的出行方式'
 assert seen[0]['tool_choice']=='auto' and 'tools' in seen[0] and 'response_format' not in seen[0]
 assert r['decision'].transport_request['date']=='2026-12-03' and not r['decision'].clarification
 assert trace[0]['tool_calls'][0]['function']['name']=='compare_transport'
 payload=json.loads(seen[0]['messages'][1]['content'])
 assert payload['preferences']['seniors']==1 and 'transport' not in payload['profile']


def test_native_tool_validation_returns_errors_using_tool_protocol(monkeypatch):
 s=trip();s['mode']='live';seen=[];base=httpx.AsyncClient
 def handler(req):
  body=json.loads(req.content);seen.append(body)
  args={'origin_city':'深圳','destination_city':'莆田','purpose':'return','timing':{'reference':'trip_ordinal','value':0 if len(seen)==1 else 2,'period':'afternoon'}}
  return httpx.Response(200,json={'choices':[{'message':{'content':None,'tool_calls':[call('compare_transport',args)]}}]})
 monkeypatch.setattr(agent,'model_key',lambda:'fixture-key');monkeypatch.setattr(agent.httpx,'AsyncClient',lambda **kw:base(transport=httpx.MockTransport(handler),**kw))
 r=asyncio.run(agent.understand({'session':s,'text':'第二天下午回莆田','refs':[]}))
 assert len(seen)==2 and any(m['role']=='tool' and m['tool_call_id']=='c1' for m in seen[1]['messages'])
 assert r['decision'].transport_request['day']==2


def test_native_short_date_finishes_pending_outbound_without_trip_start():
 s=trip();s['profile']['date']=''
 calls=[call('compare_transport',{'origin_city':'莆田','destination_city':'深圳','purpose':'outbound','timing':{'reference':'calendar_date','date':'2026-12-04','period':'unspecified'}})]
 text='帮我找莆田去深圳的交通\n12月4日'
 d=normalize_plan(compile_meaning(decode(calls,s,text),s,text,[],'2026-12-02'),s,text)
 assert d.profile_patch.date=='2026-12-04' and d.transport_request['date']=='2026-12-04'


def test_native_removal_only_removes_the_named_node():
 s=trip();text='删除莆田站'
 d=compile_meaning(decode([call('edit_nodes',{'action':'remove','place_ids':['out-dep'],'binding':'named'})],s,text),s,text,[],'2026-12-02')
 assert d.tasks[0].selected_place_ids==['out-arr']


def test_native_multiple_goals_keep_visit_time_separate_from_return():
 s=trip();text='第二天上午轻松逛一会，下午三点返回莆田'
 calls=[call('plan_visits',{'city':'深圳','days':[2],'goal':'上午短游，老人同行少走路','timing':{'reference':'trip_ordinal','value':2,'period':'morning'}},'a'),call('compare_transport',{'origin_city':'深圳','destination_city':'莆田','purpose':'return','timing':{'reference':'trip_ordinal','value':2,'period':'afternoon','earliest_time':'15:00'}},'b')]
 d=normalize_plan(compile_meaning(decode(calls,s,text),s,text,[],'2026-12-02'),s,text)
 assert [t.intent for t in d.tasks]==['search','plan','transport']
 assert d.tasks[1].planning_start=='09:00' and d.transport_request['not_before']=='15:00'

def test_native_unbound_objects_clarify_before_resolving_dates():
 s=trip();text='把它挪到第二天'
 calls=[call('edit_nodes',{'action':'update','place_ids':['out-dep','out-arr'],'binding':'references','timing':{'reference':'calendar_date','date':'2026-12-04','period':'unspecified'}})]
 m=decode(calls,s,text,[])
 assert not m.goals and m.clarification


def test_native_duplicate_modes_are_one_query():
 s=trip();text='只比较高铁和飞机'
 common={'origin_city':'深圳','destination_city':'莆田','purpose':'return','timing':{'reference':'previous_leg','period':'unspecified'}}
 m=decode([call('compare_transport',{**common,'modes':['rail']},'a'),call('compare_transport',{**common,'modes':['flight']},'b')],s,text)
 assert len(m.goals)==1 and m.goals[0].arguments['modes']==['rail','flight']

def test_native_missing_transport_target_clarifies_instead_of_inventing_return():
 s=trip();s.pop('transport_request',None)
 m=decode([call('update_transport',{'timing':{'reference':'trip_ordinal','value':2,'period':'unspecified'}})],s,'把它挪到第二天')
 assert m.clarification and not m.goals


def test_global_date_misroute_is_repaired_as_transport_update(monkeypatch):
 s=trip();s['mode']='live';s['transport_request']={'id':'return-known','purpose':'return','origin_city':'深圳','destination_city':'莆田','day':2,'date':'2026-12-04'}
 before=copy.deepcopy(s);base=httpx.AsyncClient;plans=[]
 def handler(req):
  body=json.loads(req.content)
  if 'tools' not in body:return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'scope':'transport','question':''})}}]})
  plans.append(body)
  calls=[call('update_profile',{'date':'2026-12-05'})] if len(plans)==1 else [call('update_transport',{'timing':{'reference':'trip_ordinal','value':3,'period':'afternoon','earliest_time':'16:00'}})]
  return httpx.Response(200,json={'choices':[{'message':{'content':None,'tool_calls':calls}}]})
 monkeypatch.setattr(agent,'model_key',lambda:'fixture-key');monkeypatch.setattr(agent.httpx,'AsyncClient',lambda **kw:base(transport=httpx.MockTransport(handler),**kw))
 r=asyncio.run(agent.understand({'session':s,'text':'不是第二天，是第三天返程，下午四点走，其他不变','refs':[]}))
 assert len(plans)==2 and r['decision'].transport_request['day']==3
 assert r['decision'].profile_patch.date is None and s['profile']==before['profile'] and s['stop_ids']==before['stop_ids'] and s['stop_settings']==before['stop_settings']
