import asyncio,copy
from datetime import timedelta
from backend.app import airport_connections as access,journeys,ticket_services
from backend.app.state import normalize
from backend.app.providers import demo_places


def p(id,name,city,loc):return {**demo_places()[0],'id':id,'name':name,'city':city,'location':loc,'province':'福建' if city!='深圳' else '广东','category':'交通设施;火车站','type_code':'150200'}


def fixture():
 a=p('origin','莆田出发点','莆田',[119.01,25.43]);b=p('end','深圳终点','深圳',[114.05,22.54]);x=p('jjn','泉州晋江国际机场','泉州',[118.59,24.79]);y=p('szx','深圳宝安国际机场','深圳',[113.81,22.63]);x.update(category='飞机场',iata='JJN');y.update(category='飞机场',iata='SZX')
 station=p('putian','莆田站','莆田',[119.07,25.35]);other=p('quanzhou','泉州站','泉州',[118.57,24.97])
 s=normalize({'id':'access-fixture','revision':0,'mode':'live','profile':{'city':'深圳','origin_city':'莆田','date':'','start_time':'09:00','end_time':'22:00','transport':'driving'},'place_archive':{a['id']:a,b['id']:b},'places':[a,b],'stop_ids':['origin','end'],'messages':[],'plan':None})
 s['stop_settings']={'origin':{'day':1,'minutes':0,'kind':'origin'},'end':{'day':1,'minutes':60,'kind':'visit'}}
 option={'mode':'flight','available':True,'label':'飞机 · 晋江 → 深圳','terminals':[x,y],'wait_minutes':120,'pending':True,'duration_range':[70,110],'route':{'duration_minutes':90,'duration_s':5400,'distance_m':500000,'source':'fixture'},'official_url':'https://www.airchina.com.cn','notes':[]}
 return s,a,b,station,other,option


async def route(*args,**kwargs):return {'duration_s':1800,'distance_m':20000,'source':'fixture road','points':[],'mode':args[2] if len(args)>2 else 'driving'}


def setup(monkeypatch,station,other):
 async def search(query,city,mode,*args,**kwargs):return [station] if city=='莆田' else [other]
 monkeypatch.setattr(access,'get_route',route);monkeypatch.setattr(access,'search_places',search);monkeypatch.setattr(ticket_services,'rail_enabled',lambda:False)


def test_neighbour_airport_offers_driving_and_rail_combination(monkeypatch):
 s,a,b,station,other,o=fixture();setup(monkeypatch,station,other)
 out=asyncio.run(access.expand_airport_connections(s,a,b,[o]))
 drive=next(v for v in out if v['access_mode']=='driving+driving')
 assert drive['total_duration_range'][1]-drive['total_duration_range'][0]==40
 assert len(out)==2 and {v['access_mode'] for v in out}=={'driving+driving','rail_driving+driving'}
 rail=next(v for v in out if v['access_mode'].startswith('rail_'))
 assert [v['name'] for v in rail['chain_preview']]==['莆田出发点','莆田站','泉州站','泉州晋江国际机场','深圳宝安国际机场','深圳终点']
 assert rail['total_duration_range'][0]>120+70 and rail['connection_pending']


def test_selected_combination_inserts_station_and_airport_nodes(monkeypatch):
 s,a,b,station,other,o=fixture();setup(monkeypatch,station,other)
 async def revise(state,profile,ids,settings):
  state['stop_ids']=ids;state['stop_settings'].update(settings)
 monkeypatch.setattr(__import__('backend.app.state',fromlist=['revise_trip']),'revise_trip',revise)
 out=asyncio.run(access.expand_airport_connections(s,a,b,[o]));rail=next(v for v in out if v['access_mode'].startswith('rail_'))
 asyncio.run(access.apply_connection(s,rail,'origin','end',1))
 assert s['stop_ids']==['origin','putian','quanzhou','jjn','szx','end']
 assert s['stop_settings']['putian']['minutes']==45 and s['stop_settings']['jjn']['minutes']==120
 assert s['stop_settings']['quanzhou']['transport']=='rail' and s['stop_settings']['szx']['transport']=='flight'
 assert s['stop_settings']['end']['transport']=='driving'


def test_actual_train_arriving_after_flight_does_not_form_feasible_connection(monkeypatch):
 s,a,b,station,other,o=fixture();setup(monkeypatch,station,other);s['profile']['date']=(ticket_services.now().date()+timedelta(days=1)).isoformat()
 monkeypatch.setattr(ticket_services,'rail_enabled',lambda:True)
 async def trains(*args):return [{'id':'rail-live','mode':'rail','from_name':'莆田','to_name':'泉州','date':s['profile']['date'],'departure_time':'13:00','arrival_time':'14:00','duration_minutes':60,'service_number':'D0001','source':'fixture'}]
 monkeypatch.setattr(ticket_services,'train_services',trains)
 o.update(pending=False,selected_service={'id':'flight','date':s['profile']['date'],'departure_time':'14:30','arrival_time':'16:00','service_number':'MF0001','duration_minutes':90,'source':'fixture'})
 out=asyncio.run(access.expand_airport_connections(s,a,b,[o]))
 assert all(not v['access_mode'].startswith('rail_') for v in out)


def test_ground_query_failure_keeps_explicit_pending_state(monkeypatch):
 from backend.app.providers import ProviderError
 s,a,b,station,other,o=fixture()
 async def fail(*args,**kwargs):raise ProviderError('接驳不可用','NO_ROUTE')
 monkeypatch.setattr(access,'get_route',fail);setup_search=lambda *args:None
 async def empty(*args,**kwargs):return []
 monkeypatch.setattr(access,'search_places',empty)
 result=asyncio.run(access.expand_airport_connections(s,a,b,[o]))
 assert result[0]['connection_pending'] and '地面接驳尚未查询成功' in ' '.join(result[0]['notes'])


def test_combination_rebuilds_real_timeline_and_preserves_visit_duration(monkeypatch):
 from backend.app import planning
 s,a,b,station,other,o=fixture();setup(monkeypatch,station,other)
 monkeypatch.setattr(planning,'get_route',route)
 option=next(v for v in asyncio.run(access.expand_airport_connections(s,a,b,[o])) if v['access_mode'].startswith('rail_'))
 asyncio.run(access.apply_connection(s,option,'origin','end',1))
 assert len(s['plan']['stops'])==6 and len(s['plan']['legs'])==5
 assert s['stop_settings']['end']['minutes']==60
 assert [l['mode'] for l in s['plan']['legs']]==['driving','rail','driving','flight','driving']
 assert s['plan']['stops'][-1]['arrival']>s['plan']['stops'][0]['arrival']
 assert all(not stop['counts_toward_load'] for stop in s['plan']['stops'][1:5])


def test_scheduled_wait_until_flight_counts_in_whole_journey(monkeypatch):
 s,a,b,station,other,o=fixture();setup(monkeypatch,station,other)
 o.update(pending=False,selected_service={'id':'flight','date':'2026-12-03','departure_time':'16:00','arrival_time':'17:30','service_number':'MF0001','duration_minutes':90,'source':'fixture'})
 out=asyncio.run(access.expand_airport_connections(s,a,b,[o]));drive=next(v for v in out if v['access_mode']=='driving+driving')
 assert drive['total_duration_range']==[570,570]
