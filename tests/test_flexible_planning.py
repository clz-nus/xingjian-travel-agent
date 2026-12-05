"""User-level regressions for compound requests, editable timing and sourced content."""
import asyncio
import copy
import math
import pytest
from backend.app import main
from backend.app.agent import rule_decision, execute, Decision
from backend.app.planning import build_plan
from backend.app.providers import demo_places, ProviderError, parse_place
from backend.app.state import normalize, replace_candidates, revise_trip


def make_state():
    return normalize({'id':'compound','revision':0,'mode':'demo','profile':{'city':'杭州','date':'','start_time':'09:00','end_time':'18:00','transport':'walking'},'places':[],'stop_ids':[],'messages':[],'plan':None})


async def fixed_route(start,end,mode,session_mode):
    duration=121 if mode=='driving' else 1201
    return {'distance_m':1500,'duration_s':duration,'points':[start,end],'source':'测试路线','mode':mode}


def shenzhen(s):
    places=[]
    for i,(name,xy) in enumerate([('深圳人才公园',[113.946,22.511]),('深圳湾公园',[113.972,22.516]),('莲花山公园',[114.052,22.553])]):
        places.append({'id':f'amap:sz{i}','name':name,'location':xy,'category':'风景名胜;公园','city':'深圳','address':'测试地址','source':'测试资料','opening':None,'suggested_minutes':75})
    replace_candidates(s,places,'景点','深圳')
    s['stop_ids']=[p['id'] for p in places]
    normalize(s)
    return places


def test_screenshot_compound_request_keeps_all_requirements(monkeypatch):
    s=make_state()
    places=shenzhen(s)
    monkeypatch.setattr('backend.app.planning.get_route',fixed_route)
    async def restaurants(query,city,mode,near=None,radius=1500):
        return [{**demo_places()[3],'id':'restaurant:'+str(near[0]),'name':'测试餐厅','city':city,'location':[near[0]+.001,near[1]]}]
    monkeypatch.setattr('backend.app.agent.search_places',restaurants)
    text='我现在想去这几个地方，你帮我把这些行程时间安排更合理些，再帮我找下吃午饭和晚饭的地方，人才公园早上逛，其他两个下午和晚上逛，吃饭的地方不要离很远'
    d=rule_decision({'session':s,'text':text,'refs':[]})
    assert len(d.stop_updates)==3 and len(d.meal_requests)==2
    result=asyncio.run(execute({'session':s,'decision':d,'refs':[],'text':text}))
    assert s['profile']['city']=='深圳'
    assert s['stop_ids']==[p['id'] for p in places]
    assert [stop['arrival'] for stop in s['plan']['stops']]==['09:00','14:00','18:00']
    assert all(stop['minutes']==90 for stop in s['plan']['stops'])
    assert [leg['duration_minutes'] for leg in s['plan']['legs']]==[21,21]
    assert {g['id'] for g in s['meal_suggestions']}=={'lunch','dinner'}
    assert all(g['place_ids'] for g in s['meal_suggestions'])
    assert s['meal_suggestions'][0]['anchor_id']==places[0]['id']
    assert s['meal_suggestions'][1]['anchor_id']==places[-1]['id']
    assert '午餐' in result['answer'] and '晚餐' in result['answer']
    assert s['planning_notes']==[text] and s['pending_change'] is None


def test_named_duration_and_time_are_persisted(monkeypatch):
    s=make_state();places=shenzhen(s)
    monkeypatch.setattr('backend.app.planning.get_route',fixed_route)
    d=rule_decision({'session':s,'text':'人才公园停留 120 分钟，深圳湾公园下午逛','refs':[]})
    asyncio.run(execute({'session':s,'decision':d,'refs':[]}))
    assert s['stop_settings'][places[0]['id']]['minutes']==120
    assert s['plan']['stops'][0]['departure']=='11:00'
    assert s['plan']['stops'][1]['arrival']=='14:00'
    assert s['plan']['stops'][0]['duration_source']=='用户设置'
    # An unrelated update cannot reset the duration, constraints or stops.
    asyncio.run(execute({'session':s,'decision':Decision(intent='update',selected_place_ids=[],profile_patch={'date':'2026-12-05'}),'refs':[]}))
    assert s['stop_settings'][places[0]['id']]['minutes']==120 and len(s['stop_ids'])==3
    assert s['plan']['stops'][1]['arrival']=='14:00'


def test_per_leg_transport_and_duration_rounding(monkeypatch):
    s=make_state();p=demo_places()[:2]
    replace_candidates(s,p,'景点','杭州')
    monkeypatch.setattr('backend.app.planning.get_route',fixed_route)
    asyncio.run(revise_trip(s,s['profile'],[x['id'] for x in p],{p[0]['id']:{'minutes':45},p[1]['id']:{'transport':'driving'}}))
    assert s['plan']['legs'][0]['mode']=='driving'
    assert s['plan']['legs'][0]['duration_minutes']==3
    assert s['plan']['stops'][0]['departure']=='09:45'
    assert s['plan']['stops'][1]['arrival']=='09:58'  # 3 minute route + 10 minute buffer
    assert s['profile']['transport']=='walking'


def test_failed_meal_lookup_does_not_drop_requested_time(monkeypatch):
    s=make_state();places=shenzhen(s)
    monkeypatch.setattr('backend.app.planning.get_route',fixed_route)
    async def unavailable(*args):
        raise ProviderError('测试：网络不可用')
    monkeypatch.setattr('backend.app.agent.search_places',unavailable)
    d=Decision(intent='update',stop_updates=[{'place_id':places[0]['id'],'minutes':100}],meal_requests=[{'kind':'lunch'}])
    result=asyncio.run(execute({'session':s,'decision':d,'refs':[]}))
    assert s['plan']['stops'][0]['minutes']==100
    assert s['meal_suggestions'][0]['status']=='unavailable'
    assert '查询失败' in result['answer']


def test_overrun_is_visible_but_does_not_block_edits():
    s=make_state();p=demo_places()[:1]
    replace_candidates(s,p,'景点','杭州')
    asyncio.run(revise_trip(s,{**s['profile'],'end_time':'10:00'},[p[0]['id']],{p[0]['id']:{'minutes':200}}))
    assert s['plan']['stops'][0]['minutes']==200
    assert any('超过期望结束' in w for w in s['plan']['warnings'])


def test_invalid_stop_setting_is_atomic():
    s=make_state();p=demo_places()[:1]
    replace_candidates(s,p,'景点','杭州')
    before=copy.deepcopy(s)
    with pytest.raises(ValueError):
        asyncio.run(revise_trip(s,s['profile'],[p[0]['id']],{p[0]['id']:{'minutes':-1}}))
    assert s==before


def test_amap_photos_and_cost_are_not_ticket_prices():
    p=parse_place({'id':'B1','name':'测试公园','location':'114.0,22.5','type':'风景名胜;公园','cityname':'深圳市',
                   'business':{'cost':'50','opentime_today':'09:00-18:00'},'photos':[{'title':'实景','url':'https://example.com/photo.jpg'},{'url':'javascript:alert(1)'}]},'杭州')
    assert p['city']=='深圳市' and p['cost']=='50' and p['ticket_price'] is None
    assert len(p['photos'])==1 and p['opening']=='09:00-18:00'
    assert '深圳市' in p['description']


def test_edit_save_restore_undo_and_meal_choice(client,monkeypatch):
    monkeypatch.setattr('backend.app.agent.model_key',lambda:'')
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json()
    path='/api/v1/conversations/'+s['id']
    s=client.get(path+'/places',params={'q':'景点','city':'杭州'}).json()['state']
    ids=['demo:westlake','demo:museum']
    s=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':ids,
                                        'stop_settings':{ids[0]:{'minutes':40},ids[1]:{'not_before':'14:00'}}}).json()
    task=client.post(path+'/turns',json={'text':'帮我找午饭和晚饭，不要离景点太远','references':[],
                                       'expected_revision':s['revision'],'client_request_id':'both-meals'}).json()
    events=client.get('/api/v1/turns/'+task['turn_id']+'/events').text
    assert 'turn.completed' in events
    s=client.get(path).json()
    assert not s['confirmed'] and len(s['meal_suggestions'])==2
    lunch=next(g for g in s['meal_suggestions'] if g['id']=='lunch')
    assert lunch['place_ids']
    old_revision=s['revision']
    r=client.post(path+'/meals/lunch/choose',json={'expected_revision':s['revision'],'place_id':lunch['place_ids'][0]})
    assert r.status_code==200,r.text
    chosen=r.json();pid=lunch['place_ids'][0]
    assert pid in chosen['stop_ids'] and chosen['stop_settings'][pid]['kind']=='lunch'
    assert len(chosen['plan']['legs'])==len(chosen['stop_ids'])-1
    reloaded=client.get(path).json()
    assert reloaded['stop_settings'][ids[0]]['minutes']==40
    assert reloaded['stop_settings'][ids[1]]['not_before']=='14:00'
    undone=client.post(path+'/undo',json={'expected_revision':chosen['revision']}).json()
    assert pid not in undone['stop_ids'] and undone['stop_settings'][ids[0]]['minutes']==40
    assert len(undone['meal_suggestions'])==2
    assert client.post(path+'/revisions',json={'expected_revision':old_revision,'profile':s['profile'],'stop_ids':ids}).status_code==409


def test_details_preserve_schedule_and_stale_requests_are_rejected(client):
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json()
    path='/api/v1/conversations/'+s['id']
    s=client.get(path+'/places',params={'q':'景点'}).json()['state']
    r=client.post(path+'/place-details/demo:westlake',json={'expected_revision':s['revision']})
    assert r.status_code==200
    body=r.json()
    assert body['place']['details_loaded'] and body['place']['reading_links']
    assert body['place']['ticket_price'] is None
    assert body['state']['stop_ids']==[] and body['state']['stop_settings']=={}
    assert client.post(path+'/place-details/demo:westlake',json={'expected_revision':s['revision']}).status_code==409

def test_meal_times_do_not_replace_whole_trip_hours():
    s=make_state();shenzhen(s)
    d=rule_decision({'session':s,'text':'午餐 12:30，晚餐 18:30，附近找餐厅','refs':[]})
    assert not d.profile_patch.model_dump(exclude_none=True)
    assert {m.kind:m.time for m in d.meal_requests}=={'lunch':'12:30','dinner':'18:30'}


def test_global_mode_overrides_saved_leg_modes(monkeypatch):
    s=make_state();p=demo_places()[:2]
    monkeypatch.setattr('backend.app.planning.get_route',fixed_route)
    replace_candidates(s,p,'景点','杭州')
    asyncio.run(revise_trip(s,s['profile'],[x['id'] for x in p],{p[1]['id']:{'transport':'walking','minutes':130}}))
    asyncio.run(revise_trip(s,{**s['profile'],'transport':'driving'},s['stop_ids']))
    assert all(leg['mode']=='driving' for leg in s['plan']['legs'])
    assert s['stop_settings'][p[1]['id']]['minutes']==130


def test_chat_can_select_meal_without_research(monkeypatch):
    s=make_state();p=demo_places()
    replace_candidates(s,p,'景点','杭州')
    asyncio.run(revise_trip(s,s['profile'],['demo:westlake']))
    d=rule_decision({'session':s,'text':'这家作为午餐，加入行程','refs':['demo:food']})
    assert d.meal_choices and not d.meal_requests
    result=asyncio.run(execute({'session':s,'decision':d,'refs':['demo:food']}))
    assert 'demo:food' not in s['stop_ids']
    assert s['pending_insertions'][0]['place_id']=='demo:food'
    assert s['pending_insertions'][0]['meal_group_id']=='lunch'
    assert '午餐' in result['answer']


def test_chat_undo_skips_metadata_only_revisions(client,monkeypatch):
    monkeypatch.setattr('backend.app.agent.model_key',lambda:'')
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json()
    path='/api/v1/conversations/'+s['id']
    s=client.get(path+'/places',params={'q':'景点'}).json()['state']
    s=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':['demo:westlake']}).json()
    s=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':s['stop_ids'],'stop_settings':{'demo:westlake':{'minutes':135}}}).json()
    s=client.post(path+'/place-details/demo:westlake',json={'expected_revision':s['revision']}).json()['state']
    task=client.post(path+'/turns',json={'text':'撤销上次修改','references':[],'expected_revision':s['revision'],'client_request_id':'undo-time'}).json()
    assert 'turn.completed' in client.get('/api/v1/turns/'+task['turn_id']+'/events').text
    restored=client.get(path).json()
    assert restored['plan']['stops'][0]['minutes']!=135
    assert restored['stop_ids']==['demo:westlake']

def test_reviewed_place_context_matches_city_name_and_coordinates():
    from backend.app.place_details import reviewed_context
    place={'name':'深圳人才公园','city':'深圳市','location':[113.946,22.511]}
    result=reviewed_context(place)
    assert result and '人才' in result['description'] and result['description_url'].startswith('https://www.szns.gov.cn/')
    assert result['ticket_url'] and result['ticket_checked_at']
    assert reviewed_context({**place,'city':'杭州'}) is None
    assert reviewed_context({**place,'location':[120,30]}) is None


def test_expired_ticket_reference_becomes_unknown(monkeypatch):
    import json
    from backend.app.place_details import reviewed_context
    entry={'city':'深圳','names':['测试景点'],'location':[114,22.5],'description':'测试','description_source':'测试来源',
           'description_url':'https://example.com','ticket_price':'50元','ticket_source':'测试票价','ticket_url':'https://example.com/price','checked_at':'2000-01-01','guide_title':'指南'}
    monkeypatch.setattr('backend.app.place_details.Path.read_text',lambda *args,**kwargs:json.dumps([entry]))
    result=reviewed_context({'name':'测试景点','city':'深圳','location':[114,22.5]})
    assert result['ticket_price'] is None and '重新核实' in result['ticket_source']