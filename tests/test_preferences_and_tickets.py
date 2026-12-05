import asyncio,copy,json
from datetime import timedelta
import httpx,pytest
from backend.app import agent,ticket_services as tickets,terminals,journeys,workspace,config
from backend.app.state import normalize
from backend.app.personalization import personalize,queries,collapse_places
from backend.app.preference_policy import grounded_reply,trip_summary
from backend.app.providers import demo_places


def make():
 s=normalize({'id':'prefs-test','revision':0,'mode':'live','profile':{'city':'深圳','origin_city':'莆田','date':'','start_time':'09:00','end_time':'22:00','transport':'walking'},'places':[],'stop_ids':[],'messages':[],'plan':None})
 s['onboarding_completed']=True;s['trip_brief'].update(days=3,adults=2,seniors=1,children=1,styles=['休闲','舒适'],dietary='清淡',walking_limit_minutes=40)
 return s


def place(id,name,city='莆田',**kw):return {**demo_places()[0],'id':id,'name':name,'city':city,'location':[119.07,25.35],'category':'交通设施;火车站','type_code':'150200',**kw}


def test_model_defaults_do_not_replace_saved_preferences_in_nested_tasks():
 s=make();d=agent.Decision(intent='chat',brief_patch={'days':1,'adults':1,'seniors':0,'children':0,'styles':['经济'],'dietary':''},tasks=[{'intent':'search','query':'景点','brief_patch':{'days':2,'walking_limit_minutes':120}}])
 d=agent.orchestrate_decision(d,s,'我要从莆田去深圳旅游，请比较高铁和飞机')
 assert d.brief_patch=={} and all(not t.brief_patch for t in d.tasks)
 assert s['trip_brief']['days']==3 and '舒适' in s['trip_brief']['styles']


def test_explicit_preference_change_survives_guard():
 s=make();d=agent.rule_decision({'session':s,'text':'改成玩两天，2位成人和1位老人，预算每人1000元，饮食不辣','refs':[]})
 assert d.brief_patch['days']==2 and d.brief_patch['budget_per_person']==1000 and '辣' in d.brief_patch['dietary']


def test_repeated_intake_questions_removed_but_missing_date_question_kept():
 s=make();reply='请问预计旅行天数是多少？同行人数及年龄情况如何？有无特别偏好或忌讳？请确认出发日期？'
 out=grounded_reply(reply,s)
 assert '天数' not in out and '同行人数' not in out and '特别偏好' not in out and '出发日期' in out
 assert '3 天' in trip_summary(s) and '1 位老人' in trip_summary(s) and '舒适' in trip_summary(s)


def test_saved_preferences_change_queries_and_rankings():
 b=make()['trip_brief'];assert queries(b)[1]=='公园'
 assert queries({**b,'interests':['历史文化']})[1]=='博物馆'
 park=place('p','人民公园',category='风景名胜;公园');mountain=place('m','徒步穿越山顶',category='登山')
 ranked=personalize([mountain,park],b)
 assert ranked[0]['id']=='p' and ranked[0]['recommendation_reasons']
 assert not personalize([mountain],{**b,'avoid':'不爬山'})


def test_food_budget_is_divided_by_days_and_unknown_is_not_cheap():
 b={**make()['trip_brief'],'budget_per_person':600,'days':3,'styles':['经济']}
 expensive=place('e','餐厅甲',category='餐饮',cost='100');cheap=place('c','餐厅乙',category='餐饮',cost='40')
 out=personalize([expensive,cheap],b)
 assert out[0]['id']=='c' and '50' in ' '.join(out[0]['recommendation_reasons'])


def test_generic_attraction_results_collapse_internal_park_pois():
 a=place('a','莲花山公园',category='公园');b=place('b','莲花山公园山顶广场',category='公园');c=place('c','深圳湾公园',category='公园')
 assert [p['id'] for p in collapse_places([b,a,c])]==['a','c']


@pytest.mark.parametrize('name,category',[('莆田火车站(西广场)(公交站)','公交车站'),('莆田站地铁站','地铁站'),('莆田站停车场','火车站'),('莆田站出站口','火车站')])
def test_rail_bus_metro_and_entrances_are_never_terminals(name,category):
 assert not terminals.terminal(place('bad',name,category=category),'rail')


def test_station_aliases_dedup_but_distinct_station_codes_remain():
 result=terminals.unique_terminals([place('alias','莆田火车站'),place('root','莆田站'),place('other','仙游站')],'rail')
 assert len(result)==2 and result[0]['id']=='root' and len({p['terminal_key'] for p in result})==2


def test_airport_terminal_buildings_collapse_by_iata():
 base={'location':[113.808156,22.636116]}
 result=terminals.unique_terminals([place('t3','深圳宝安国际机场T3航站楼',category='航站楼',type_code='150104',location=base['location']),place('sxz','深圳宝安国际机场',category='民用机场',type_code='150100',location=base['location'])],'flight')
 assert len(result)==1 and result[0]['id']=='sxz' and result[0]['iata']=='SZX'


def test_real_services_dedup_and_unknown_fares_not_zero():
 row={'trainNo':'D3333','fromStation':'莆田','toStation':'深圳北','departureTime':'09:30','arrivalTime':'14:10'}
 result=tickets.normalize({'data':[row,row,{**row,'trainNo':'D3335'}]},'rail','2026-12-03')
 assert len(result)==2 and result[0]['duration_minutes']==280 and result[0]['price'] is None


def test_json_and_sse_provider_response_decoding():
 response=httpx.Response(200,headers={'content-type':'text/event-stream'},text='event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"tools":[]}}\n\n')
 assert tickets.decode_response(response)['result']=={'tools':[]}


def test_unconfigured_trial_does_not_make_network_request(monkeypatch):
 monkeypatch.setattr(tickets,'enabled',lambda:False)
 async def forbidden(*a,**k):raise AssertionError('network must not be called')
 monkeypatch.setattr(tickets,'train_services',forbidden)
 s=make();s['profile']['date']=(tickets.now().date()+timedelta(days=1)).isoformat()
 assert asyncio.run(tickets.query_trip(s,[]))['status']=='not_configured'


def test_no_date_asks_only_date_not_saved_people(monkeypatch):
 monkeypatch.setattr(tickets,'enabled',lambda:True)
 result=asyncio.run(tickets.query_trip(make(),[]))
 assert result['status']=='needs_date' and '已沿用' in result['message']


def test_trial_budget_stops_before_exceeding_limit(tmp_path,monkeypatch):
 monkeypatch.setattr(tickets,'ROOT',tmp_path)
 values={'VARIFLIGHT_API_KEY':'test-not-a-real-key','VARIFLIGHT_DAILY_POINT_LIMIT':'25'}
 monkeypatch.setattr(tickets,'setting',lambda k,d='':values.get(k,d))
 assert tickets.usage(25)['local_daily_points']==25
 with pytest.raises(tickets.TicketError):tickets.usage(25)
 assert tickets.usage()['local_daily_points']==25


def test_mcp_flights_cache_and_rejects_paid_rail_tool(monkeypatch):
 monkeypatch.setattr(tickets,'enabled',lambda:True);monkeypatch.setattr(tickets,'setting',lambda k,d='':'fake-key-09' if k=='VARIFLIGHT_API_KEY' else d)
 calls=[];spent=[];tickets._cache.clear();tickets._locks.clear()
 async def rpc(client,method,params=None,rid=1):
  calls.append((method,params))
  if method=='tools/list':return {'tools':[{'name':'searchFlightsByDepArr'}]}
  if method=='tools/call':return {'content':[{'type':'text','text':'{"data":[]}'}]}
  return {}
 monkeypatch.setattr(tickets,'rpc',rpc);monkeypatch.setattr(tickets,'usage',lambda n=0:spent.append(n))
 async def run():
  args={'dep':'SZX','arr':'FOC','date':'2026-12-03'}
  await tickets.call_tool('searchFlightsByDepArr',args);await tickets.call_tool('searchFlightsByDepArr',args)
 asyncio.run(run())
 actual=[p for m,p in calls if m=='tools/call'];assert len(actual)==1 and actual[0]['arguments']['dep']=='SZX' and spent==[50]
 with pytest.raises(tickets.TicketError):asyncio.run(tickets.call_tool('searchTrainTickets',{}))
 tickets._cache.clear();tickets._locks.clear()


def test_provider_error_text_not_accepted_as_timetable(monkeypatch):
 monkeypatch.setattr(tickets,'enabled',lambda:True);monkeypatch.setattr(tickets,'usage',lambda n=0:None);tickets._cache.clear();tickets._locks.clear()
 async def rpc(client,method,params=None,rid=1):
  if method=='tools/list':return {'tools':[{'name':'searchFlightsByDepArr'}]}
  if method=='tools/call':return {'content':[{'type':'text','text':'Error executing tool: no credits'}]}
  return {}
 monkeypatch.setattr(tickets,'rpc',rpc)
 with pytest.raises(tickets.TicketError):asyncio.run(tickets.call_tool('searchFlightsByDepArr',{'dep':'FOC','arr':'SZX','date':'2026-12-03'}))


def test_new_preference_invalidates_cached_arrival_options():
 s=make();from backend.app.trip_brief import signature
 s['arrival_options']={'brief_signature':signature(s['trip_brief']),'options':[]}
 assert 'arrival_options' in normalize(copy.deepcopy(s))
 s['trip_brief']['styles']=['经济']
 assert 'arrival_options' not in normalize(s)


def test_saved_service_sets_actual_duration_and_catches_missed_train():
 from backend.app.planning import build_plan
 s=make();a=place('a','莆田站');b=place('b','深圳北站',city='深圳');s['place_archive']={'a':a,'b':b};s['places']=[a,b];s['stop_ids']=['a','b'];s['trip_brief']['days']=1
 s['stop_settings']={'a':{'kind':'station','minutes':45,'not_before':'09:15','day':1},'b':{'kind':'station','minutes':20,'transport':'rail','day':1,'journey':{'mode':'rail','from_id':'a','to_id':'b','minutes':240,'pending':False,'source':'fixture','departure_time':'10:00','service_number':'D3333'}}}
 plan=asyncio.run(build_plan(s));assert plan['stops'][1]['arrival']=='14:00' and plan['legs'][0]['duration_minutes']==240
 s['stop_settings']['a']['minutes']=120
 plan=asyncio.run(build_plan(s));assert plan['legs'][0]['duration_s'] is None and any('无法赶上' in n for n in plan['warnings'])


def test_trial_settings_are_optional_secret_safe_and_default_disabled(client,monkeypatch,tmp_path):
 monkeypatch.setattr(config,'ROOT',tmp_path);monkeypatch.setattr(tickets,'ROOT',tmp_path)
 original=config.setting
 monkeypatch.setattr(config,'FILE',{})
 result=client.post('/api/v1/account',json={'profile':{},'settings':{},'keys':{'VARIFLIGHT_API_KEY':'test-trial-secret'},'traffic':{'trial_enabled':False,'daily_point_limit':50}})
 assert result.status_code==200 and 'test-trial-secret' not in result.text
 assert result.json()['configuration']['configured']['VARIFLIGHT_API_KEY']
 assert result.json()['configuration']['traffic']['trial_enabled'] is False
 assert 'test-trial-secret' in (tmp_path/'.env.local').read_text()


def test_airport_registry_coordinates_are_longitude_latitude():
 for a in terminals.AIRPORTS:
  lon,lat=a['location'];assert 73<lon<136 and 15<lat<55
 assert terminals.airport_record({'location':[113.808156,22.636116]})['iata']=='SZX'


def test_airport_under_construction_is_not_a_departure_airport():
 assert not terminals.terminal(place('bad-air','深圳龙华机场(建设中)',category='飞机场',type_code='150104'),'flight')


def test_scheduled_service_cannot_silently_follow_changed_trip_date():
 from backend.app.planning import build_plan
 s=make();a=place('a','莆田站');b=place('b','深圳北站',city='深圳');s['profile']['date']='2026-12-04';s['trip_brief']['days']=1
 s.update(place_archive={'a':a,'b':b},places=[a,b],stop_ids=['a','b'],stop_settings={'a':{'minutes':0,'day':1},'b':{'minutes':20,'day':1,'transport':'rail','journey':{'from_id':'a','minutes':240,'pending':False,'date':'2026-12-03','source':'fixture','departure_time':'10:00'}}})
 plan=asyncio.run(build_plan(s));assert plan['legs'][0]['duration_s'] is None and any('日期或所属天已修改' in n for n in plan['warnings'])


def test_model_preference_prose_does_not_become_impossible_poi_keyword():
 from backend.app.personalization import retrieval_query
 b=make()['trip_brief']
 assert retrieval_query('深圳 适合家庭 休闲 舒适 清淡饮食 景点',b,'深圳')=='景点'
 assert retrieval_query('深圳热门旅游景点',b,'深圳')=='景点'
 assert retrieval_query('深圳湾公园附近景点',b,'深圳')=='深圳湾公园附近景点'
 assert retrieval_query('博物馆',b,'深圳')=='博物馆'


def test_trial_lifetime_cap_applies_across_days(tmp_path,monkeypatch):
 import sqlite3,hashlib
 monkeypatch.setattr(tickets,'ROOT',tmp_path)
 values={'VARIFLIGHT_API_KEY':'cap-test','VARIFLIGHT_DAILY_POINT_LIMIT':'5000'}
 monkeypatch.setattr(tickets,'setting',lambda k,d='':values.get(k,d))
 tickets.usage()
 key=hashlib.sha256(b'cap-test').hexdigest()[:20]
 with sqlite3.connect(tmp_path/'data/traffic_usage.db') as db:db.execute('INSERT INTO usage VALUES (?,?,?)',('2026-01-01',key,5000))
 with pytest.raises(tickets.TicketError,match='累计'):tickets.usage(25)


def test_old_live_quote_is_not_reused_as_current_model_memory():
 from backend.app.trip_brief import signature
 s=make();s['arrival_options']={'brief_signature':signature(s['trip_brief']),'ticket_query':{'offers':[{'id':'old'}],'queried_at':'2020-01-01T00:00:00+08:00'}}
 normalize(s)
 assert 'arrival_options' not in s and s['current_memory']['arrival_options']=={}


def test_transport_memory_keeps_actionable_ids_without_duplicate_payload():
 from backend.app.trip_brief import transport_memory
 out=transport_memory({'options':[{'option_id':'choose-me','mode':'flight','available':True,'terminals':[{'photos':['x'*1000]}],'chain_preview':[{'name':'机场'}],'connection_plan':{'raw':'x'*10000}}],'ticket_query':{'status':'queried','offers':[{'raw':'x'*10000}]}})
 assert out['options'][0]['option_id']=='choose-me' and out['options'][0]['chain']==['机场']
 assert 'raw' not in json.dumps(out) and 'offers' not in out['ticket_query']
