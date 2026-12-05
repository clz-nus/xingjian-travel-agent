import asyncio,copy
from datetime import timedelta
import pytest
from backend.app import rail_mcp as rail,ticket_services as tickets
from tests.test_airport_connections import fixture,setup
from backend.app import airport_connections as access

def row(**patch):
 return {'train_no':'internal-id','start_train_code':'D3333','start_date':(tickets.now().date()+timedelta(days=1)).isoformat(),'from_station':'莆田','to_station':'深圳北','start_time':'09:30','arrive_time':'14:10','lishi':'04:40','prices':[{'seat_name':'二等座','num':'有','price':280},{'seat_name':'一等座','num':'无','price':400}],**patch}

def test_mcp_rail_row_normalizes_passenger_number_duration_and_available_fare():
 r=row();p=rail.normalize([r,r],r['start_date'])[0]
 assert p['service_number']=='D3333' and p['duration_minutes']==280 and p['price']==280
 assert p['source'].startswith('12306-mcp') and p['availability']=='available'
 assert p['seat_options'][0]['remaining']=='有'

def test_mcp_unknown_price_is_not_replaced_by_sold_out_fare():
 r=row(prices=[{'seat_name':'二等座','num':'有','price':None},{'seat_name':'一等座','num':'无','price':400}])
 p=rail.normalize([r],r['start_date'])[0];assert p['price'] is None and p['availability']=='available'

def test_mcp_sold_out_and_overnight_duration():
 r=row(start_time='22:00',arrive_time='02:10',lishi='28:10',prices=[{'seat_name':'二等座','num':'候补','price':100}])
 p=rail.normalize([r],r['start_date'])[0]
 assert p['duration_minutes']==1690 and p['availability']=='sold_out' and p['price'] is None

def test_rail_queries_without_flight_key_and_caches(monkeypatch):
 rail._cache.clear();calls=[];r=row()
 monkeypatch.setattr(rail,'enabled',lambda:True)
 monkeypatch.setattr(rail,'invoke',lambda payload:calls.append(payload) or {'rows':[r]})
 async def run():
  x=await rail.train_services('莆田站','深圳北站',r['start_date']);x.clear()
  return await rail.train_services('莆田站','深圳北站',r['start_date'])
 assert asyncio.run(run()) and len(calls)==1
 assert calls[0]['origin']=='莆田' and calls[0]['destination']=='深圳北'
 rail._cache.clear()

def test_trip_queries_actual_rail_stations_without_variflight(monkeypatch):
 calls=[];r=row()
 monkeypatch.setattr(tickets,'rail_enabled',lambda:True);monkeypatch.setattr(tickets,'enabled',lambda:False)
 async def trains(a,b,date):calls.append((a,b,date));return rail.normalize([r],date)
 async def flights(*args):raise AssertionError('flight API must remain off')
 monkeypatch.setattr(tickets,'train_services',trains);monkeypatch.setattr(tickets,'flight_services',flights)
 s={'profile':{'date':r['start_date'],'city':'深圳','origin_city':'莆田','start_time':'00:00'}}
 option={'mode':'rail','available':True,'terminals':[{'name':'莆田站'},{'name':'深圳北站'}]}
 result=asyncio.run(tickets.query_trip(s,[option,copy.deepcopy(option)]))
 assert result['status']=='queried' and len(result['offers'])==1 and calls==[('莆田站','深圳北站',r['start_date'])]

def test_airport_rail_uses_same_provider_and_actual_stations_without_flight_key(monkeypatch):
 s,a,b,station,other,o=fixture();setup(monkeypatch,station,other)
 s['profile']['date']=(tickets.now().date()+timedelta(days=1)).isoformat();calls=[]
 monkeypatch.setattr(tickets,'rail_enabled',lambda:True);monkeypatch.setattr(tickets,'enabled',lambda:False)
 async def trains(x,y,date):
  calls.append((x,y,date));return [{'id':'rail','mode':'rail','from_name':'莆田','to_name':'泉州','date':date,'departure_time':'11:00','arrival_time':'11:40','duration_minutes':40,'service_number':'D0001','source':rail.SOURCE,'availability':'available'}]
 monkeypatch.setattr(tickets,'train_services',trains)
 options=asyncio.run(access.expand_airport_connections(s,a,b,[o]))
 combo=next(v for v in options if v['access_mode'].startswith('rail_'))
 assert calls==[('莆田站','泉州站',s['profile']['date'])]
 assert combo['connection_plan']['departure']['edges'][1]['journey']['source'].startswith(rail.SOURCE)

def test_rail_outside_window_never_invokes_node(monkeypatch):
 monkeypatch.setattr(rail,'enabled',lambda:True)
 monkeypatch.setattr(rail,'invoke',lambda p:pytest.fail('must not query'))
 with pytest.raises(tickets.TicketError):asyncio.run(rail.train_services('莆田','深圳北',(tickets.now().date()+timedelta(days=30)).isoformat()))

def test_rail_filters_extra_stations_returned_by_upstream(monkeypatch):
 rail._cache.clear();r=row()
 monkeypatch.setattr(rail,'enabled',lambda:True)
 monkeypatch.setattr(rail,'invoke',lambda p:{'rows':[r,{**r,'from_station':'仙游','start_time':'10:00'}]})
 result=asyncio.run(rail.train_services('莆田站','深圳北站',r['start_date']))
 assert len(result)==1 and result[0]['from_name']=='莆田'
 rail._cache.clear()

def test_invalid_bridge_response_is_not_a_service(monkeypatch):
 from types import SimpleNamespace
 monkeypatch.setattr(rail,'status',lambda:{'installed':True})
 monkeypatch.setattr(rail.shutil,'which',lambda name:'node')
 monkeypatch.setattr(rail.subprocess,'run',lambda *args,**kw:SimpleNamespace(stdout='not json'))
 with pytest.raises(tickets.TicketError):rail.invoke({'date':row()['start_date'],'origin':'莆田','destination':'深圳北'})
