import asyncio,copy,json
import httpx,pytest
from backend.app import agent
from backend.app.agent_plan import normalize_plan
from backend.app.semantic_agent import Meaning,compile_meaning
from backend.app.conversation_context import dialogue_context
from backend.app.conversation_reply import Reply,apply_ranking,compose
from test_chat_context_and_draft import trip


def test_saved_start_date_is_a_valid_semantic_reference_without_reasking():
 s=trip()
 meaning=Meaning(understanding='比较已填日期的去程',goals=[{'goal_id':'out','effect':'request','action':'transport_compare','source_quote':'帮我比较去深圳的交通','when':{'relation':'trip_start'},'arguments':{'purpose':'outbound','origin_city':'莆田','destination_city':'深圳'}}])
 d=normalize_plan(compile_meaning(meaning,s,'帮我比较去深圳的交通',[],'2026-12-02'),s,'帮我比较去深圳的交通')
 assert d.transport_request['day']==1 and d.transport_request['date']=='2026-12-03' and not d.clarification


def test_paraphrased_time_quote_does_not_block_grounded_second_day():
 s=trip();text='第二天我想下午回莆田，早上在深圳再玩会'
 meaning=Meaning(understanding='第二天下午返程',goals=[{'goal_id':'back','effect':'request','action':'transport_compare','source_quote':text,'when':{'relation':'trip_ordinal','value':2,'period':'afternoon','source_quote':'第二天在深圳玩后返回莆田'},'arguments':{'purpose':'return','origin_city':'深圳','destination_city':'莆田'}}])
 d=compile_meaning(meaning,s,text,[],'2026-12-02')
 assert d.tasks[0].target_days==[2] and d.tasks[0].transport_request['not_before']=='14:00'


def test_short_answer_context_preserves_pending_question_and_request():
 s=trip();s['conversation_state']={'pending_question':'哪天出发？','pending_request':'比较莆田去深圳的交通','semantic_frame':{'understanding':'去程比较'}}
 c=dialogue_context(s)
 assert c['pending']['pending_request']=='比较莆田去深圳的交通'
 assert c['pending']['pending_question']=='哪天出发？'
 s['conversation_state']['pending_question']=''
 assert not dialogue_context(s)['pending']


def test_user_reply_is_composed_from_executed_facts_not_debug_text(monkeypatch):
 s=trip();d=agent.Decision(understanding='用户想知道怎样出行',assumptions=['内部推断'],clarification='你说的是哪一站？点一下那个地点就行。',reply='你说的是哪一站？点一下那个地点就行。')
 base=httpx.AsyncClient;seen=[]
 def handler(req):
  body=json.loads(req.content);seen.append(json.loads(body['messages'][1]['content']))
  return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'reply':'你说的是哪一站？点一下那个地点就行。'})}}]})
 monkeypatch.setattr(agent,'model_key',lambda:'fixture-key');monkeypatch.setattr(agent.httpx,'AsyncClient',lambda **kw:base(transport=httpx.MockTransport(handler),**kw))
 r=asyncio.run(agent.execute({'session':s,'text':'改一下它','decision':d,'refs':[],'agent_owned':True}))
 assert r['answer']=='你说的是哪一站？点一下那个地点就行。'
 assert not any(token in r['answer'] for token in ('我的理解','内部推断','本轮任务'))
 assert seen==[]  # A ready clarification does not need another model call.
 assert s['conversation_state']['pending_request']=='改一下它'


def test_ranking_uses_only_actual_options_and_republishes_numbers():
 from backend.app.transport_choices import catalog
 s=trip();s['arrival_options']={'selection_scope':'arrival','origin_city':'莆田','destination_city':'深圳','options':[{'option_id':'fast','available':True,'mode':'rail'},{'option_id':'cheap','available':True,'mode':'rail'}]}
 apply_ranking(s,Reply(reply='便宜的更符合预算',ordered_option_ids=['cheap','fast'],recommended_option_id='cheap',preference_reason='结合预算优先较低参考票价',used_preference_fields=['budget_per_person']))
 assert [o['option_id'] for o in catalog(s)['options']]==['cheap','fast']
 assert catalog(s)['options'][0]['number']==1
 assert s['arrival_options']['preference_application']['fields']==['budget_per_person']


@pytest.mark.parametrize('kwargs',[{'ordered_option_ids':['invented']},{'recommended_option_id':'invented'},{'used_preference_fields':['invented']}])
def test_invalid_reply_ranking_cannot_mutate_real_choices(kwargs):
 s=trip();s['arrival_options']={'options':[{'option_id':'actual','available':True}]};before=copy.deepcopy(s)
 with pytest.raises(ValueError):apply_ranking(s,Reply(reply='test',**kwargs))
 assert s==before
