import asyncio,json
from backend.app import agent,cities,main
from backend.app.state import normalize,replace_candidates,revise_trip
from backend.app.providers import demo_places,ProviderError

TEXT='我要从杭州去深圳，在深圳玩三天，3位成人和1位老人，饮食清淡；推荐景点、午餐和晚餐；比较动车和飞机；查询天气，最后导出PDF'

def make():
 return normalize({'id':'multi-test','revision':0,'mode':'demo','profile':{'city':'深圳','origin_city':'','date':'','start_time':'09:00','end_time':'22:00','transport':'walking'},'places':[],'stop_ids':[],'messages':[],'plan':None})

async def weather(state):return {'city':state['profile']['city'],'source':'test','days':[],'message':'日期待填写'}
async def arrival(state):return {'available':True,'origin_city':state['profile']['origin_city'],'destination_city':state['profile']['city'],'options':[{'mode':'rail','label':'动车 / 高铁','available':True,'pending':True,'duration_range':[400,700]},{'mode':'flight','label':'飞机','available':True,'pending':True,'duration_range':[120,170]}]}

def test_new_trip_has_no_destination_default(client):
 s=client.post('/api/v1/conversations',json={'mode':'live'}).json()
 assert s['profile']['city']=='' and s['candidate_ids']==[]
 r=client.get('/api/v1/conversations/'+s['id']+'/places',params={'q':'景点'})
 assert r.status_code==422 and '目的地' in r.json()['detail']


def test_departure_destination_roles_and_multiple_obligations():
 s=make();d=agent.rule_decision({'session':s,'text':TEXT,'refs':[]})
 assert d.profile_patch.origin_city=='杭州' and d.profile_patch.city=='深圳'
 assert d.brief_patch['days']==3 and d.brief_patch['adults']==3 and d.brief_patch['seniors']==1
 assert any(t.intent=='search' and t.city=='深圳' for t in d.tasks)
 assert {m.kind for t in d.tasks for m in t.meal_requests}=={'lunch','dinner'}
 assert any(t.arrival_advice for t in d.tasks) and any(t.refresh_weather for t in d.tasks)
 assert any(t.intent=='export' and t.export_format=='pdf' for t in d.tasks)


def test_compound_execution_uses_destination_and_current_turn_anchor(monkeypatch):
 s=make();s['profile']['date']='2026-12-03';old={**demo_places()[0],'id':'old-hangzhou','city':'杭州'};replace_candidates(s,[old],'景点','杭州');s['profile']['city']='深圳'
 calls=[]
 async def search(query,city,mode,near=None,radius=1500):
  calls.append((query,city,near))
  food='餐' in query
  return [{**demo_places()[3 if food else 0],'id':('food:'+str(near[0])) if food else 'shenzhen-park','city':city,'name':'深圳本轮餐厅' if food else '深圳本轮公园','category':'餐饮' if food else '公园','location':[114.0,22.5] if near is None else [near[0]+.001,near[1]]}]
 monkeypatch.setattr(agent,'search_places',search);monkeypatch.setattr(agent,'trip_weather',weather);monkeypatch.setattr(cities,'arrival_options',arrival)
 d=agent.rule_decision({'session':s,'text':TEXT,'refs':[]});r=asyncio.run(agent.execute({'session':s,'decision':d,'text':TEXT,'refs':[]}))
 assert all(city=='深圳' for _,city,_ in calls)
 assert s['profile']['origin_city']=='杭州' and s['profile']['city']=='深圳'
 assert s['trip_brief']['days']==3 and len(s['meal_suggestions'])==2
 assert all(g['anchor_id']=='shenzhen-park' for g in s['meal_suggestions'])
 assert 'old-hangzhou' not in s['candidate_ids']
 assert '动车' in r['answer'] and '飞机' in r['answer']
 assert r['ui_actions']==[{'type':'export','archive_id':'','format':'pdf','title':''}]
 assert len(s['task_report'])>=5 and all(t['status']=='done' for t in s['task_report'])


def test_one_provider_failure_does_not_discard_other_tasks(monkeypatch):
 s=make()
 async def search(query,city,mode,near=None,radius=1500):return [{**demo_places()[0],'id':'sz-new','city':city,'name':'深圳公园'}]
 async def fail(state):raise ProviderError('城际查询暂不可用','TEMP')
 monkeypatch.setattr(agent,'search_places',search);monkeypatch.setattr(agent,'trip_weather',weather);monkeypatch.setattr(cities,'arrival_options',fail)
 text='从杭州去深圳玩三天，推荐景点、比较高铁和飞机，再导出TXT'
 d=agent.rule_decision({'session':s,'text':text,'refs':[]});r=asyncio.run(agent.execute({'session':s,'decision':d,'text':text,'refs':[]}))
 assert s['profile']['city']=='深圳' and s['trip_brief']['days']==3 and 'sz-new' in s['candidate_ids']
 assert any(t['status']=='needs_retry' for t in s['task_report'])
 assert r['ui_actions'][0]['format']=='text' and '其他已完成' in r['answer']


def test_city_revision_clears_old_candidates_and_preserves_selected(client):
 s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id'];s=client.get(path+'/places',params={'q':'景点','city':'杭州'}).json()['state']
 s=client.post(path+'/selection',json={'expected_revision':s['revision'],'place_id':'demo:westlake','selected':True}).json()
 r=client.post(path+'/revisions',json={'expected_revision':s['revision'],'profile':{**s['profile'],'city':'深圳','origin_city':'杭州'},'stop_ids':[],'brief_patch':{'days':3}})
 assert r.status_code==200
 s=r.json();assert s['candidate_ids']==[] and s['selected_ids']==['demo:westlake'] and s['profile']['city']=='深圳'
 assert client.get(path).json()['profile']['city']=='深圳'


def test_explicit_destination_survives_old_route_nodes():
 s=make();p=demo_places()[0];replace_candidates(s,[p],'景点','杭州');s['stop_ids']=[p['id']];s['profile']['city']='杭州'
 asyncio.run(revise_trip(s,{**s['profile'],'city':'深圳','origin_city':'杭州'},s['stop_ids']))
 assert normalize(s)['profile']['city']=='深圳'


def test_model_task_plan_cannot_override_explicit_destination(monkeypatch):
 s=make();d=agent.Decision(intent='chat',tasks=[agent.DecisionStep(intent='search',city='杭州',query='景点'),agent.DecisionStep(intent='transport',arrival_advice=True)])
 d=agent.orchestrate_decision(d,s,'从杭州去深圳，在深圳玩')
 assert d.profile_patch.city=='深圳' and d.tasks[0].city=='深圳'


def test_city_location_is_provider_backed(client,monkeypatch):
 async def geocode(path,params):return {'geocodes':[{'location':'114.0579,22.5431','province':'广东省','adcode':'440300'}]}
 monkeypatch.setattr(cities.amap,'request',geocode)
 r=client.get('/api/v1/cities/locate',params={'city':'深圳'})
 assert r.status_code==200 and r.json()['location']==[114.0579,22.5431]

def test_full_plan_waits_for_real_search_results_and_splits_days(monkeypatch):
 s=make();s['profile']['city']='杭州'
 async def search(query,city,mode,near=None,radius=1500):return [{**p,'id':'real:'+str(i)} for i,p in enumerate(demo_places()[:3])]
 monkeypatch.setattr(agent,'search_places',search);monkeypatch.setattr(agent,'trip_weather',weather)
 text='帮我规划杭州三天行程，推荐景点，再导出JSON'
 d=agent.rule_decision({'session':s,'text':text,'refs':[]})
 assert any(t.intent=='plan' and t.use_search_results for t in d.tasks)
 result=asyncio.run(agent.execute({'session':s,'decision':d,'text':text,'refs':[]}))
 assert not s['stop_ids'] and {g['day'] for g in s['visit_recommendations']}=={1,2,3}
 assert all(pid.startswith('real:') for g in s['visit_recommendations'] for pid in g['place_ids']) and result['ui_actions'][0]['format']=='json'


def test_unspecified_city_is_not_filled_from_model_default():
 s=make();s['profile']['city']=''
 d=agent.Decision(intent='search',city='杭州',profile_patch=agent.ProfilePatch(city='杭州'))
 d=agent.orchestrate_decision(d,s,'帮我看看适合老人散步的地方')
 assert not d.city and d.profile_patch.city is None

def test_composite_ui_actions_emit_all_attachments_without_extra_session(client,monkeypatch):
 s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
 class Graph:
  async def ainvoke(self,state):
   state['progress']('正在导出当前安排')
   return {'session':state['session'],'answer':'任务已完成','engine':'test','ui_actions':[{'type':'export','format':'pdf'},{'type':'export','format':'text'},{'type':'archive','title':'测试收藏'}]}
 monkeypatch.setattr(main,'graph',Graph())
 task=client.post(path+'/turns',json={'expected_revision':s['revision'],'text':'导出PDF和TXT，并收藏','client_request_id':'multi-export','references':[]}).json()
 events=client.get('/api/v1/turns/'+task['turn_id']+'/events').text
 assert 'turn.completed' in events and 'task.progress' in events
 saved=client.get(path).json();attachments=saved['messages'][-1]['attachments']
 assert len(attachments)==2 and 'format=pdf' in attachments[0]['url'] and 'format=text' in attachments[1]['url']
 assert len(main.store.list_sessions())==1 and len(main.store.archives())==1

def test_legacy_confirmed_destination_drops_wrong_city_candidates_only():
 s=make();p=demo_places()[0];replace_candidates(s,[p],'景点','杭州');s['profile']['city']='深圳';s['onboarding_completed']=True;s['selected_ids']=[p['id']]
 s=normalize(s)
 assert not s['candidate_ids'] and s['selected_ids']==[p['id']] and s['profile']['city']=='深圳'

def test_missing_weather_date_is_reported_as_input_needed_without_blocking_export(monkeypatch):
 s=make();monkeypatch.setattr(agent,'trip_weather',weather)
 d=agent.rule_decision({'session':s,'text':'查天气并导出PDF','refs':[]})
 r=asyncio.run(agent.execute({'session':s,'decision':d,'text':'查天气并导出PDF','refs':[]}))
 assert any(t['task']=='天气' and t['status']=='needs_input' for t in s['task_report'])
 assert r['ui_actions'][0]['format']=='pdf'
