import asyncio,copy,json,runpy
from pathlib import Path
from backend.app import agent,planning
from backend.app.native_agent import decode
from backend.app.semantic_agent import compile_meaning
from backend.app.agent_plan import normalize_plan
from test_chat_context_and_draft import trip,patch_providers
TEXT='景点有点多，我希望多玩一天，帮我将第二天的行程先取消，我希望第二天改成早上去市民中心公园，下午去深圳海边海钓，你看看有没有推荐的。然后第三天再回去'
def fixture():
 s=trip();s['profile']['date']='2026-12-04';s['active_day']=2;s['stop_settings']['out-arr']['journey']['date']='2026-12-04'
 p={**s['place_archive']['out-arr'],'id':'old-visit','name':'原第二天公园','category':'公园'}
 dep={**s['place_archive']['out-arr'],'id':'back-dep'};arr={**s['place_archive']['out-dep'],'id':'back-arr'}
 for p in [p,dep,arr]:s['place_archive'][p['id']]=p;s['places'].append(p);s['stop_ids'].append(p['id'])
 s['stop_settings'].update({'old-visit':{'day':2,'kind':'visit','minutes':90},'back-dep':{'day':2,'kind':'station','minutes':45,'not_before':'15:00'},'back-arr':{'day':2,'kind':'station','minutes':20,'transport':'rail','journey':{'mode':'rail','from_id':'back-dep','to_id':'back-arr','minutes':300,'date':'2026-12-05','departure_time':'15:45','arrival_time':'20:45','service_number':'D-OLD','pending':False,'source':'synthetic service'}}})
 s['applied_arrivals']['return']={'origin_city':'深圳','destination_city':'莆田','day':2,'segment_key':'return-key','placement':{'purpose':'return','day':2},'managed_ids':['back-dep','back-arr'],'label':'旧返程'}
 s['transport_request']={'id':'return-key','purpose':'return','origin_city':'深圳','destination_city':'莆田','day':2,'date':'2026-12-05','day_explicit':True,'not_before':'14:00','position':'after'}
 return s

def test_replace_second_day_preserves_outbound_moves_return_and_only_adds_named_choice(monkeypatch):
 s=fixture();patch_providers(monkeypatch);before=copy.deepcopy(s)
 async def search(query,city,mode,*args):
  return [{**s['place_archive']['old-visit'],'id':'new-park','name':'深圳市民中心公园','city':'深圳'}] if query=='市民中心公园' else [{**s['place_archive']['old-visit'],'id':'fishing-'+str(i),'name':'海钓备选'+str(i),'city':'深圳'} for i in range(3)]
 monkeypatch.setattr(agent,'search_places',search)
 def call(tool_name,**a):return {'id':tool_name,'function':{'name':tool_name,'arguments':json.dumps(a)}}
 calls=[call('plan_visits',city='深圳',days=[2],goal='下午海钓备选',queries=['海钓'],timing={'reference':'trip_ordinal','value':2,'period':'afternoon'}),call('schedule_place',name='市民中心公园',city='深圳',timing={'reference':'trip_ordinal','value':2,'period':'morning'},position='start'),call('revise_itinerary',total_days=3,replace_days=[2],return_day=3,reason='增加一天、替换第二天并推迟返程')]
 d=normalize_plan(compile_meaning(decode(calls,s,TEXT),s,TEXT,[],'2026-12-03'),s,TEXT)
 r=asyncio.run(agent.execute({'session':s,'decision':d,'text':TEXT,'refs':[],'agent_owned':True}))
 assert s['trip_brief']['days']==3 and len(s['plan']['days'])==3
 assert s['stop_ids'][:2]==before['stop_ids'][:2]
 assert all(s['stop_settings'][pid]==before['stop_settings'][pid] for pid in before['stop_ids'][:2])
 assert 'old-visit' not in s['stop_ids'] and 'new-park' in s['stop_ids']
 assert s['stop_settings']['new-park']['day']==2 and s['stop_settings']['new-park']['not_before']=='09:00'
 assert all(pid not in s['stop_ids'] for pid in ['back-dep','back-arr'])
 assert 'return' not in s['applied_arrivals']
 assert s['plan']['days'][2]['stops']==[] and s['plan']['days'][2]['legs']==[]
 assert s['transport_request']['selection_status']=='unselected'
 assert s['transport_request']['day']==3 and s['transport_request']['date']=='2026-12-06'
 assert len(s['visit_recommendations'][0]['choices'])==3 and all(not pid.startswith('fishing') for pid in s['stop_ids'])
 assert s['visit_recommendations'][0]['available_slots'][0]['start']>='14:00'



def test_last_day_uses_new_total_even_if_revision_call_comes_later():
 s=fixture()
 calls=[{'id':'query','function':{'name':'compare_transport','arguments':json.dumps({'origin_city':'深圳','destination_city':'莆田','purpose':'return','timing':{'reference':'last_day','period':'afternoon'}})}},{'id':'resize','function':{'name':'revise_itinerary','arguments':json.dumps({'total_days':3,'replace_days':[2],'return_day':3,'reason':'多玩一天'})}}]
 d=normalize_plan(compile_meaning(decode(calls,s,TEXT),s,TEXT,[],'2026-12-03'),s,TEXT)
 route=next(t.transport_request for t in d.tasks if t.arrival_advice)
 assert route['day']==3 and route['date']=='2026-12-06'
 assert d.tasks[0].itinerary_revision


def test_native_planner_review_completes_partial_structural_draft(monkeypatch):
 import httpx
 from backend.app.agent_plan import understand_plan
 s=fixture();base=httpx.AsyncClient;seen=[]
 def call(i,n,a):return {'id':i,'type':'function','function':{'name':n,'arguments':json.dumps(a)}}
 structure=call('structure','revise_itinerary',{'total_days':3,'replace_days':[2],'return_day':3,'reason':'延长行程并更换第二天'})
 extra=[call('park','schedule_place',{'name':'市民中心公园','city':'深圳','timing':{'reference':'trip_ordinal','value':2,'period':'morning'},'position':'start'}),call('fishing','find_places',{'city':'深圳','query':'海钓','timing':{'reference':'trip_ordinal','value':2,'period':'afternoon'}})]
 def handler(req):
  body=json.loads(req.content)
  if 'clear_days' in body['messages'][0]['content']:
   return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'clear_days':[2],'reason':'用户明确取消第二天'})}}]})
  if body.get('response_format',{}).get('json_schema',{}).get('name')=='selection_consent':
   data=json.loads(body['messages'][1]['content']);return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'decisions':[{'call_id':c['id'],'approved':True,'reason':'用户明确指定公园'} for c in data['proposed_selections']]})}}]})
  seen.append(body)
  return httpx.Response(200,json={'choices':[{'message':{'role':'assistant','content':None,'tool_calls':[structure] if len(seen)==1 else [structure,*extra]}}]})
 monkeypatch.setattr(agent,'model_key',lambda:'synthetic-test')
 monkeypatch.setattr(agent.httpx,'AsyncClient',lambda **kw:base(transport=httpx.MockTransport(handler),**kw))
 from backend.app import agent_plan
 monkeypatch.setattr(agent_plan,'reasoning_enabled',lambda:False)
 r=asyncio.run(understand_plan({'session':s,'text':TEXT,'refs':[]}));d=r['decision']
 assert not r.get('model_diagnostic')
 assert any(t.itinerary_revision for t in d.tasks) and any(t.named_place for t in d.tasks)
 assert any(t.use_search_results and t.planning_start=='14:00' and t.target_days==[2] for t in d.tasks)
 assert len(seen)==2 and any('尚未执行的草案' in m['content'] for m in seen[-1]['messages'] if m['role']=='developer')


def test_revision_sets_return_context_even_when_an_outbound_query_is_open(monkeypatch):
 from backend.app.itinerary_revision import revise_days
 s=fixture();patch_providers(monkeypatch)
 s['transport_request']={'id':'old-out','purpose':'outbound','origin_city':'莆田','destination_city':'深圳','day':1}
 asyncio.run(revise_days(s,{'total_days':3,'replace_days':[2],'return_day':3}))
 assert s['transport_request']['purpose']=='return' and s['transport_request']['day']==3
 assert s['transport_request']['origin_city']=='深圳' and s['transport_request']['destination_city']=='莆田'
 assert s['applied_arrivals']['outbound']['day']==1
