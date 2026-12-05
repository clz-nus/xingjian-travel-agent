import asyncio,copy,io,sqlite3
from datetime import datetime,timezone,timedelta
import pytest
from backend.app import main,workspace,journeys
from backend.app.providers import demo_places
from backend.app.state import normalize,replace_candidates,revise_trip
from backend.app.rich_exports import pdf_document,text_document
from backend.app.personalization import personalize,queries

def base():
 return normalize({'id':'node-test','revision':0,'mode':'demo','profile':{'city':'杭州','date':'','start_time':'09:00','end_time':'22:00','transport':'walking'},'places':[],'stop_ids':[],'messages':[],'plan':None})

def prepare(client):
 s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
 s=client.get(path+'/places',params={'q':'景点'}).json()['state']
 s=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':['demo:westlake','demo:museum']}).json()
 return s,path

def test_free_node_shifts_time_without_extra_travel_or_load(client):
 s,path=prepare(client);before=s['plan']['days'][0];old=before['stops'][1]['arrival'];load=before['assessment']['active_minutes']
 res=client.post(path+'/free-node',json={'expected_revision':s['revision'],'content':'','minutes':40,'day':1,'position':'after','after_id':'demo:westlake'})
 assert res.status_code==200,res.text
 s=res.json();pid=s['stop_ids'][1];d=s['plan']['days'][0]
 assert s['place_archive'][pid]['name']=='休息' and s['place_archive'][pid]['virtual']
 assert d['stops'][1]['minutes']==40 and d['stops'][1]['counts_toward_load'] is False
 assert d['assessment']['active_minutes']==load
 fmt=lambda t:sum(int(v)*n for v,n in zip(t.split(':'),(60,1)))
 assert fmt(d['stops'][2]['arrival'])-fmt(old)==40
 assert d['legs'][0]['duration_minutes']==0 and d['legs'][0]['buffer_minutes']==0
 assert client.post(path+'/free-node',json={'expected_revision':s['revision']-1,'content':'重复','minutes':10,'day':1,'position':'start'}).status_code==409
 updated=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':s['profile'],'stop_ids':s['stop_ids'],'stop_settings':{pid:{'minutes':15,'note':'等朋友'}}}).json()
 assert updated['place_archive'][pid]['name']=='等朋友'
 assert updated['current_memory']['stops'][1]['name']=='等朋友'

def test_free_node_empty_day_and_invalid_anchor(client):
 s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
 s=client.post(path+'/free-node',json={'expected_revision':0,'minutes':20,'position':'start'}).json()
 assert s['plan']['stops'][0]['minutes']==20
 assert client.post(path+'/free-node',json={'expected_revision':s['revision'],'minutes':20,'position':'after','after_id':'missing'}).status_code==422

@pytest.mark.parametrize('kind',['hotel','origin','end'])
def test_base_nodes_zero_minutes_and_no_load(kind):
 s=base();p=demo_places()[:2];replace_candidates(s,p,'景点','杭州')
 asyncio.run(revise_trip(s,s['profile'],[x['id'] for x in p],{p[0]['id']:{'kind':kind,'minutes':0}}))
 assert s['plan']['stops'][0]['minutes']==0
 assert s['plan']['stops'][0]['counts_toward_load'] is False
 assert s['plan']['days'][0]['assessment']['visit_count']==1

def test_move_suggestion_avoids_meals_and_accounts_for_detour():
 s=base();p=demo_places()[:4]
 for i,x in enumerate(p):x.update(id=str(i),category='公园',name='近处公园' if i!=1 else '远处公园',location=[120.15+(1 if i==1 else i*.001),30.25])
 p[-1]['category']='餐饮';replace_candidates(s,p,'景点','杭州')
 asyncio.run(revise_trip(s,s['profile'],[x['id'] for x in p],{x['id']:{'minutes':200,'kind':'lunch' if i==3 else 'visit'} for i,x in enumerate(p)}))
 suggestion=s['plan']['days'][0]['assessment']['suggestion']
 assert suggestion['move_ids']==['1'] and '绕行' in suggestion['text']
 assert '3' not in suggestion['move_ids']

def test_exports_text_pdf_and_no_secrets(client):
 import fitz
 s,path=prepare(client)
 for fmt,mime in [('text','text/plain'),('pdf','application/pdf')]:
  res=client.get(path+'/export',params={'format':fmt,'revision':s['revision']})
  assert res.status_code==200 and mime in res.headers['content-type']
  assert 'OPENAI_API_KEY' not in res.text if fmt=='text' else res.content.startswith(b'%PDF')
  if fmt=='pdf':
   doc=fitz.open(stream=res.content,filetype='pdf');text=''.join(p.get_text() for p in doc)
   assert '杭州' in text and '西湖' in text
  else:assert '杭州' in res.text and '# ' not in res.text
 assert client.get(path+'/export',params={'format':'pdf','revision':s['revision']-1}).status_code==409

def test_account_keys_never_returned_and_env_is_isolated(client,monkeypatch,tmp_path):
 monkeypatch.setattr(workspace.config,'ROOT',tmp_path)
 body={'profile':{'name':'小旅','home_city':'深圳','interests':'博物馆,自然','dietary':'素食'},'settings':{'remember_chat':True,'chat_retention_days':30,'trip_retention_days':90},'model':'gpt-4.1-mini','keys':{'OPENAI_API_KEY':'test-secret-should-stay-local'}}
 res=client.post('/api/v1/account',json=body)
 assert res.status_code==200 and 'test-secret' not in res.text
 assert (tmp_path/'.env.local').exists()
 assert client.get('/api/v1/account').json()['profile']['name']=='小旅'
 new=client.post('/api/v1/conversations',json={'mode':'demo'}).json()
 assert new['trip_brief']['dietary']=='素食' and new['profile']['origin_city']=='深圳' and new['profile']['city']==''
 assert client.post('/api/v1/account',json={**body,'keys':{'BAD_KEY':'x'}}).status_code==422
 assert client.post('/api/v1/account',json=body,headers={'Origin':'https://evil.example'}).status_code==403

def test_archive_reference_preserves_current_and_footprints_idempotent(client):
 s,path=prepare(client)
 # Province comes from a verified provider field; this test supplies that field.
 st=main.store.get(s['id']);st['place_archive']['demo:westlake']['province']='浙江省';main.store.save(st,s['revision']);s=client.get(path).json()
 a=client.post(path+'/archive',json={'expected_revision':s['revision']}).json()
 ref=client.post(path+'/reference',json={'expected_revision':s['revision'],'archive_id':a['id']}).json()
 assert ref['stop_ids']==s['stop_ids'] and ref['profile']==s['profile']
 assert ref['archive_references'][0]['stops'][0]['name']==s['place_archive']['demo:westlake']['name']
 for _ in range(2):res=client.post('/api/v1/footprints',json={'archive_id':a['id'],'date':'2026-01-01'})
 assert res.status_code==200 and len(res.json()['footprints'])==1
 assert client.post('/api/v1/footprints',json={'archive_id':a['id'],'date':'2099-01-01'}).status_code==422

def test_retention_deletes_due_chat_and_versions_but_preserves_favorites(client):
 s,path=prepare(client);st=main.store.get(s['id']);st['messages']=[{'role':'user','text':'old'}];st=main.store.save(st,st['revision']);a=main.store.archive(st)
 st['updated_at']=(datetime.now(timezone.utc)-timedelta(days=60)).isoformat()
 with sqlite3.connect(main.store.path) as db:db.execute('UPDATE sessions SET body=? WHERE id=?',(__import__('json').dumps(st),st['id']))
 account=workspace.account();account['settings']['chat_retention_days']=30;workspace.save_account(account);workspace.maintain()
 assert not main.store.get(st['id'])['messages']
 assert main.store.archived(a['id'])['state']['stop_ids']==st['stop_ids']
 with sqlite3.connect(main.store.path) as db:assert db.execute('SELECT COUNT(*) FROM versions WHERE session_id=?',(st['id'],)).fetchone()[0]==0

def test_city_province_options_and_rail_auto_terminals(monkeypatch):
 s=base();p=demo_places()[:2];p[0].update(city='深圳',province='广东省',location=[114,22]);p[1].update(city='广州',province='广东省',location=[113,23]);replace_candidates(s,p,'景点','深圳');s['trip_brief']['days']=2
 asyncio.run(revise_trip(s,s['profile'],[x['id'] for x in p]))
 async def stations(query,city,mode,near=None,radius=1500):
  loc=[114.01,22.01] if city=='深圳' else [113.01,23.01]
  return [{**p[0],'id':city+'-station','city':city,'name':city+'高铁站','category':'交通设施;火车站','location':loc}]
 monkeypatch.setattr(journeys,'search_places',stations)
 choices=asyncio.run(journeys.compare(s,p[0]['id'],p[1]['id']))
 assert choices['scope']=='intercity' and {o['mode'] for o in choices['options']}=={'driving','rail'}
 rail=next(o for o in choices['options'] if o['mode']=='rail');assert rail['pending'] and rail['official_url'].startswith('https://kyfw.12306.cn/')
 asyncio.run(journeys.apply_journey(s,{'from_id':p[0]['id'],'to_id':p[1]['id'],'option_id':rail['option_id']}))
 assert len(s['stop_ids'])==4 and [s['stop_settings'][pid]['kind'] for pid in s['stop_ids'][1:3]]==['station','station']
 assert s['plan']['stops'][1]['minutes']==45 and s['plan']['stops'][2]['transport_pending']
 assert s['plan']['legs'][1]['mode']=='rail'
 # A changed revision invalidates a cached choice.
 s['revision']+=1
 with pytest.raises(ValueError,match='变化'):asyncio.run(journeys.apply_journey(s,{'from_id':p[0]['id'],'to_id':p[1]['id'],'option_id':rail['option_id']}))
 assert journeys.scope({'city':'深圳','province':'广东省'},{'city':'杭州','province':'浙江省'})=='province'

def test_preferences_affect_queries_ranking_and_exclusions():
 brief={'dietary':'清真','interests':['博物馆'],'avoid':'酒吧','children':0,'pets':0,'accessibility':False,'budget_per_person':100}
 assert queries(brief)==('清真餐厅','博物馆')
 ranked=personalize([{'name':'酒店酒吧','category':'饮品'},{'name':'自然博物馆','category':'博物馆'},{'name':'普通地点','category':'景点'}],brief)
 assert [p['name'] for p in ranked]==['自然博物馆','普通地点']
 assert ranked[0]['recommendation_reasons']

def test_cross_province_flight_inserts_waiting_and_preserves_existing_airport(monkeypatch):
 s=base();a,b=demo_places()[:2];a.update(id='origin-airport',name='深圳宝安机场',city='深圳',province='广东省',category='飞机场',location=[113.81,22.63]);b.update(id='destination',name='西湖',city='杭州',province='浙江省',location=[120.15,30.25]);replace_candidates(s,[a,b],'景点','深圳')
 asyncio.run(revise_trip(s,s['profile'],[a['id'],b['id']],{a['id']:{'kind':'airport','minutes':135,'source':'用户设置'}}))
 async def terminal_search(query,city,mode,near=None,radius=1500):
  return [{**b,'id':city+query,'name':city+query,'category':'飞机场' if query=='机场' else '火车站','location':[120.4,30.2] if city=='杭州' else [114,22.6]}]
 monkeypatch.setattr(journeys,'search_places',terminal_search)
 options=asyncio.run(journeys.compare(s,a['id'],b['id']))
 assert {o['mode'] for o in options['options']}=={'driving','rail','flight'}
 flight=next(o for o in options['options'] if o['mode']=='flight')
 asyncio.run(journeys.apply_journey(s,{'from_id':a['id'],'to_id':b['id'],'option_id':flight['option_id']}))
 assert len(s['stop_ids'])==3 and s['stop_ids'].count(a['id'])==1
 assert s['stop_settings'][a['id']]['minutes']==135
 assert s['stop_settings'][s['stop_ids'][1]]['kind']=='airport'
 assert s['plan']['legs'][0]['mode']=='flight' and s['plan']['stops'][1]['transport_pending']
 assert s['plan']['days'][0]['assessment']['visit_count']==1

def test_chat_free_node_and_new_export_formats():
 from backend.app.agent import rule_decision,execute
 s=base();replace_candidates(s,demo_places(),'景点','杭州')
 asyncio.run(revise_trip(s,s['profile'],['demo:westlake','demo:museum']))
 text='在西湖湖滨之后安排休息30分钟'
 d=rule_decision({'session':s,'text':text,'refs':[]})
 assert d.free_nodes and d.free_nodes[0].minutes==30
 asyncio.run(execute({'session':s,'decision':d,'text':text,'refs':[]}))
 assert s['place_archive'][s['stop_ids'][1]]['name']=='休息'
 for text,fmt in [('导出PDF','pdf'),('导出纯文本','text'),('导出JSON','json')]:assert rule_decision({'session':s,'text':text,'refs':[]}).export_format==fmt
 assert rule_decision({'session':s,'text':'收藏当前行程','refs':[]}).intent=='archive'
 before=s['stop_settings'][s['stop_ids'][1]]['minutes'];asyncio.run(revise_trip(s,s['profile'],s['stop_ids'],brief_patch={'days':2,'seniors':1}))
 assert s['stop_settings'][s['stop_ids'][1]]['minutes']==before

def test_compound_free_node_keeps_people_dietary_and_meal_requests():
 from backend.app.agent import rule_decision
 s=base();replace_candidates(s,demo_places(),'景点','杭州');asyncio.run(revise_trip(s,s['profile'],['demo:westlake','demo:museum']))
 d=rule_decision({'session':s,'refs':[],'text':'在西湖湖滨后安排休息35分钟；2位成人和1位老人，饮食清淡；再找午餐'})
 assert d.free_nodes[0].minutes==35 and d.brief_patch['adults']==2 and d.brief_patch['seniors']==1
 assert d.brief_patch['dietary']=='清淡' and len(d.meal_requests)==1
 assert not any(u.place_id=='demo:westlake' and u.minutes==35 for u in d.stop_updates)

def test_mini_model_legacy_free_node_output_cannot_create_unknown_poi():
 from backend.app.agent import rule_decision,interpret_model,execute
 s=base();replace_candidates(s,demo_places(),'景点','杭州');asyncio.run(revise_trip(s,s['profile'],['demo:westlake','demo:museum']))
 text='在西湖湖滨之后加入一个自由节点，内容是给老人休息，安排35分钟；2位成人和1位老人，饮食清淡，经济舒适'
 fallback=rule_decision({'session':s,'text':text,'refs':[]})
 raw={'intent':'plan','stop_updates':[{'place_id':'free_rest_1','minutes':35,'day':1,'after_id':'demo:westlake','note':'休息'}],'profile_patch':{'adults':2,'seniors':1,'dietary':'清淡','budget_per_person':'经济舒适'}}
 d=interpret_model(__import__('json').dumps(raw),s,fallback)
 assert d.free_nodes and not d.stop_updates and 'budget_per_person' not in d.brief_patch
 d.brief_patch.update(fallback.brief_patch)
 asyncio.run(execute({'session':s,'decision':d,'text':text,'refs':[]}))
 assert s['stop_ids'][1].startswith('custom:') and s['stop_settings'][s['stop_ids'][1]]['minutes']==35
 assert s['trip_brief']['adults']==2 and s['trip_brief']['seniors']==1
