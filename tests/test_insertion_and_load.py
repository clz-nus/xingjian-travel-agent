"""Position choice and meal/rest-independent workload."""
import asyncio
from backend.app.state import normalize,replace_candidates,revise_trip
from backend.app.providers import demo_places
from backend.app.agent import execute,rule_decision


def make():
    return normalize({'id':'insert','revision':0,'mode':'demo','profile':{'city':'杭州','date':'','start_time':'09:00','end_time':'22:00','transport':'walking'},'places':[],'stop_ids':[],'messages':[],'plan':None})


def test_new_trip_defaults_to_ten_pm(client):
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json()
    assert s['profile']['end_time']=='22:00'


def test_insert_requires_position_and_preserves_all_existing_stops(client):
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
    s=client.get(path+'/places',params={'q':'景点'}).json()['state']
    s=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':['demo:westlake','demo:park'],'brief_patch':{'days':2}}).json()
    request={'expected_revision':s['revision'],'place_id':'demo:museum','day':1}
    assert client.post(path+'/insert-stop',json=request).status_code==422
    r=client.post(path+'/insert-stop',json={**request,'position':'after','after_id':'demo:westlake'})
    assert r.status_code==200,r.text
    s=r.json();assert s['stop_ids']==['demo:westlake','demo:museum','demo:park']
    r=client.post(path+'/insert-stop',json={'expected_revision':s['revision'],'place_id':'demo:tea','day':2,'position':'start','kind':'rest'})
    assert r.status_code==200,r.text
    s=r.json();assert s['stop_settings']['demo:tea']['day']==2 and s['plan']['days'][1]['stops'][0]['place_id']=='demo:tea'
    assert client.post(path+'/insert-stop',json={'expected_revision':s['revision'],'place_id':'demo:food','day':1,'position':'after','after_id':'demo:tea'}).status_code==422


def test_meal_stays_keep_timeline_but_do_not_increase_activity_load(monkeypatch):
    s=make();p=demo_places();replace_candidates(s,p,'景点','杭州')
    async def route(start,end,mode,session_mode):return {'distance_m':100,'duration_s':60,'points':[start,end],'mode':mode,'source':'测试路线'}
    monkeypatch.setattr('backend.app.planning.get_route',route)
    ids=['demo:westlake','demo:food','demo:tea']
    settings={'demo:westlake':{'minutes':60,'source':'用户设置'},'demo:food':{'minutes':60,'kind':'lunch','source':'用户设置'},'demo:tea':{'minutes':30,'kind':'rest','source':'用户设置'}}
    asyncio.run(revise_trip(s,s['profile'],ids,settings))
    a=s['plan']['days'][0]['assessment'];finish=s['plan']['days'][0]['finish_time']
    assert a['active_minutes']==82 and a['meal_minutes']==60 and a['rest_minutes']==30
    assert a['visit_count']==1 and not a['needs_confirmation']
    asyncio.run(revise_trip(s,s['profile'],ids,{'demo:food':{'minutes':180},'demo:tea':{'minutes':90}}))
    b=s['plan']['days'][0]['assessment']
    assert b['active_minutes']==a['active_minutes'] and b['score']==a['score']
    assert s['plan']['days'][0]['finish_time']!=finish
    assert s['plan']['days'][0]['stops'][1]['counts_toward_load'] is False


def test_restaurant_added_as_generic_poi_is_not_counted_as_visit():
    s=make();p=demo_places();replace_candidates(s,p,'餐厅','杭州')
    asyncio.run(revise_trip(s,s['profile'],['demo:food'],{'demo:food':{'minutes':600}}))
    a=s['plan']['days'][0]['assessment']
    assert a['visit_count']==0 and a['active_minutes']==0 and a['meal_minutes']==600


def test_late_meal_is_a_time_conflict_not_activity_overload():
    s=make();p=demo_places();replace_candidates(s,p,'餐厅','杭州')
    asyncio.run(revise_trip(s,s['profile'],['demo:food'],{'demo:food':{'minutes':120,'not_before':'21:00','kind':'dinner'}}))
    a=s['plan']['days'][0]['assessment']
    assert a['time_conflict'] and a['status']!='overloaded' and not a['needs_confirmation']
    assert any('超过期望结束' in note for note in s['plan']['warnings'])


def test_chat_add_without_order_requests_position():
    s=make();p=demo_places();replace_candidates(s,p,'景点','杭州')
    asyncio.run(revise_trip(s,s['profile'],['demo:westlake']))
    text='把这个加入行程';d=rule_decision({'session':s,'text':text,'refs':['demo:museum']})
    asyncio.run(execute({'session':s,'text':text,'decision':d,'refs':['demo:museum']}))
    assert s['stop_ids']==['demo:westlake'] and s['pending_insertions'][0]['place_id']=='demo:museum'


def test_chat_explicit_after_preserves_existing_route():
    s=make();p=demo_places();replace_candidates(s,p,'景点','杭州')
    asyncio.run(revise_trip(s,s['profile'],['demo:westlake','demo:park']))
    text='把这个加入西湖湖滨之后';d=rule_decision({'session':s,'text':text,'refs':['demo:museum']})
    asyncio.run(execute({'session':s,'text':text,'decision':d,'refs':['demo:museum']}))
    assert s['stop_ids']==['demo:westlake','demo:museum','demo:park'] and not s['pending_insertions']


def test_meal_position_is_explicit_and_can_be_first(client,monkeypatch):
    monkeypatch.setattr('backend.app.agent.model_key',lambda:'')
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
    s=client.get(path+'/places',params={'q':'景点'}).json()['state']
    s=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':['demo:westlake']}).json()
    task=client.post(path+'/turns',json={'text':'找午餐','references':[],'expected_revision':s['revision'],'client_request_id':'lunch-position'}).json()
    assert 'turn.completed' in client.get('/api/v1/turns/'+task['turn_id']+'/events').text
    s=client.get(path).json();group=s['meal_suggestions'][0];pid=group['place_ids'][0]
    r=client.post(path+'/insert-stop',json={'expected_revision':s['revision'],'place_id':pid,'day':1,'position':'start','meal_group_id':group['id'],'kind':'meal'})
    assert r.status_code==200,r.text
    s=r.json();assert s['stop_ids'][0]==pid and s['stop_settings'][pid]['kind']=='lunch'