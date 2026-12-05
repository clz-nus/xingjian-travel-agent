import asyncio,json,subprocess
from datetime import timedelta
from types import SimpleNamespace
import pytest
from backend.app import flyai,config,ticket_services as tickets

def sample(day):
 return {'status':0,'data':{'itemList':[{'adultPrice':'¥400.0','journeys':[{'segments':[{'depStationCode':'SZX','arrStationCode':'PVG','depStationName':'深圳宝安国际机场','arrStationName':'浦东国际机场','depDateTime':day+' 21:00:00','arrDateTime':day+' 23:20:00','marketingTransportNo':'CA1883','marketingTransportName':'国航'}]}],'jumpUrl':'https://www.fliggy.com/detail/test'}]},'systemMessage':'飞猪数据仅供参考'}

def test_flyai_normalizes_official_cli_shape_and_keeps_link():
 day=(tickets.now().date()+timedelta(days=1)).isoformat();offers=flyai.normalize(sample(day),'SZX','PVG',day)
 assert len(offers)==1 and offers[0]['service_number']=='CA1883'
 assert offers[0]['duration_minutes']==140 and offers[0]['price']==400
 assert offers[0]['source']=='飞猪 FlyAI' and offers[0]['raw_from']=='SZX' and offers[0]['raw_to']=='PVG'
 assert offers[0]['booking_url'].startswith('https://www.fliggy.com/')

def test_flyai_unknown_price_and_other_airports_are_not_invented():
 day=(tickets.now().date()+timedelta(days=1)).isoformat();data=sample(day);data['data']['itemList'][0].pop('adultPrice')
 assert flyai.normalize(data,'SZX','PVG',day)[0]['price'] is None
 assert not flyai.normalize(data,'SZX','SHA',day)
 assert not flyai.normalize(data,'SZX','PVG',(tickets.now().date()+timedelta(days=2)).isoformat())
 data['data']['itemList'][0]['journeys'][0]['segments']*=2
 assert not flyai.normalize(data,'SZX','PVG',day)
 assert flyai.safe_url('javascript:alert(1)')==''
 assert flyai.safe_url('https://untrusted.invalid/book')==''

def test_flyai_missing_list_is_clear_error():
 with pytest.raises(tickets.TicketError):flyai.normalize({'status':0,'data':'summary'},'SZX','PVG','2026-12-03')

def prepare(monkeypatch,tmp_path):
 monkeypatch.setattr(flyai,'ROOT',tmp_path);cli=tmp_path/'cli.cjs';cli.write_text('fixture');monkeypatch.setattr(flyai,'CLI',cli)
 monkeypatch.setattr(flyai,'enabled',lambda:True);monkeypatch.setattr(flyai,'setting',lambda k,d='':'secret-for-test' if k=='FLYAI_API_KEY' else d);monkeypatch.setattr(flyai.shutil,'which',lambda n:'node')

def test_cli_receives_key_in_temporary_profile_not_arguments(monkeypatch,tmp_path):
 prepare(monkeypatch,tmp_path)
 def run(args,**kw):
  assert 'secret-for-test' not in repr(args) and 'secret-for-test' not in repr(kw['env'])
  from pathlib import Path
  cfg=Path(kw['env']['HOME'])/'.flyai/config.json'
  assert json.loads(cfg.read_text())['FLYAI_API_KEY']=='secret-for-test'
  assert args[2]=='search-flight' and '--journey-type' in args
  return SimpleNamespace(returncode=0,stdout=json.dumps({'status':0,'data':{'itemList':[]}}),stderr='')
 monkeypatch.setattr(flyai.subprocess,'run',run)
 flyai.invoke('SZX','PVG','2026-12-03')
 assert not list((tmp_path/'data').glob('flyai-*/.flyai/config.json'))

def test_cli_auth_error_does_not_expose_key(monkeypatch,tmp_path):
 prepare(monkeypatch,tmp_path)
 monkeypatch.setattr(flyai.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=1,stdout='',stderr='HTTP 401 secret-for-test'))
 with pytest.raises(tickets.TicketError) as error:flyai.invoke('SZX','PVG','2026-12-03')
 assert 'secret-for-test' not in str(error.value)

def test_flyai_setting_saves_secret_locally_only_and_test_endpoint(client,monkeypatch,tmp_path):
 monkeypatch.setattr(config,'ROOT',tmp_path);monkeypatch.setattr(config,'FILE',{})
 r=client.post('/api/v1/account',json={'profile':{},'settings':{},'keys':{'FLYAI_API_KEY':'flyai-local-test-secret'},'flyai':{'enabled':True}})
 assert r.status_code==200,r.text
 assert r.json()['configuration']['configured']['FLYAI_API_KEY'] and 'flyai-local-test-secret' not in r.text
 assert 'flyai-local-test-secret' in (tmp_path/'.env.local').read_text()
 r=client.post('/api/v1/account',json={'profile':{},'settings':{},'keys':{'FLYAI_API_KEY':''},'flyai':{'enabled':True}})
 assert 'flyai-local-test-secret' in (tmp_path/'.env.local').read_text()
 async def flights(*args):return [{'id':'test'}]
 monkeypatch.setattr(flyai,'flight_services',flights)
 r=client.post('/api/v1/flight-provider/test',json={'origin':'SZX','destination':'PVG','date':'2026-12-03'})
 assert r.status_code==200 and r.json()['count']==1 and 'flyai-local-test-secret' not in r.text

def test_flyai_selection_dispatch_does_not_call_variflight(monkeypatch):
 monkeypatch.setattr(flyai,'selected',lambda:True)
 async def flights(*args):return [{'source':'flyai'}]
 async def forbidden(*args):pytest.fail('must not query original provider')
 monkeypatch.setattr(flyai,'flight_services',flights);monkeypatch.setattr(tickets,'call_tool',forbidden)
 assert asyncio.run(tickets.flight_services('SZX','PVG','2026-12-03'))==[{'source':'flyai'}]

def test_flyai_no_inventory_is_empty_result_not_auth_failure(monkeypatch,tmp_path):
 prepare(monkeypatch,tmp_path)
 payload={'status':1,'data':None,'message':'机票在本次查询范围内暂无票源（可能与日期、筛选条件或直飞限制有关）'}
 monkeypatch.setattr(flyai.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=0,stdout=json.dumps(payload),stderr=''))
 result=flyai.invoke('SZX','JJN','2026-12-03')
 assert flyai.normalize(result,'SZX','JJN','2026-12-03')==[]

def test_empty_flight_inventory_is_explicit_in_trip_query(monkeypatch):
 monkeypatch.setattr(flyai,'selected',lambda:True)
 monkeypatch.setattr(tickets,'rail_enabled',lambda:False);monkeypatch.setattr(tickets,'flight_enabled',lambda:True)
 async def empty(*args):return []
 monkeypatch.setattr(tickets,'flight_services',empty)
 day=(tickets.now().date()+timedelta(days=1)).isoformat()
 state={'profile':{'date':day,'origin_city':'深圳','city':'泉州'}}
 options=[{'mode':'flight','available':True,'terminals':[{'iata':'SZX'},{'iata':'JJN'}]}]
 result=asyncio.run(tickets.query_trip(state,options))
 assert '未返回匹配直飞票源' in result['message'] and 'SZX → JJN' in result['message']
 assert result['offers']==[] and result['status']=='unavailable'
