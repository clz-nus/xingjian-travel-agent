"""Route-derived meals, non-blocking map previews and independent segment updates."""
import asyncio
import copy
import pytest
from backend.app import main
from backend.app.state import normalize,replace_candidates,revise_trip,respond_to_load
from backend.app.providers import demo_places,ProviderError


def sbase():
    return normalize({'id':'refine','revision':0,'mode':'demo','profile':{'city':'深圳','date':'','start_time':'09:00','end_time':'18:00','transport':'walking'},'places':[],'stop_ids':[],'messages':[],'plan':None})


async def fixed_route(start,end,mode,session_mode):
    return {'distance_m':2000,'duration_s':300 if mode=='driving' else 1500,'points':[start,end],'mode':mode,'source':'测试路线'}


def scenic(s):
    p=[{**demo_places()[0],'id':str(i),'name':name,'city':'深圳','location':xy} for i,(name,xy) in enumerate([
        ('深圳人才公园',[113.946,22.511]),('深圳湾公园',[113.972,22.516]),('莲花山公园',[114.052,22.553])])]
    replace_candidates(s,p,'景点','深圳')
    return p


async def nearby_food(query,city,mode,near,radius=1500):
    return [{**demo_places()[3],'id':'food:'+str(near[0]),'name':'新中心附近餐厅','city':city,'location':[near[0]+.001,near[1]],'category':'餐饮'}]


def dinner(s,p):
    food={**demo_places()[3],'id':'old-dinner','city':'深圳','location':[p[2]['location'][0]+.001,p[2]['location'][1]]}
    s['place_archive'][food['id']]=food
    s['meal_suggestions']=[{'id':'dinner','kind':'dinner','day':1,'label':'晚餐','time':'18:00','anchor_id':p[2]['id'],'place_ids':[food['id']],'radius_m':1500,'query':'餐厅','status':'suggested'}]
    s['candidate_ids']=[food['id']]
    s['last_search']={'query':'用餐推荐','city':'深圳','near':p[2]['id']}
    return food


def test_accepting_next_day_suggestion_requeries_day_one_dinner(monkeypatch):
    s=sbase();p=scenic(s)
    monkeypatch.setattr('backend.app.planning.get_route',fixed_route)
    monkeypatch.setattr('backend.app.meal_dependencies.search_places',nearby_food)
    asyncio.run(revise_trip(s,s['profile'],[x['id'] for x in p],{p[2]['id']:{'minutes':300,'source':'用户设置'}},{'days':2,'max_daily_hours':4}))
    old=dinner(s,p)
    asyncio.run(respond_to_load(s,1,'move'))
    group=s['meal_suggestions'][0]
    assert s['stop_settings'][p[2]['id']]['day']==2
    assert group['day']==1 and group['anchor_id']==p[1]['id']
    assert group['place_ids']==['food:'+str(p[1]['location'][0])]
    assert old['id'] not in s['candidate_ids'] and old['id'] not in {x['id'] for x in s['places']}
    assert any('晚餐' in m['text'] and '深圳湾公园' in m['text'] for m in s['messages'])


def test_failed_requery_keeps_move_and_hides_old_candidates(monkeypatch):
    s=sbase();p=scenic(s)
    monkeypatch.setattr('backend.app.planning.get_route',fixed_route)
    async def failure(*args):raise ProviderError('测试查询失败')
    monkeypatch.setattr('backend.app.meal_dependencies.search_places',failure)
    asyncio.run(revise_trip(s,s['profile'],[x['id'] for x in p],brief_patch={'days':2}))
    old=dinner(s,p)
    asyncio.run(revise_trip(s,s['profile'],s['stop_ids'],{p[2]['id']:{'day':2}}))
    group=s['meal_suggestions'][0]
    assert s['stop_settings'][p[2]['id']]['day']==2
    assert group['anchor_id']==p[1]['id'] and group['status']=='unavailable' and group['place_ids']==[]
    assert old['id'] not in s['candidate_ids']


def test_selected_restaurant_is_preserved_and_flagged_when_route_moves(monkeypatch):
    s=sbase();p=scenic(s)
    monkeypatch.setattr('backend.app.planning.get_route',fixed_route)
    monkeypatch.setattr('backend.app.meal_dependencies.search_places',nearby_food)
    asyncio.run(revise_trip(s,s['profile'],[x['id'] for x in p],brief_patch={'days':2}))
    old=dinner(s,p)
    s['stop_ids'].append(old['id']);s['stop_settings'][old['id']]={'day':1,'kind':'dinner','minutes':60,'source':'用户设置'}
    s['meal_suggestions'][0]['selected_id']=old['id']
    asyncio.run(revise_trip(s,s['profile'],s['stop_ids'],{p[2]['id']:{'day':2}}))
    group=s['meal_suggestions'][0]
    assert old['id'] in s['stop_ids'] and group['selected_id']==old['id']
    assert group['status']=='review_required' and '已选餐厅保留' in group['notice']


def test_legacy_state_masks_stale_dinner_and_updates_current_memory(monkeypatch):
    s=sbase();p=scenic(s)
    monkeypatch.setattr('backend.app.planning.get_route',fixed_route)
    asyncio.run(revise_trip(s,s['profile'],[x['id'] for x in p],{p[2]['id']:{'day':2}}, {'days':2}))
    old=dinner(s,p)
    normalize(s)
    group=s['meal_suggestions'][0]
    assert group['needs_refresh'] and group['anchor_id']==p[1]['id'] and group['place_ids']==[]
    assert s['current_memory']['meals'][0]['anchor_id']==p[1]['id']
    assert '_previous_anchor_id' not in s['current_memory']['meals'][0]


def test_browsing_does_not_change_revision_and_can_commit_trusted_neighbor(client,monkeypatch):
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
    s=client.get(path+'/places',params={'q':'景点'}).json()['state']
    neighbor={**demo_places()[3],'id':'browse-only-food','name':'浏览推荐餐厅'}
    async def search(*args):return [neighbor]
    monkeypatch.setattr('backend.app.browse_context.search_places',search)
    preview=client.get(path+'/browse/demo:westlake').json()
    assert preview['context_token'] and preview['groups']['food']==[neighbor['id']]
    unchanged=client.get(path).json()
    assert unchanged['revision']==s['revision'] and neighbor['id'] not in unchanged['place_archive']
    chosen=client.post(path+'/selection',json={'expected_revision':s['revision'],'place_id':neighbor['id'],'context_token':preview['context_token']})
    assert chosen.status_code==200,chosen.text
    s=chosen.json();assert neighbor['id'] in s['selected_ids']
    other=client.post('/api/v1/conversations',json={'mode':'demo'}).json()
    illegal=client.post('/api/v1/conversations/'+other['id']+'/selection',json={'expected_revision':0,'place_id':neighbor['id'],'context_token':preview['context_token']})
    assert illegal.status_code==422


def test_segment_compare_is_read_only_and_apply_changes_only_one_leg(client,monkeypatch):
    s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
    s=client.get(path+'/places',params={'q':'景点'}).json()['state']
    ids=['demo:westlake','demo:museum','demo:park']
    s=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':ids}).json()
    monkeypatch.setattr('backend.app.journeys.get_route',fixed_route)
    result=client.post(path+'/legs/compare',json={'expected_revision':s['revision'],'from_id':ids[0],'to_id':ids[1]})
    assert result.status_code==200
    assert [option['route']['duration_minutes'] for option in result.json()['options'] if option['available']]==[25,5]
    assert client.get(path).json()['revision']==s['revision']
    updated=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':ids,'stop_settings':{ids[1]:{'transport':'driving'}}}).json()
    assert updated['plan']['legs'][0]['mode']=='driving' and updated['plan']['legs'][1]['mode']=='walking'
    assert updated['profile']['transport']=='walking'
    assert client.post(path+'/legs/compare',json={'expected_revision':updated['revision'],'from_id':ids[0],'to_id':ids[2]}).status_code==422