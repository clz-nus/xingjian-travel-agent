import asyncio,copy,json
import httpx,pytest
from backend.app import agent,planning,cities
from backend.app.trip_brief import append_day_feedback
from backend.app.recommendations import stage
from backend.app.workflow import outcome
from backend.app.conversation_reply import facts
from test_chat_context_and_draft import trip,patch_providers


def prepared(monkeypatch):
 s=trip();patch_providers(monkeypatch);s['plan']=asyncio.run(planning.build_plan(s))
 for d in s['plan']['days']:
  d['assessment'].update(status='overloaded',needs_confirmation=True)
 return s


def test_read_only_save_does_not_emit_existing_overload_even_with_no_seen_marker(monkeypatch):
 s=prepared(monkeypatch);s['day_feedback_seen']={};before=copy.deepcopy(s)
 s['active_day']=2;s['weather']={'updated':'new'};s['transport_request']['day']=2
 for d in s['plan']['days']:d['assessment']['fingerprint']='new-provider-fingerprint'
 append_day_feedback(s,before)
 assert not any(m.get('engine')=='日程评价' for m in s['messages'])


def test_only_actually_changed_day_gets_typed_feedback(monkeypatch):
 s=prepared(monkeypatch);before=copy.deepcopy(s)
 s['stop_settings']['out-arr']['minutes']+=5
 append_day_feedback(s,before)
 messages=[m for m in s['messages'] if m.get('kind')=='day_feedback']
 assert len(messages)==1 and messages[0]['day']==1 and messages[0]['severity']=='overloaded'
 saved=copy.deepcopy(s);append_day_feedback(s,saved)
 assert len([m for m in s['messages'] if m.get('kind')=='day_feedback'])==1


def test_edit_other_day_does_not_replay_day_one_warning(monkeypatch):
 s=prepared(monkeypatch);p={**s['place_archive']['out-arr'],'id':'park','category':'公园'}
 s['place_archive']['park']=p;s['stop_ids'].append('park');s['stop_settings']['park']={'day':2,'minutes':90,'kind':'visit'}
 before=copy.deepcopy(s);s['stop_settings']['park']['minutes']=120
 append_day_feedback(s,before)
 assert [m['day'] for m in s['messages'] if m.get('kind')=='day_feedback']==[2]


def test_reverting_schedule_is_a_real_change_even_if_fingerprint_seen_before(monkeypatch):
 s=prepared(monkeypatch);before=copy.deepcopy(s)
 before['stop_settings']['out-arr']['minutes']+=10
 s['day_feedback_seen']={'1':s['plan']['days'][0]['assessment']['fingerprint']}
 append_day_feedback(s,before)
 assert [m['day'] for m in s['messages'] if m.get('kind')=='day_feedback']==[1]


def test_transport_search_does_not_publish_stale_visit_preview(monkeypatch):
 s=prepared(monkeypatch);base=s['place_archive']['out-arr'];p={**base,'id':'old','name':'旧游玩推荐','category':'公园'}
 stage(s,[p],[2]);seen=[]
 async def arrival(state):return {'available':True,'origin_city':'深圳','destination_city':'莆田','options':[],'placement':{'day':2}}
 monkeypatch.setattr(cities,'arrival_options',arrival)
 d=agent.Decision(tasks=[agent.DecisionStep(task_id='return',intent='transport',arrival_advice=True,target_days=[2],transport_request={'purpose':'return','origin_city':'深圳','destination_city':'莆田','day':2})])
 before=copy.deepcopy(s['stop_ids'])
 r=asyncio.run(agent.execute({'session':s,'text':'第三天不游览，直接回去，哪个站近','refs':[],'decision':d,'agent_owned':True,'publish':lambda current:seen.append(current)}))
 assert not seen and not s['visit_recommendations'] and s['stop_ids']==before
 assert outcome({},s,'哪个站近')['page']=='transport'


def test_transport_outcome_wins_over_changed_old_recommendations(monkeypatch):
 s=prepared(monkeypatch);before=copy.deepcopy(s)
 s['visit_recommendations']=[{'choices':[{'place_id':'wrong'}]}]
 s['arrival_options']={'available':True,'placement':{'day':2}}
 s['conversation_state']={'agent_owned':True,'executed_tasks':[{'arrival_advice':True,'target_days':[2]}]}
 assert outcome(before,s,'不游览，直接回去')['page']=='transport'
 payload=facts({'text':'哪班动车','decision':agent.Decision()}, {'session':s,'executed_tasks':[{'arrival_advice':True}]},before)
 assert payload['visit_recommendations']==[] and payload['meal_recommendations']==[]


def test_transport_facilities_and_chargers_never_become_visit_choices():
 s=trip();base=s['place_archive']['out-arr']
 rows=[{**base,'id':'charger','name':'高铁站充电站','category':'汽车服务'},{**base,'id':'mislabel','name':'未分类服务点','category':'其他','type_code':'011100'},{**base,'id':'station','name':'高铁站','category':'交通设施'},{**base,'id':'park','name':'公园','category':'公园','type_code':'110101'}]
 assert stage(s,rows,[2])[0]['place_ids']==['park']


@pytest.mark.parametrize('keep',[[],['visits']])
def test_mixed_transport_activity_scope_is_semantic_and_conservative(monkeypatch,keep):
 from backend.app.recommendation_scope import review_activity_scope
 real=httpx.AsyncClient
 async def handler(req):return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'keep_call_ids':keep,'reason':'范围核对'})}}]})
 monkeypatch.setattr(agent,'model_key',lambda:'fixture');monkeypatch.setattr(agent.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
 calls=[{'id':'train','function':{'name':'compare_transport','arguments':'{}'}},{'id':'visits','function':{'name':'plan_visits','arguments':'{}'}}]
 result=asyncio.run(review_activity_scope(calls,trip(),'先玩再回去' if keep else '不游览，直接回去'))
 assert [r['id'] for r in result]==['train']+keep


def test_feedback_is_not_recent_model_dialogue():
 from backend.app.conversation_context import dialogue_context
 s=trip();s['meal_suggestions']=[{'id':'active'}]
 s['messages']=[{'role':'user','text':'第三天回程怎么走'},{'role':'assistant','text':'可以比较铁路接驳。'},{'role':'assistant','kind':'day_feedback','engine':'日程评价','text':'第一天超负荷'}]
 context=dialogue_context(s)
 assert [m['text'] for m in context['recent_dialogue']]==['第三天回程怎么走','可以比较铁路接驳。']
