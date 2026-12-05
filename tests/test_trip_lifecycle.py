"""Full-trip preferences, day scheduling, memory, archives and weather contracts."""
import asyncio
import copy
import json
from datetime import datetime,timezone,timedelta
import httpx
import pytest
from backend.app import main
from backend.app.agent import rule_decision,Decision,execute
from backend.app.providers import demo_places
from backend.app.state import normalize,replace_candidates,revise_trip,respond_to_load
from backend.app.trip_brief import TripBrief,current_memory
from backend.app.weather import trip_weather


def state():
    return normalize({'id':'days-fixture','revision':0,'mode':'demo','profile':{'city':'杭州','date':'2026-12-05','start_time':'09:00','end_time':'18:00','transport':'walking'},'places':[],'stop_ids':[],'messages':[],'plan':None})


def turn(client,path,s,text,key):
    r=client.post(path+'/turns',json={'text':text,'references':[],'expected_revision':s['revision'],'client_request_id':key})
    assert r.status_code==200,r.text
    events=client.get('/api/v1/turns/'+r.json()['turn_id']+'/events').text
    assert 'turn.completed' in events,events
    return client.get(path).json(),events


def test_survey_persists_and_rejects_impossible_party(client):
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
    assert not s['onboarding_completed']
    r=client.post(path+'/revisions',json={'expected_revision':0,'profile':{**s['profile'],'date':'2026-12-05'},'stop_ids':[],
      'brief_patch':{'adults':2,'seniors':1,'children':1,'child_ages':[5],'pets':1,'days':3,'styles':['经济','舒适'],'purposes':['家庭休闲'],'dietary':'不吃辣','max_daily_hours':6}})
    assert r.status_code==200,r.text
    s=r.json();assert s['onboarding_completed'] and s['trip_brief']['days']==3
    assert len(s['weather']['days'])==3 and len(s['plan']['days'])==3
    assert s['current_memory']['brief']['dietary']=='不吃辣'
    assert client.get(path).json()['trip_brief']['child_ages']==[5]
    bad=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':[],'brief_patch':{'adults':50,'children':10}})
    assert bad.status_code==422
    assert client.get(path).json()['revision']==s['revision']


def test_days_have_independent_routes_and_times():
    s=state();p=demo_places()[:3];replace_candidates(s,p,'景点','杭州')
    asyncio.run(revise_trip(s,s['profile'],[p[0]['id'],p[1]['id'],p[2]['id']],{p[2]['id']:{'day':2}},{'days':2}))
    days=s['plan']['days']
    assert len(days)==2 and len(days[0]['stops'])==2 and len(days[1]['stops'])==1
    assert days[0]['stops'][0]['arrival']=='09:00' and days[1]['stops'][0]['arrival']=='09:00'
    assert len(s['plan']['legs'])==1  # no overnight route from day 1 to day 2
    assert days[1]['date']=='2026-12-06'


def test_initial_times_use_sourced_average_and_keep_manual_override():
    s=state();p=demo_places()[0];p.update(average_visit_minutes=135,average_visit_source='测试平均时长资料')
    replace_candidates(s,[p],'景点','杭州')
    asyncio.run(revise_trip(s,s['profile'],[p['id']]))
    assert s['stop_settings'][p['id']]['minutes']==135
    assert s['plan']['stops'][0]['duration_source']=='测试平均时长资料'
    asyncio.run(revise_trip(s,s['profile'],s['stop_ids'],{p['id']:{'minutes':45,'source':'用户设置'}},{'pace':'休闲'}))
    assert s['plan']['stops'][0]['minutes']==45


def test_load_requires_confirmation_and_never_moves_without_acceptance():
    s=state();p=demo_places()[0];replace_candidates(s,[p],'景点','杭州')
    asyncio.run(revise_trip(s,s['profile'],[p['id']],{p['id']:{'minutes':500,'source':'用户设置'}},{'days':2,'max_daily_hours':4}))
    assessment=s['plan']['days'][0]['assessment']
    assert assessment['needs_confirmation'] and assessment['suggestion']['to_day']==2
    assert s['stop_settings'][p['id']]['day']==1
    asyncio.run(respond_to_load(s,1,'accept'))
    assert not s['plan']['days'][0]['assessment']['needs_confirmation']
    asyncio.run(revise_trip(s,s['profile'],s['stop_ids'],{p['id']:{'minutes':510}}))
    assert s['plan']['days'][0]['assessment']['needs_confirmation']
    asyncio.run(respond_to_load(s,1,'move'))
    assert s['stop_settings'][p['id']]['day']==2 and s['plan']['days'][0]['stops']==[]
    assert len(s['plan']['days'][1]['stops'])==1


def test_chat_feedback_and_budget_replacement_update_current_memory(client,monkeypatch):
    monkeypatch.setattr('backend.app.agent.model_key',lambda:'')
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
    s,_=turn(client,path,s,'2个成人，1个老人，玩两天，预算1000元，轻奢','survey')
    assert s['trip_brief']['adults']==2 and s['trip_brief']['seniors']==1 and s['trip_brief']['days']==2
    s,_=turn(client,path,s,'预算从1000改成2000元，不要轻奢，要经济','new-budget')
    assert s['trip_brief']['budget_per_person']==2000
    assert s['trip_brief']['styles']==['经济']
    assert s['current_memory']['brief']['budget_per_person']==2000
    assert s['memory_revision']==s['revision']
    assert 'history' not in s['current_memory']


def test_nearby_recommendations_replace_previous_and_do_not_add_stops(client,monkeypatch):
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
    s=client.get(path+'/places',params={'q':'景点'}).json()['state'];candidate_ids=list(s['candidate_ids'])
    p='demo:westlake'
    r=client.post(path+'/recommendations/'+p,json={'expected_revision':s['revision']})
    assert r.status_code==200,r.text
    s=r.json();assert s['nearby_recommendations']['anchor_id']==p
    assert s['nearby_recommendations']['groups']['food']
    assert s['stop_ids']==[] and s['candidate_ids']==candidate_ids
    s=client.post(path+'/recommendations/demo:museum',json={'expected_revision':s['revision']}).json()
    assert s['nearby_recommendations']['anchor_id']=='demo:museum'


def test_archives_are_immutable_and_references_are_new_trips(client):
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
    s=client.get(path+'/places',params={'q':'景点'}).json()['state']
    s=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':{**s['profile'],'date':'2026-12-05'},'stop_ids':['demo:westlake'],'brief_patch':{'days':2,'styles':['舒适']}}).json()
    archive=client.post(path+'/archive',json={'expected_revision':s['revision'],'title':'杭州放松之旅'}).json()
    aid=archive['id'];old=client.get('/api/v1/archives/'+aid).json()['state']
    assert client.get('/api/v1/archives').json()['archives'][0]['id']==aid
    s=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':[]}).json()
    archived=client.get('/api/v1/archives/'+aid).json()['state']
    assert archived['stop_ids']==old['stop_ids']==['demo:westlake']
    new=client.post('/api/v1/conversations',json={'mode':'demo','reference_archive_id':aid}).json()
    assert new['id']!=s['id'] and new['profile']['date']=='' and new['stop_ids']==old['stop_ids']
    assert not new['onboarding_completed'] and not new['weather']
    assert new['archive_references'][0]['id']==aid
    assert new['trip_brief']['styles']==['舒适']
    assert client.get('/api/v1/archives/'+aid).json()['state']['profile']['date']=='2026-12-05'
    md=client.get('/api/v1/archives/'+aid+'/export?format=markdown')
    assert md.status_code==200 and '西湖湖滨' in md.text and '第 1 天' in md.text
    exported=client.get('/api/v1/archives/'+aid+'/export?format=json').json()
    assert exported['format']=='xingjian-trip' and 'messages' not in exported


def test_chat_archive_export_and_reference(client,monkeypatch):
    monkeypatch.setattr('backend.app.agent.model_key',lambda:'')
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
    s,_=turn(client,path,s,'归档当前行程','archive')
    assert len(client.get('/api/v1/archives').json()['archives'])==1
    s,_=turn(client,path,s,'导出JSON','export')
    attachment=s['messages'][-1]['attachments'][0]
    assert client.get(attachment['url']).status_code==200
    # The link cannot silently export a different later revision.
    s,_=turn(client,path,s,'2个成人，玩两天','edit')
    assert client.get(attachment['url']).status_code==409
    s,events=turn(client,path,s,'引用归档新建行程','reference')
    assert 'itinerary.committed' in events
    fresh=client.get('/api/v1/conversations').json()['sessions'][0]
    assert fresh['id']!=s['id']


def test_weather_outside_forecast_range_does_not_invent_data(monkeypatch):
    s=state();s['mode']='live';s['profile']['date']='2099-01-01'
    class Never:
        def __init__(self,*a,**kw):raise AssertionError('No weather call needed outside forecast horizon')
    monkeypatch.setattr('backend.app.weather.httpx.AsyncClient',Never)
    weather=asyncio.run(trip_weather(s))
    assert not weather['days'][0]['available'] and '16' in weather['days'][0]['message']


def test_real_weather_shape_and_targeted_advice(monkeypatch):
    s=state();p=demo_places()[0];replace_candidates(s,[p],'景点','杭州');s['stop_ids']=[p['id']]
    s['mode']='live';s['trip_brief'].update(days=2,seniors=1,pets=1)
    today=datetime.now(timezone(timedelta(hours=8))).date();s['profile']['date']=today.isoformat()
    daily={'time':[today.isoformat(),(today+timedelta(days=1)).isoformat()], 'weather_code':[61,0],
           'temperature_2m_max':[31,24],'temperature_2m_min':[22,18],'precipitation_probability_max':[80,0],'wind_speed_10m_max':[35,8]}
    transport=httpx.MockTransport(lambda request:httpx.Response(200,json={'daily':daily}))
    client_class=httpx.AsyncClient
    monkeypatch.setattr('backend.app.weather.httpx.AsyncClient',lambda **kwargs:client_class(transport=transport,**kwargs))
    weather=asyncio.run(trip_weather(s))
    day=weather['days'][0]
    assert day['available'] and day['description']=='有雨'
    joined=''.join(day['advice'])
    assert '室内' in joined and '宠物' in joined and '老人' in joined and '午后' in joined


def test_auto_feedback_emits_once_and_changes_require_new_confirmation(client):
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
    s=client.get(path+'/places',params={'q':'景点'}).json()['state']
    s=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':['demo:westlake'],'stop_settings':{'demo:westlake':{'minutes':500,'source':'用户设置'}},'brief_patch':{'max_daily_hours':4,'days':2}}).json()
    messages=[m for m in s['messages'] if m.get('engine')=='日程评价']
    assert len(messages)==1 and '确认' in messages[0]['text']
    s=client.post(path+'/place-details/demo:westlake',json={'expected_revision':s['revision']}).json()['state']
    assert len([m for m in s['messages'] if m.get('engine')=='日程评价'])==1
    r=client.post(path+'/day-load',json={'expected_revision':s['revision'],'day':1,'action':'accept'})
    assert r.status_code==200 and r.json()['plan']['days'][0]['assessment']['acknowledged']


def test_chat_move_point_to_another_day(client,monkeypatch):
    monkeypatch.setattr('backend.app.agent.model_key',lambda:'')
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
    s=client.get(path+'/places',params={'q':'景点'}).json()['state']
    s=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':['demo:westlake'],'brief_patch':{'days':2}}).json()
    s,_=turn(client,path,s,'把西湖湖滨移到第二天','day-move')
    assert s['stop_settings']['demo:westlake']['day']==2
    assert not s['plan']['days'][0]['stops'] and s['plan']['days'][1]['stops']

def test_multiple_named_day_moves_are_not_collapsed_to_first_day():
    s=state();p=demo_places()[:3];replace_candidates(s,p,'景点','杭州');s['stop_ids']=[place['id'] for place in p];s['trip_brief']['days']=3
    d=rule_decision({'session':s,'text':'把西湖湖滨移到第一天，浙江省博物馆（孤山馆区）移到第二天，太子湾公园移到第三天','refs':[]})
    assert {update.place_id:update.day for update in d.stop_updates}=={p[0]['id']:1,p[1]['id']:2,p[2]['id']:3}


def test_model_receives_only_current_memory_not_superseded_chat(monkeypatch):
    from backend.app.agent import understand
    s=state();s['trip_brief'].update(budget_per_person=2000,styles=['经济']);s['messages']=[{'role':'user','text':'以前预算1000，轻奢'}]
    captured={};client_class=httpx.AsyncClient
    def handler(request):
        captured.update(json.loads(request.content))
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'intent':'chat','reply':'按当前偏好继续'})}}]})
    monkeypatch.setattr('backend.app.agent.model_key',lambda:'fixture-key')
    monkeypatch.setattr('backend.app.agent.httpx.AsyncClient',lambda **kwargs:client_class(transport=httpx.MockTransport(handler),**kwargs))
    asyncio.run(understand({'session':s,'text':'继续规划','refs':[]}))
    payload=json.loads(captured['messages'][1]['content'])
    assert 'history' not in payload and 'planning_notes' not in payload
    assert payload['preferences']['budget_per_person']==2000
    assert '以前预算1000' not in captured['messages'][1]['content']


def test_live_initial_duration_uses_model_when_no_average(monkeypatch):
    from backend.app.duration_estimator import initialize_durations
    s=state();p=demo_places()[0];replace_candidates(s,[p],'景点','杭州');s['stop_ids']=[p['id']];s['mode']='live'
    client_class=httpx.AsyncClient
    transport=httpx.MockTransport(lambda request:httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'stops':[{'id':p['id'],'minutes':115,'reason':'结合休闲偏好保留休息'}]})}}]}))
    monkeypatch.setattr('backend.app.duration_estimator.model_key',lambda:'fixture-key')
    monkeypatch.setattr('backend.app.duration_estimator.httpx.AsyncClient',lambda **kwargs:client_class(transport=transport,**kwargs))
    asyncio.run(initialize_durations(s))
    assert s['stop_settings'][p['id']]['minutes']==115
    assert s['stop_settings'][p['id']]['source']=='模型游玩建议'


def test_gcj_weather_conversion_uses_wgs84():
    from backend.app.geography import gcj_to_wgs
    lon,lat=gcj_to_wgs(116.404,39.915)
    assert abs(lon-116.397756)<.0001 and abs(lat-39.913596)<.0001
    assert gcj_to_wgs(-74,40)==(-74,40)

def test_nullable_model_fields_do_not_force_rule_fallback():
    from backend.app.agent import parse_decision
    parsed=parse_decision(json.dumps({'intent':'update','profile_patch':None,'brief_patch':{'dietary':'清淡不吃辣'},'stop_updates':None,'meal_requests':None,
                                     'meal_choices':None,'load_action':None,'export_format':None,'archive_id':None,'selection_changes':None,'focus_place_id':None}))
    assert parsed.brief_patch['dietary']=='清淡不吃辣' and parsed.stop_updates==[]
    assert parsed.export_format=='markdown'


def test_chinese_duration_and_dietary_are_kept_in_compound_request():
    s=state();p=demo_places()[0];replace_candidates(s,[p],'景点','杭州');s['stop_ids']=[p['id']]
    d=rule_decision({'session':s,'text':'西湖湖滨逛两个小时，饮食清淡不吃辣，每天活动最多6小时','refs':[]})
    assert d.stop_updates[0].minutes==120
    assert d.brief_patch['dietary']=='清淡不吃辣'
    assert d.brief_patch['max_daily_hours']==6

def test_meal_requests_on_different_days_remain_separate():
    s=state();p=demo_places()[:2];replace_candidates(s,p,'景点','杭州')
    asyncio.run(revise_trip(s,s['profile'],[place['id'] for place in p],{p[1]['id']:{'day':2}},{'days':2}))
    d=rule_decision({'session':s,'text':'每天找附近午餐和晚餐','refs':[]})
    assert len(d.meal_requests)==4
    result=asyncio.run(execute({'session':s,'decision':d,'refs':[]}))
    assert {group['id'] for group in s['meal_suggestions']}=={'lunch','dinner','day2-lunch','day2-dinner'}
    assert {group['day'] for group in s['meal_suggestions']}=={1,2}
    assert '第 2 天午餐' in result['answer']