import copy
import pytest
from backend.app.semantic_agent import Meaning,compile_meaning
from backend.app.agent_plan import normalize_plan,PlanIssue
from test_chat_context_and_draft import trip


def compile_goals(text,goals,state=None):
 s=state or trip()
 meaning=Meaning(understanding='test',goals=goals)
 return normalize_plan(compile_meaning(meaning,s,text,[],'2026-12-02'),s,text)


def goal(action,quote,when=None,**kw):
 return dict(goal_id='g',effect='request',action=action,source_quote=quote,when=when or {},**kw)


@pytest.mark.parametrize('relation,value,quote,expected',[
 ('trip_ordinal',2,'第二天',2),('today_offset',1,'明天',1),
 ('arrival_offset',1,'抵达次日',2)])
def test_temporal_frames_resolve_independent_of_viewing_day(relation,value,quote,expected):
 s=trip();s['active_day']=1
 d=compile_goals(quote,[goal('transport_compare',quote,{'relation':relation,'value':value,'date_changed':True,'segment_id':'outbound'},arguments={'purpose':'return'})],s)
 assert d.transport_request['day']==expected
 assert (d.transport_request['origin_city'],d.transport_request['destination_city'])==('深圳','莆田')


def test_only_target_day_visit_and_return_dependencies_extend_without_touching_first_day():
 s=trip();s['trip_brief']['days']=1;before=copy.deepcopy(s)
 g1=goal('visit_plan','第二天',{'relation':'trip_ordinal','value':2},arguments={'city':'深圳'})
 g2=goal('transport_compare','下午回去',{'relation':'trip_ordinal','value':2,'period':'afternoon'},arguments={'purpose':'return'});g2['goal_id']='back'
 d=compile_goals('第二天玩一会然后下午回去',[g1,g2],s)
 assert [t.intent for t in d.tasks]==['search','plan','transport']
 assert all(t.target_days==[2] for t in d.tasks)
 assert d.tasks[2].depends_on==['g'] and d.brief_patch['days']==2
 assert s==before


def test_explicit_multiday_scope_is_not_a_single_ordinal():
 d=compile_goals('玩两天',[goal('visit_plan','玩两天',target_days=[1,2])])
 assert d.tasks[1].target_days==[1,2]


def test_preserve_and_prohibit_cannot_patch_even_effective_context():
 goals=[{**goal('profile_update','别改日期',arguments={'date':'2026-12-10'}),'effect':'preserve'},goal('transport_compare','第二天',{'relation':'trip_ordinal','value':2},arguments={'purpose':'return'})];goals[1]['goal_id']='back'
 d=compile_goals('别改日期，第二天回去',goals)
 assert d.profile_patch.date is None and d.transport_request['date']=='2026-12-04'


def test_clarification_effect_does_not_execute_even_without_question_field():
 d=compile_goals('改一下',[{**goal('profile_update','改一下',arguments={'date':'2026-12-10'}),'effect':'clarify','description':'修改哪个日期？'}])
 assert d.profile_patch.date is None and not d.tasks and d.clarification


def test_clock_followup_keeps_previous_return_day_direction():
 s=trip();s['transport_request']={'purpose':'return','origin_city':'深圳','destination_city':'莆田','day':2}
 d=compile_goals('回程改晚上',[goal('transport_update','回程改晚上',{'relation':'previous_leg','period':'evening'})],s)
 assert d.transport_request['day']==2 and d.transport_request['not_before']=='18:00'


def test_unknown_pronoun_does_not_move_only_outbound_station():
 d=compile_goals('把它挪到第二天',[goal('node_move','把它挪到第二天',{'relation':'trip_ordinal','value':2},subject_ids=['out-arr'],subject_basis='none',arguments={'position':'after'})])
 assert d.clarification and not d.tasks


def test_agent_calendar_is_mapped_and_range_checked_without_literal_gate():
 d=compile_goals('明天回去',[goal('transport_compare','明天回去',{'relation':'calendar_date','calendar_date':'2026-12-03'},arguments={'purpose':'return'})])
 assert d.transport_request['day']==1 and d.transport_request['date']=='2026-12-03'


def test_global_date_patch_then_day_two_resolves_from_new_start():
 a=goal('profile_update','首日改为12月5日',arguments={'date':'2026-12-05'})
 b=goal('transport_compare','第二天',{'relation':'trip_ordinal','value':2,'date_changed':True},arguments={'purpose':'return'});b['goal_id']='b'
 d=compile_goals('首日改为12月5日，第二天回去',[a,b])
 assert d.transport_request['date']=='2026-12-06'

def test_agent_page_follows_completed_compound_plan_not_words():
 from backend.app.workflow import outcome
 before=trip();after=copy.deepcopy(before);after['stop_ids']+=['new']
 after['conversation_state']={'agent_owned':True,'executed_tasks':[{'intent':'plan'},{'intent':'transport','arrival_advice':True}]}
 assert outcome(before,after,'第二天玩一会然后比较返程交通')['page']=='itinerary'


def test_agent_clarification_stays_on_current_page_despite_keywords():
 from backend.app.workflow import outcome
 before=trip();after=copy.deepcopy(before);after['conversation_state']={'agent_owned':True,'executed_tasks':[],'pending_question':'哪个交通节点？'}
 assert outcome(before,after,'把那个交通节点改一下')=={}


def test_global_preference_with_spurious_time_does_not_resolve_a_day():
 d=compile_goals('预算改为1500',[goal('brief_update','预算改为1500',{'relation':'today_offset','value':0},arguments={'budget_per_person':1500})])
 assert d.brief_patch['budget_per_person']==1500
