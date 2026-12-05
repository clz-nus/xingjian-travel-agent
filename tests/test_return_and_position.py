import asyncio,copy
from backend.app import main,agent,cities,journeys,planning,transport_choices
from backend.app.state import normalize
from backend.app.transport_context import administrative,requested_transport,placement
from backend.app.stop_placement import move_stop
from backend.app.providers import demo_places


def make(client,monkeypatch):
 s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();s['profile'].update(city='深圳',origin_city='莆田',date='2026-12-01');s['trip_brief'].update(days=3,styles=['休闲','舒适']);s['onboarding_completed']=True
 a={**demo_places()[0],'id':'visit-one','name':'深圳人才公园','city':'深圳','photos':[],'location':[114.02,22.53]};b={**a,'id':'visit-last','name':'莲花山公园','location':[114.06,22.56]}
 s['place_archive']={a['id']:a,b['id']:b};s['stop_ids']=[a['id'],b['id']];s['stop_settings']={a['id']:{'day':1,'minutes':60,'kind':'visit','source':'用户设置'},b['id']:{'day':3,'minutes':90,'kind':'visit','source':'用户设置'}}
 async def route(a,b,mode,data_mode):return {'duration_s':600,'duration_minutes':10,'distance_m':4000,'points':[a,b],'mode':mode,'source':'fixture road'}
 async def locate(city,mode='demo'):return {'city':city,'name':city,'province':'广东' if city=='深圳' else '福建','location':[114.06,22.56] if city=='深圳' else [119.07,25.35],'source':'fixture'}
 async def search(query,city,mode,*args,**kw):
  if query!='高铁站':return []
  return [{**a,'id':'station:'+city,'name':'深圳北站' if city=='深圳' else '莆田站','city':city,'category':'交通设施;火车站','type_code':'150200','location':[114.03,22.61] if city=='深圳' else [119.07,25.35]}]
 monkeypatch.setattr(journeys,'get_route',route);monkeypatch.setattr(planning,'get_route',route);monkeypatch.setattr(cities,'locate_city',locate);monkeypatch.setattr(journeys,'search_places',search);monkeypatch.setattr(agent,'model_key',lambda:'')
 s['plan']=asyncio.run(planning.build_plan(normalize(s)));s=main.store.save(s,s['revision']);return s


def request(s,text):
 interpreted=asyncio.run(agent.understand({'session':s,'text':text,'refs':[]}));return asyncio.run(agent.execute({'session':s,'decision':interpreted['decision'],'text':text,'refs':[]}))


def apply_rail(s):
 shown=asyncio.run(cities.arrival_options(s));rail=next(o for o in shown['options'] if o['mode']=='rail' and o['available']);asyncio.run(transport_choices.apply_selected(s,rail['option_id']));return shown


def test_return_query_preserves_destination_and_uses_last_day_after_visits(client,monkeypatch):
 s=make(client,monkeypatch);before=copy.deepcopy(s['profile']);result=request(s,'我要从深圳回莆田，帮我看看交通方案')
 assert s['profile']==before
 shown=s['arrival_options'];assert shown['origin_city']=='深圳' and shown['destination_city']=='莆田'
 assert shown['placement']['day']==3 and shown['placement']['anchor_id']=='visit-last' and shown['placement']['position']=='after'
 assert shown['date']=='2026-12-03' and '第 3 天' in result['answer']
 o=next(o for o in shown['options'] if o['available'] and o['mode']=='rail');asyncio.run(transport_choices.apply_selected(s,o['option_id']))
 assert s['active_day']==3 and s['profile']==before
 record=next(iter(s['applied_arrivals'].values()));assert all(s['stop_settings'][i]['day']==3 for i in record['managed_ids'])
 assert s['stop_ids'].index('visit-last')<min(s['stop_ids'].index(i) for i in record['managed_ids'])
 assert [p['place_id'] for p in s['plan']['days'][0]['stops']]==['visit-one']
 visible=[s['place_archive'][i]['name'] for i in s['stop_ids'] if not administrative(s['place_archive'][i])]
 assert visible==['深圳人才公园','莲花山公园','深圳北站','莆田站']


def test_explicit_return_day_time_are_local_to_leg(client,monkeypatch):
 s=make(client,monkeypatch);old=copy.deepcopy(s['profile']);request(s,'第2天下午六点从深圳回莆田')
 assert s['profile']==old and s['transport_request']['day']==2 and s['transport_request']['not_before']=='18:00'
 shown=apply_rail(s);assert shown['date']=='2026-12-02' and s['active_day']==2
 assert s['stop_settings']['visit-last']['day']==3


def test_single_destination_return_uses_current_trip_city(client,monkeypatch):
 s=make(client,monkeypatch);r=requested_transport(s,'最后一天返回莆田')
 assert r['origin_city']=='深圳' and r['destination_city']=='莆田' and r['day']==3


def test_legacy_reversed_profile_is_repaired_from_visit_city(client,monkeypatch):
 s=make(client,monkeypatch);s['profile'].update(city='莆田',origin_city='深圳');request(s,'我要从深圳回莆田')
 assert s['profile']['city']=='深圳' and s['transport_request']['destination_city']=='莆田'


def test_node_can_be_moved_to_another_day_before_another_node(client,monkeypatch):
 s=make(client,monkeypatch);r=client.post('/api/v1/conversations/'+s['id']+'/move-stop',json={'expected_revision':s['revision'],'place_id':'visit-one','day':3,'position':'after','anchor_id':'visit-last'})
 assert r.status_code==200,r.text
 updated=r.json();assert updated['active_day']==3 and updated['stop_settings']['visit-one']['day']==3
 assert updated['stop_ids']==['visit-last','visit-one'] and updated['plan']['days'][0]['stops']==[]
 assert updated['plan']['days'][2]['stops'][1]['arrival']>updated['plan']['days'][2]['stops'][0]['departure']


def test_transport_chain_moves_together_and_does_not_keep_inferred_departure_floor(client,monkeypatch):
 s=make(client,monkeypatch);request(s,'从深圳回莆田');apply_rail(s)
 record=next(iter(s['applied_arrivals'].values()));pid=next(i for i in record['managed_ids'] if not administrative(s['place_archive'][i]))
 asyncio.run(move_stop(s,pid,2,'end','',True))
 assert s['active_day']==2 and all(s['stop_settings'][i]['day']==2 for i in record['managed_ids'])
 assert s['stop_settings']['visit-last']['day']==3
 assert all(not s['stop_settings'][i].get('not_before') for i in record['managed_ids'] if administrative(s['place_archive'][i]))
 assert s['transport_request']['day']==2 and s['transport_request']['day_explicit']


def test_invalid_move_does_not_change_anything(client,monkeypatch):
 import pytest
 s=make(client,monkeypatch);before=copy.deepcopy(s)
 with pytest.raises(ValueError):asyncio.run(move_stop(s,'visit-last',2,'before','visit-one'))
 assert s==before


def test_chat_node_position_changes_use_same_placement_logic(client,monkeypatch):
 s=make(client,monkeypatch);result=request(s,'把深圳人才公园移到第3天莲花山公园之后')
 assert s['stop_ids']==['visit-last','visit-one'] and s['stop_settings']['visit-one']['day']==3
 assert '已将' in result['answer']


def test_same_station_can_appear_on_departure_and_return(client,monkeypatch):
 s=make(client,monkeypatch);s['transport_request']={'id':'outbound-test','origin_city':'莆田','destination_city':'深圳','purpose':'outbound','day':1,'day_explicit':True,'position':'start'};apply_rail(s)
 outbound=next(iter(s['applied_arrivals'].values()))['managed_ids'][:]
 request(s,'最后一天从深圳回莆田');shown=apply_rail(s)
 assert set(outbound).issubset(s['stop_ids']) and len(s['applied_arrivals'])==2
 station_names=[s['place_archive'][pid]['name'] for pid in s['stop_ids'] if s['stop_settings'][pid].get('kind')=='station']
 assert station_names.count('深圳北站')==2 and station_names.count('莆田站')==2
 assert len(s['stop_ids'])==len(set(s['stop_ids']))


def test_auto_return_tracks_extended_trip_but_user_move_stays_explicit(client,monkeypatch):
 s=make(client,monkeypatch);s['transport_request']=requested_transport(s,'从深圳回莆田');s['trip_brief']['days']=4
 assert placement(s)['day']==4
 s['transport_request'].update(day=2,day_explicit=True);assert placement(s)['day']==2


def test_overnight_return_has_next_day_clock_markers(client,monkeypatch):
 s=make(client,monkeypatch);request(s,'最后一天晚上十点从深圳回莆田');apply_rail(s)
 day=s['plan']['days'][2];assert day['finish_day_offset']>=1
 assert day['stops'][-1]['arrival_day_offset']>=1


def test_administrative_boundaries_are_not_exported_as_visit_headings(client,monkeypatch):
 from backend.app.trip_exports import markdown
 s=make(client,monkeypatch);request(s,'从深圳回莆田');apply_rail(s)
 text=markdown(s);headings=[line for line in text.splitlines() if line.startswith('### ')]
 assert all('出发点' not in line and '抵达点' not in line for line in headings)
 assert any('深圳北站' in line for line in headings) and any('莆田站' in line for line in headings)


def test_explicit_early_return_reports_conflict_with_existing_visit(client,monkeypatch):
 s=make(client,monkeypatch);s['transport_request']=requested_transport(s,'最后一天上午9点从深圳回莆田')
 place=placement(s);assert place['not_before']=='09:00' and place['effective_departure']=='10:30' and '预计 10:30 结束' in place['warning']


def test_explicit_early_transport_can_start_before_daily_sightseeing_default(client,monkeypatch):
 s=make(client,monkeypatch);request(s,'第2天早上六点从深圳回莆田');apply_rail(s)
 assert s['profile']['start_time']=='09:00' and s['plan']['days'][1]['start_time']=='06:00'
 assert s['plan']['days'][1]['stops'][0]['arrival']=='06:00'


def test_reapplying_return_replaces_legacy_first_day_nodes(client,monkeypatch):
 s=make(client,monkeypatch);s['transport_request']={'id':'old-wrong-placement','origin_city':'深圳','destination_city':'莆田','purpose':'outbound','day':1,'day_explicit':True,'position':'start'};apply_rail(s)
 record=copy.deepcopy(next(iter(s['applied_arrivals'].values())));old=set(record['managed_ids']);s['applied_arrivals']={'1':{k:record[k] for k in ('choice_key','label','managed_ids','day')}};s.pop('transport_request',None);s['profile'].update(city='莆田',origin_city='深圳')
 request(s,'我要从深圳回莆田');apply_rail(s)
 assert s['profile']['city']=='深圳' and s['active_day']==3
 assert not {pid for pid in old if administrative(s['place_archive'][pid])}.intersection(s['stop_ids']) and len(s['applied_arrivals'])==1
 assert all(s['stop_settings'][pid]['day']==3 for pid in old.intersection(s['stop_ids']))
 assert s['stop_settings']['visit-one']['day']==1 and s['stop_settings']['visit-last']['day']==3


def test_archived_route_keeps_transport_group_for_position_editing(client,monkeypatch):
 s=make(client,monkeypatch);request(s,'从深圳回莆田');apply_rail(s);a=main.store.archive(s,'返程参考')
 result=client.post('/api/v1/conversations',json={'mode':'demo','reference_archive_id':a['id']});assert result.status_code==200,result.text
 cloned=result.json();assert cloned.get('applied_arrivals') and cloned['profile']['date']==''
 assert cloned['transport_request']['date']==''


def test_moving_dated_service_clears_old_exact_times_from_current_state(client,monkeypatch):
 s=make(client,monkeypatch);request(s,'从深圳回莆田');apply_rail(s);record=next(iter(s['applied_arrivals'].values()))
 target=next(pid for pid in record['managed_ids'] if s['stop_settings'][pid].get('journey'))
 s['stop_settings'][target]['journey'].update(date='2026-12-03',departure_time='12:00',arrival_time='17:00',service_id='old-service',pending=False)
 asyncio.run(move_stop(s,target,2,'end','',True))
 journey=s['stop_settings'][target]['journey'];assert journey['pending'] and journey['stale'] and not journey['departure_time'] and not journey['service_id']
 assert '重新核实' in s['last_position_change']
import pytest

@pytest.mark.parametrize('legacy_request', ['missing', None, {}])
@pytest.mark.parametrize('legacy_placement', ['missing', None])
def test_legacy_chain_without_request_can_be_moved_and_saved(client,monkeypatch,legacy_request,legacy_placement):
 s=make(client,monkeypatch);request(s,'从深圳回莆田');apply_rail(s)
 record=copy.deepcopy(next(iter(s['applied_arrivals'].values())))
 legacy={k:record[k] for k in ('choice_key','label','managed_ids','day')}
 if legacy_placement is None:legacy['placement']=None
 s['applied_arrivals']={'1':legacy}
 s.pop('transport_request',None)
 if legacy_request!='missing':s['transport_request']=legacy_request
 s=main.store.save(s,s['revision'])
 before=copy.deepcopy(s);pid=next(p for p in record['managed_ids'] if s['stop_settings'][p].get('kind')=='station')
 response=client.post('/api/v1/conversations/'+s['id']+'/move-stop',json={'expected_revision':s['revision'],'place_id':pid,'day':2,'position':'end','whole_transport':True})
 assert response.status_code==200,response.text
 saved=main.store.get(s['id'])
 assert saved['revision']==s['revision']+1 and saved['active_day']==2
 assert saved['profile']==before['profile'] and saved['stop_settings']['visit-last']['day']==3
 assert all(saved['stop_settings'][p]['day']==2 for p in record['managed_ids'])
 assert saved['applied_arrivals']['1']['placement']['day']==2
 assert saved['plan']['days'][1]['stops'] and saved['plan']['days'][0]['stops'][0]['place_id']=='visit-one'
