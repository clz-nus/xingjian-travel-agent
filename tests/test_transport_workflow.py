import asyncio,copy,json
from backend.app import main,agent,cities,journeys,transport_choices,planning
from backend.app.providers import demo_places
from backend.app.state import revise_trip


def setup(client,monkeypatch,day=1):
 s=client.post('/api/v1/conversations',json={'mode':'demo'}).json()
 s['profile'].update(city='杭州',origin_city='上海');s['trip_brief'].update(days=2,styles=['休闲','舒适']);s['active_day']=day;s['onboarding_completed']=True
 p={**demo_places()[0],'id':'visit-keep','name':'保留的游玩点'};s['place_archive'][p['id']]=p;s['stop_ids']=[p['id']];s['stop_settings'][p['id']]={'minutes':60,'kind':'visit','day':day,'source':'用户设置'}
 s=main.store.save(s,s['revision'])
 async def locate(city,mode):return {'city':city,'name':city,'location':[121.47,31.23] if city=='上海' else [120.15,30.27],'province':'上海' if city=='上海' else '浙江','source':'fixture'}
 async def search(query,city,mode,*args,**kw):
  return [{**demo_places()[0],'id':'station:'+city,'name':'上海虹桥站' if city=='上海' else '杭州东站','city':city,'category':'交通设施;火车站','type_code':'150200','location':[121.3,31.2] if city=='上海' else [120.2,30.3]}] if query=='高铁站' else []
 monkeypatch.setattr(cities,'locate_city',locate);monkeypatch.setattr(journeys,'search_places',search)
 return s


def test_arrival_card_apply_inserts_chain_and_preserves_visits(client,monkeypatch):
 s=setup(client,monkeypatch,2);r=client.get('/api/v1/conversations/'+s['id']+'/arrival-options').json()
 rail=next(o for o in r['options'] if o['mode']=='rail' and o['available'])
 response=client.post('/api/v1/conversations/'+s['id']+'/transport/apply',json={'expected_revision':s['revision'],'option_id':rail['option_id']})
 assert response.status_code==200,response.text
 updated=response.json();assert updated['revision']==s['revision']+1 and 'visit-keep' in updated['stop_ids']
 assert [updated['stop_settings'][pid]['kind'] for pid in updated['stop_ids'][:4]]==['origin','station','station','end']
 assert all(updated['stop_settings'][pid]['day']==2 for pid in updated['stop_ids'])
 assert updated['plan']['days'][1]['legs'] and next(iter(updated['applied_arrivals'].values()))['choice_key']==rail['choice_key']
 assert any(l['mode']=='rail' for l in updated['plan']['legs'])


def test_chat_first_scheme_applies_same_visible_option(client,monkeypatch):
 s=setup(client,monkeypatch);shown=asyncio.run(cities.arrival_options(s))
 chosen=shown['options'][0]
 interpreted=asyncio.run(agent.understand({'session':s,'text':'帮我选用第一个方案','refs':[]}))
 result=asyncio.run(agent.execute({'session':s,'decision':interpreted['decision'],'text':'帮我选用第一个方案','refs':[]}))
 assert s['last_applied_transport']['label']==chosen['label'] and '已应用' in result['answer']
 assert '可以随时比较步行与驾车' not in result['answer']


def test_changed_preferences_reject_stale_apply_without_partial_mutation(client,monkeypatch):
 s=setup(client,monkeypatch);shown=asyncio.run(cities.arrival_options(s));before=copy.deepcopy(s)
 s['trip_brief']['styles']=['经济'];saved=copy.deepcopy(s)
 import pytest
 with pytest.raises(ValueError,match='已变化'):asyncio.run(transport_choices.apply_selected(s,shown['options'][0]['option_id']))
 assert s==saved and s['stop_ids']==before['stop_ids']


def test_switching_arrival_scheme_replaces_generated_nodes_only(client,monkeypatch):
 s=setup(client,monkeypatch);first=asyncio.run(cities.arrival_options(s));rail=next(o for o in first['options'] if o['mode']=='rail' and o['available'])
 asyncio.run(transport_choices.apply_selected(s,rail['option_id']));old=set(next(iter(s['applied_arrivals'].values()))['managed_ids'])
 newer=asyncio.run(cities.arrival_options(s));drive=next(o for o in newer['options'] if o['mode']=='driving')
 asyncio.run(transport_choices.apply_selected(s,drive['option_id']))
 assert 'visit-keep' in s['stop_ids'] and not old.intersection(s['stop_ids'])
 assert len(s['stop_ids'])==3


def test_scheme_ordinal_out_of_range_is_not_faked_as_success(client,monkeypatch):
 s=setup(client,monkeypatch);asyncio.run(cities.arrival_options(s))
 choice=transport_choices.requested_choice(s,'应用第九个方案')
 assert not choice['option_id'] and '编号' in choice['message']
 assert transport_choices.requested_choice(s,'不要应用第一个方案') is None


def test_chat_transport_navigates_once_after_apply(client,monkeypatch):
 s=setup(client,monkeypatch);asyncio.run(cities.arrival_options(s))
 r=client.post('/api/v1/conversations/'+s['id']+'/turns',json={'text':'应用第一个方案','references':[],'expected_revision':s['revision'],'client_request_id':'apply-workflow'})
 assert r.status_code==200
 events=client.get('/api/v1/turns/'+r.json()['turn_id']+'/events').text
 assert 'turn.failed' not in events,events
 entries=[json.loads(line[6:]) for line in events.splitlines() if line.startswith('data: ')]
 pages=[e['payload']['page'] for e in entries if e['type']=='workspace.navigate']
 assert pages==['itinerary']
 committed=next(e['payload']['state'] for e in entries if e['type']=='itinerary.committed')
 assert committed['last_applied_transport'] and len(committed['stop_ids'])>1


def test_delete_trip_removes_chat_and_revisions_but_keeps_favorite(client,monkeypatch):
 import sqlite3
 s=setup(client,monkeypatch);a=main.store.archive(s,'独立收藏')
 r=client.post('/api/v1/conversations/'+s['id']+'/delete',json={'expected_revision':s['revision']});assert r.status_code==200
 assert client.get('/api/v1/conversations/'+s['id']).status_code==404
 assert all(t['id']!=s['id'] for t in client.get('/api/v1/conversations').json()['sessions'])
 assert client.get('/api/v1/archives/'+a['id']).status_code==200
 with sqlite3.connect(main.store.path) as db:assert db.execute('SELECT count(*) FROM versions WHERE session_id=?',(s['id'],)).fetchone()[0]==0
 assert client.post('/api/v1/archives/'+a['id']+'/delete',json={}).status_code==200
 assert client.get('/api/v1/archives/'+a['id']).status_code==404


def test_delete_conflict_preserves_trip(client,monkeypatch):
 s=setup(client,monkeypatch)
 assert client.post('/api/v1/conversations/'+s['id']+'/delete',json={'expected_revision':s['revision']-1}).status_code==409
 assert client.get('/api/v1/conversations/'+s['id']).status_code==200


def test_discussed_choice_can_be_applied_with_just_apply(client,monkeypatch):
 s=setup(client,monkeypatch);shown=asyncio.run(cities.arrival_options(s));option=shown['options'][1]
 response=client.post('/api/v1/conversations/'+s['id']+'/transport/focus',json={'expected_revision':s['revision'],'option_id':option['option_id']})
 assert response.status_code==200
 assert transport_choices.requested_choice(s,'应用')['option_id']==option['option_id']
 assert transport_choices.requested_choice(s,'把清淡偏好应用到所有天') is None


def test_common_choose_phrasing_uses_same_visible_number(client,monkeypatch):
 s=setup(client,monkeypatch);shown=asyncio.run(cities.arrival_options(s))
 for text in ('选择第一个方案','选第一个方案','用第一个','不要第二个方案，应用第一个方案'):
  assert transport_choices.requested_choice(s,text)['option_id']==shown['options'][0]['option_id'],text


def test_new_destination_search_opens_map_instead_of_empty_itinerary():
 from backend.app.workflow import outcome
 before={'profile':{'city':'杭州'},'stop_ids':[],'stop_settings':{},'candidate_ids':[]}
 after={**before,'profile':{'city':'深圳'},'candidate_ids':['new-result']}
 assert outcome(before,after,'找深圳好玩的地方')['page']=='map'


def test_frozen_saved_choices_still_apply_after_process_cache_loss(client,monkeypatch):
 s=setup(client,monkeypatch);shown=asyncio.run(cities.arrival_options(s));s['arrival_options']=copy.deepcopy(shown)
 journeys.options_cache.clear();transport_choices.latest.clear()
 asyncio.run(transport_choices.apply_selected(s,shown['options'][0]['option_id']))
 assert s['last_applied_transport'] and 'visit-keep' in s['stop_ids']
 assert transport_choices.requested_choice(s,'选择第一个餐厅') is None


def test_chat_compound_uses_mcp_and_leaves_return_pending_until_applied(client, monkeypatch):
    from mcp import ClientSession
    from backend.app import offline_interpreter

    trip = setup(client, monkeypatch, day=2)
    trip["profile"]["date"] = "2030-12-04"
    trip = main.store.save(trip, trip["revision"])
    path = "/api/v1/conversations/" + trip["id"]
    calls = []
    original_call = ClientSession.call_tool

    async def record_call(self, name, arguments, *args, **kwargs):
        reply = await original_call(self, name, arguments, *args, **kwargs)
        calls.append((self, name, arguments, copy.deepcopy(reply.structuredContent)))
        return reply

    monkeypatch.setattr(ClientSession, "call_tool", record_call)
    monkeypatch.setattr(offline_interpreter, "interpret", lambda state: agent.Decision(
        brief_patch={"days": 3},
        tasks=[
            agent.DecisionStep(task_id="visit", intent="search", city="杭州", query="公园",
                               target_days=[2], recommendation_only=True),
            agent.DecisionStep(task_id="return", intent="transport", arrival_advice=True,
                               transport_request={
                                   "id": "home", "day": 3, "day_explicit": True, "date_kind": "derived",
                                   "origin_city": "杭州", "destination_city": "上海",
                                   "purpose": "return", "not_before": "14:00", "modes": ["rail", "driving"],
                               }),
        ],
    ))

    turn = client.post(path + "/turns", json={
        "text": "多玩一天，第二天推荐几个公园，第三天下午先比较返程",
        "expected_revision": trip["revision"], "references": [], "client_request_id": "mcp-compound",
    }).raise_for_status().json()
    events = client.get("/api/v1/turns/" + turn["turn_id"] + "/events").raise_for_status().text
    assert "turn.completed" in events and "turn.failed" not in events, events
    pending = client.get(path).raise_for_status().json()
    assert pending["trip_brief"]["days"] == 3
    assert pending["stop_ids"] == trip["stop_ids"]
    assert pending["candidate_ids"]
    assert not pending.get("applied_arrivals")
    assert pending["arrival_options"]["date"] == "2030-12-06"
    assert pending["arrival_options"]["placement"]["day"] == 3
    assert {"lookup_places", "compare_intercity", "calculate_itinerary", "lookup_weather"} <= {
        name for _, name, _, _ in calls
    }
    assert len({session for session, _, _, _ in calls}) == 1
    _, _, arguments, result = next(call for call in calls if call[1] == "compare_intercity")
    assert arguments["trip"]["transport_request"]["day"] == 3
    assert not {"id", "revision", "messages"} & arguments["trip"].keys()
    assert all("option_id" not in option for option in result["data"]["options"])

    option = next(option for option in pending["arrival_options"]["options"] if option["available"])
    applied = client.post(path + "/transport/apply", json={
        "expected_revision": pending["revision"], "option_id": option["option_id"],
    }).raise_for_status().json()
    assert applied["last_applied_transport"]["label"] == option["label"]
    assert any(applied["stop_settings"][pid]["day"] == 3 for pid in applied["stop_ids"])
    restored = client.post(path + "/undo", json={"expected_revision": applied["revision"]}).raise_for_status().json()
    assert restored["stop_ids"] == pending["stop_ids"]
    assert restored["trip_brief"]["days"] == 3
