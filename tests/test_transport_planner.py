import asyncio
from datetime import timedelta
from backend.app import transport_planner as planner,journeys,ticket_services as tickets,terminals
from backend.app.state import normalize
from backend.app.providers import demo_places

def sample():
 base=demo_places()[0]
 a={**base,'id':'a','name':'莆田出发点','city':'莆田','province':'福建','location':[119,25]};b={**base,'id':'b','name':'深圳目的地','city':'深圳','province':'广东','location':[114,22]}
 def station(id,name,city,loc):return {**base,'id':id,'name':name,'city':city,'location':loc,'category':'交通设施;火车站','type_code':'150200'}
 p=station('p','莆田站','莆田',[119.01,25.01]);f=station('f','福田站','深圳',[114.01,22.01]);n=station('n','深圳北站','深圳',[114.1,22.1])
 s=normalize({'id':'planner-test','revision':0,'mode':'live','profile':{'origin_city':'莆田','city':'深圳','date':(tickets.now().date()+timedelta(days=1)).isoformat(),'start_time':'09:00','end_time':'22:00','transport':'driving'},'places':[a,b],'place_archive':{'a':a,'b':b},'stop_ids':[],'messages':[],'plan':None,'trip_brief':{'adults':2,'seniors':1,'styles':['舒适']}})
 async def search(query,city,*args):return [p] if city=='莆田' else [f,n]
 return s,a,b,p,f,n,search

def test_model_selects_long_distance_hub_from_grounded_candidates(monkeypatch):
 s,a,b,p,f,n,search=sample();planner._cache.clear();seen=[]
 async def ask(system,payload):
  seen.append(payload)
  return {'summary':'老人同行优先核实长途主站并减少换乘','rail_pairs':[{'from_id':'p','to_id':'invented'},{'from_id':'p','to_id':'n','reason':'深圳北为待核实长途主站候选'}]}
 monkeypatch.setattr(planner,'ask',ask)
 result=asyncio.run(planner.prepare(s,a,b,['rail'],searcher=search))
 assert result['model_used'] and result['pairs']['rail'][0][1]['id']=='n'
 assert all(y['id'] in ('f','n') for x,y in result['pairs']['rail'])
 assert seen[0]['preferences']['seniors']==1 and result['reasons']['p|n']

def test_model_plan_precedes_real_query_and_cannot_fabricate_service(monkeypatch):
 s,a,b,p,f,n,search=sample();planner._cache.clear();events=[]
 async def ask(system,payload):
  events.append('model')
  if 'options' in payload:
   index=next(row['index'] for row in payload['options'] if row['verified_timetable'])
   return {'order':[index],'reason':'有可核实车次，结合老人同行减少换乘'}
  return {'summary':'先核实深圳北','rail_pairs':[{'from_id':'p','to_id':'n','reason':'长途主站候选'}]}
 async def query(state,options):
  events.append('query')
  assert options[1]['terminals'][1]['id']=='n'
  return {'status':'queried','offers':[{'id':'real-fixture','mode':'rail','service_number':'D3210','from_name':'莆田','to_name':'深圳北','date':s['profile']['date'],'departure_time':'13:00','arrival_time':'17:00','duration_minutes':240,'price':280,'source':'12306-mcp 测试响应','availability':'available'}]}
 async def route(*args):return {'duration_s':600,'distance_m':4000,'points':[],'source':'测试地图'}
 async def airports(*args):return []
 monkeypatch.setattr(planner,'ask',ask);monkeypatch.setattr(journeys,'search_places',search);monkeypatch.setattr(journeys,'get_route',route);monkeypatch.setattr(tickets,'query_trip',query);monkeypatch.setattr(terminals,'nearby_airports',airports)
 result=asyncio.run(journeys.compare(s,'a','b'))
 assert events==['model','query']
 assert result['options'][0]['selected_service']['service_number']=='D3210'
 assert result['options'][0]['route']['duration_minutes']==240
 assert result['route_planning']['model_used']

def test_rail_no_result_is_reported_instead_of_silent_estimate(monkeypatch):
 s,*_=sample();monkeypatch.setattr(tickets,'rail_enabled',lambda:True);monkeypatch.setattr(tickets,'flight_enabled',lambda:False)
 async def empty(*args):return []
 monkeypatch.setattr(tickets,'train_services',empty)
 r=asyncio.run(tickets.query_trip(s,[{'mode':'rail','available':True,'terminals':[{'name':'莆田站'},{'name':'福田站'}]}]))
 assert '12306-mcp' in r['message'] and '福田站' in r['message'] and '未返回' in r['message']

def test_flight_query_budget_is_limited_to_two_planned_pairs(monkeypatch):
 s,*_=sample();monkeypatch.setattr(tickets,'rail_enabled',lambda:False);monkeypatch.setattr(tickets,'flight_enabled',lambda:True);calls=[]
 async def flights(a,b,date):
  calls.append(b)
  return [{'id':'flight-fixture','mode':'flight'}] if b=='XMN' else []
 monkeypatch.setattr(tickets,'flight_services',flights)
 options=[{'mode':'flight','available':True,'terminals':[{'iata':'SZX'},{'iata':iata}]} for iata in ('JJN','FOC','CAN','XMN','WUH','HGH')]
 result=asyncio.run(tickets.query_trip(s,options))
 assert calls==['JJN','FOC'] and not result['offers']
 assert result['query_counts']['flight']==2

def test_domestic_model_pool_does_not_default_to_cross_border_airport(monkeypatch):
 s,a,b,*_=sample()
 base=demo_places()[0]
 j={**base,'id':'jjn','name':'泉州晋江国际机场','city':'泉州','location':[118.59,24.79],'category':'飞机场','type_code':'150100','iata':'JJN'}
 x={**j,'id':'szx','name':'深圳宝安国际机场','city':'深圳','location':[113.81,22.63],'iata':'SZX'}
 h={**j,'id':'hkg','name':'香港国际机场','city':'香港','location':[113.91,22.30],'iata':'HKG'}
 async def search(query,city,*args):return [j] if city=='莆田' else [x,h]
 async def nearby(*args):return [h]
 async def no_model(*args):return None
 monkeypatch.setattr(terminals,'nearby_airports',nearby);monkeypatch.setattr(planner,'ask',no_model)
 result=asyncio.run(planner.prepare(s,a,b,['flight'],searcher=search))
 assert all(t.get('iata')!='HKG' for side in result['pools']['flight'].values() for t in side)

def test_today_departed_train_is_not_offered_as_applicable(monkeypatch):
 from datetime import datetime,timezone,timedelta
 s,a,b,p,f,n,search=sample();s['profile']['date']='2026-12-02';b['province']='福建'
 monkeypatch.setattr(tickets,'now',lambda:datetime(2026,12,2,13,0,tzinfo=timezone(timedelta(hours=8))))
 async def route(*args):return {'duration_s':600,'distance_m':4000,'points':[],'source':'测试地图'}
 async def query(*args):
  return {'status':'queried','offers':[{'id':hour,'mode':'rail','service_number':'D'+hour,'from_name':'莆田','to_name':'深圳北','date':'2026-12-02','departure_time':hour+':00','arrival_time':'19:00','duration_minutes':240,'price':280,'source':'12306测试','availability':'available'} for hour in ('12','15')]}
 monkeypatch.setattr(journeys,'search_places',search);monkeypatch.setattr(journeys,'get_route',route);monkeypatch.setattr(tickets,'query_trip',query)
 result=asyncio.run(journeys.compare(s,'a','b'))
 chosen=[o['selected_service']['service_number'] for o in result['options'] if o.get('selected_service')]
 assert chosen==['D15']


def test_city_cleanup_migrates_legacy_request_and_memory():
 from backend.app.transport_geography import city_name
 from backend.app.cities import city_roles
 assert city_name('深圳的出行方案')=='深圳'
 assert city_name('深圳市交通安排')=='深圳'
 assert city_roles('从莆田到深圳的出行方案')=={'origin_city':'莆田','city':'深圳'}
 s,*_=sample()
 s['profile']['city']='深圳的出行方案'
 s['transport_request']={'origin_city':'莆田','destination_city':'深圳的出行方案'}
 s['arrival_options']={'options':['outdated']};s['current_memory']='outdated'
 normalize(s)
 assert s['profile']['city']=='深圳' and s['transport_request']['destination_city']=='深圳'
 assert 'arrival_options' not in s and s['current_memory']!='outdated'


def test_geocoder_rejects_another_city(monkeypatch):
 import pytest
 from backend.app.cities import locate_city,amap
 async def wrong(*args):return {'geocodes':[{'city':'北京市','province':'北京市','location':'116.4,39.9'}]}
 monkeypatch.setattr(amap,'request',wrong)
 with pytest.raises(ValueError,match='定位结果'):asyncio.run(locate_city('深圳的出行方案'))


def test_model_cannot_select_faraway_station_or_airport(monkeypatch):
 s,a,b,p,f,n,search=sample();planner._cache.clear()
 bad={**n,'id':'gz','name':'广州南站','city':'广州','location':[113.27,23.13]}
 pek={**bad,'id':'pek','name':'北京首都国际机场','city':'北京','category':'飞机场','type_code':'150100','location':[116.6,40.08],'iata':'PEK'}
 async def contaminated(query,city,*args):
  if query=='机场':return [pek]
  return [p] if city=='莆田' else [bad,f,n]
 async def nearby(*args):return [pek]
 async def model(*args):return {'summary':'先去广州再飞北京','rail_pairs':[{'from_id':'p','to_id':'gz'}],'flight_pairs':[{'from_id':'pek','to_id':'pek'}]}
 monkeypatch.setattr(terminals,'nearby_airports',nearby);monkeypatch.setattr(planner,'ask',model)
 r=asyncio.run(planner.prepare(s,a,b,['rail','flight'],searcher=contaminated))
 assert all(y['id']!='gz' for x,y in r['pairs']['rail'])
 assert not r['pairs']['flight']
 assert '广州' not in r['summary'] and '北京' not in r['summary']


def test_shortlist_limits_five_collapses_flight_access_and_rejects_detours():
 s,*_=sample()
 def option(mode,index,total,verified=True,**extra):
  return {'mode':mode,'available':True,'label':index,'route':{'duration_minutes':total},'total_duration_range':[total,total],'preference_score':0,**({'selected_service':{'id':index,'service_number':index,'price':100}} if verified else {}),**extra}
 options=[option('rail','D1',300),option('rail','D2',320),option('rail','D3',340),option('flight','F1',280),option('flight','F1',310),option('flight','F2',330),option('flight','BEIJING-DETOUR',1900),option('flight','unverified',150,False),option('flight','pending',160,True,connection_pending=True),option('driving','road',450,False)]
 planning={};r=asyncio.run(planner.rank(s,planning,options))
 assert len(r)==5
 assert {o['label'] for o in r}=={'D1','D2','F1','F2','road'}
 assert planning['discarded_count']==5


def test_ticket_queries_run_concurrently_and_respect_budget(monkeypatch):
 s,*_=sample();monkeypatch.setattr(tickets,'rail_enabled',lambda:True);monkeypatch.setattr(tickets,'flight_enabled',lambda:True)
 started=[]
 async def run():
  ready=asyncio.Event()
  async def query(a,b,date):
   started.append((a,b))
   if len(started)==5:ready.set()
   await asyncio.wait_for(ready.wait(),1)
   return []
  monkeypatch.setattr(tickets,'train_services',query);monkeypatch.setattr(tickets,'flight_services',query)
  options=[{'mode':mode,'available':True,'terminals':[{'name':'莆田站','iata':'JJN'},{'name':str(i)+'站','iata':str(i)}]} for mode in ('rail','flight') for i in range(5)]
  return await tickets.query_trip(s,options)
 r=asyncio.run(run())
 assert len(started)==7 and r['query_counts']=={'rail':5,'flight':2}
 assert not any('超时' in x for x in r['notes'])


def test_agent_station_choice_is_not_replaced_with_city_name_station(monkeypatch):
 s,a,b,p,f,n,search=sample();planner._cache.clear()
 outer={**p,'id':'outer','name':'仙游站','location':[119.2,25]}
 async def candidates(query,city,*args):return [outer,p] if city=='莆田' else [f,n]
 async def model(*args):return {'rail_pairs':[{'from_id':'outer','to_id':'n'},{'from_id':'p','to_id':'f'}]}
 monkeypatch.setattr(planner,'ask',model)
 r=asyncio.run(planner.prepare(s,a,b,['rail'],searcher=candidates))
 assert [(x['id'],y['id']) for x,y in r['pairs']['rail'][:2]]==[('outer','n'),('p','f')]
 assert {x['id'] for x,y in planner.query_pairs(r['pairs']['rail'])}=={'outer','p'}


def test_same_city_airports_still_include_both_ground_connections(monkeypatch):
 from backend.app import airport_connections as c
 s,a,b,*_=sample();x={**a,'id':'airport-a','name':'出发机场'};y={**b,'id':'airport-b','name':'到达机场'}
 async def road(origin,destination,state):return {'from_id':origin['id'],'to_id':destination['id'],'mode':'driving','route':{'duration_minutes':30}}
 monkeypatch.setattr(c,'road',road)
 option={'mode':'flight','available':True,'terminals':[x,y],'label':'verified','notes':[],'wait_minutes':120,'pending':False,'route':{'duration_minutes':100},'selected_service':{'departure_time':'12:00'}}
 r=asyncio.run(c.expand_airport_connections(s,a,b,[option]))
 assert len(r)==1 and r[0]['connection_plan']
 assert r[0]['total_duration_range'][0]>100+120+30+30
 assert not r[0]['connection_pending']
