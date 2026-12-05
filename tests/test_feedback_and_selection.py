import asyncio,copy,json
import httpx,pytest
from backend.app import agent,planning
from backend.app.itinerary_revision import revise_days
from backend.app.recommendations import stage,exclude,available_slots
from backend.app.native_agent import decode
from backend.app.semantic_agent import compile_meaning
from backend.app.agent_plan import normalize_plan
from backend.app.selection_consent import review_selection
from test_itinerary_revision import fixture
from test_chat_context_and_draft import patch_providers


def test_feedback_only_replaces_alternatives_without_occupying_time(monkeypatch):
 s=fixture();patch_providers(monkeypatch)
 asyncio.run(revise_days(s,{'total_days':3,'replace_days':[2],'return_day':3}))
 s['active_day']=2;before=copy.deepcopy(s)
 calls=[{'id':'refine','function':{'name':'find_places','arguments':json.dumps({'city':'深圳','query':'海钓码头','search_scope':'city','timing':{'reference':'view_day','period':'afternoon'}})}}]
 text='有没有海边的海钓内容，这个看上去还在市内'
 d=normalize_plan(compile_meaning(decode(calls,s,text),s,text,[],'2026-12-03'),s,text)
 asyncio.run(agent.execute({'session':s,'text':text,'refs':[],'decision':d,'agent_owned':True}))
 assert s['stop_ids']==before['stop_ids'] and s['stop_settings']==before['stop_settings']
 assert s['plan']==before['plan'] and s['plan']['days'][2]['stops']==[]
 assert s['plan']['days'][2]['legs']==[]
 assert s['transport_request']['selection_status']=='unselected'
 assert len(s['visit_recommendations'][0]['choices'])>=3
 assert all(c['not_before']=='14:00' for c in s['visit_recommendations'][0]['choices'])
 assert not s['pending_insertions']


def test_return_intention_does_not_reserve_unspecified_train_time(monkeypatch):
 s=fixture();patch_providers(monkeypatch)
 asyncio.run(revise_days(s,{'total_days':3,'replace_days':[2],'return_day':3}))
 assert all(pid not in s['stop_ids'] for pid in ('old-visit','back-dep','back-arr'))
 assert 'return' not in s['applied_arrivals']
 assert s['transport_request']['date']=='2026-12-06'
 assert available_slots(s,3)==[{'start':'09:00','end':'22:00','minutes':780}]


@pytest.mark.parametrize('approved',[False,True])
def test_selection_consent_is_a_semantic_check_not_name_presence(monkeypatch,approved):
 s=fixture();base=httpx.AsyncClient;seen=[]
 def handler(req):
  body=json.loads(req.content);seen.append(body)
  return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'decisions':[{'call_id':'choose','approved':approved,'reason':'明确采用' if approved else '用户正在质疑位置，没有选择'}]})}}]})
 monkeypatch.setattr(agent,'model_key',lambda:'synthetic-key');monkeypatch.setattr(agent.httpx,'AsyncClient',lambda **kw:base(transport=httpx.MockTransport(handler),**kw))
 call={'id':'choose','function':{'name':'choose_place','arguments':json.dumps({'place_id':'office-0'})}}
 if approved:asyncio.run(review_selection([call],s,'就选这个，加入第二天下午',{}))
 else:
  with pytest.raises(ValueError,match='尚未授权'):asyncio.run(review_selection([call],s,'这个俱乐部看上去还在市内，有海边的吗？',{}))
 assert seen[0]['response_format']['json_schema']['name']=='selection_consent'


def test_rejected_search_hits_do_not_remove_selected_nodes():
 s=fixture();p={**s['place_archive']['old-visit'],'id':'office','name':'市内办公室'};stage(s,[p],[2]);s['candidate_ids']=['office']
 exclude(s,['office','out-dep','unknown'])
 assert 'out-dep' in s['stop_ids'] and not s['candidate_ids'] and not s['visit_recommendations'][0]['choices']


def test_old_date_invalid_return_placeholder_is_recovered_on_load(monkeypatch):
 from backend.app.itinerary_revision import recover_stale_return
 s=fixture();patch_providers(monkeypatch);s['trip_brief']['days']=3
 for pid in ('back-dep','back-arr'):s['stop_settings'][pid]['day']=3
 s['stop_settings']['back-arr']['journey'].update(stale=True,pending=True,date='',service_number=None)
 s['applied_arrivals']['return']['day']=3;s['transport_request']['day']=3
 assert asyncio.run(recover_stale_return(s))
 assert s['plan']['days'][2]['stops']==[] and s['transport_request']['selection_status']=='unselected'
 assert s['stop_ids']==['out-dep','out-arr','old-visit']
 assert not asyncio.run(recover_stale_return(s))


def test_missing_model_position_does_not_crash_or_append_to_a_nonempty_day(monkeypatch):
 from backend.app.itinerary_revision import schedule_named
 s=fixture();patch_providers(monkeypatch)
 async def search(*a,**kw):return [{**s['place_archive']['old-visit'],'id':'chosen-new','name':'指定公园','city':'深圳'}]
 monkeypatch.setattr(agent,'search_places',search);before=list(s['stop_ids'])
 asyncio.run(schedule_named(s,{'name':'指定公园','city':'深圳','day':2,'not_before':'09:00'}))
 assert s['stop_ids']==before and s['pending_insertions']
