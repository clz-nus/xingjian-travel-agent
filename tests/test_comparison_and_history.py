import asyncio,copy,json,sqlite3,time
import pytest
from backend.app import agent,planning
from backend.app.place_comparison import compare_places
from backend.app.conversation_reply import facts
from backend.app.state import choose_meal,revise_trip
from backend.app.recommendations import stage,refresh
from backend.app.storage import Store
from test_chat_context_and_draft import trip,patch_providers


def centers(s):
 base=s['place_archive']['out-arr']
 ps=[{**base,'id':'park','name':'市民中心公园','category':'公园','location':[114.06,22.55]}, {**base,'id':'fishing','name':'海边钓点','category':'风景名胜','location':[114.5,22.5]}]
 for p in ps:s['place_archive'][p['id']]=p
 return ps


def test_two_meal_centers_keep_independent_results_and_chat_facts(monkeypatch):
 s=trip();patch_providers(monkeypatch);ps=centers(s);s['active_day']=2
 async def search(q,city,mode,origin=None,*a):
  tag='park' if origin==ps[0]['location'] else 'fishing'
  return [{**ps[0],'id':tag+'-food-'+str(i),'name':tag+'餐厅'+str(i),'category':'餐饮','location':[origin[0]+i*.001,origin[1]],'cost':str(30+i*10)} for i in range(3)]
 monkeypatch.setattr(agent,'search_places',search)
 asyncio.run(compare_places(s,{'place_ids':['park','fishing'],'topic':'lunch','day':2}))
 groups=s['meal_suggestions'];assert len(groups)==2 and groups[0]['id']!=groups[1]['id']
 assert groups[0]['anchor_name']=='市民中心公园' and groups[1]['anchor_name']=='海边钓点'
 assert all(pid.startswith('park-food') for pid in groups[0]['place_ids'])
 assert all(pid.startswith('fishing-food') for pid in groups[1]['place_ids'])
 payload=facts({'text':'两个地方分别吃什么','decision':agent.Decision()}, {'session':s,'executed_tasks':[]},copy.deepcopy(s))
 assert [g['id'] for g in payload['meal_recommendations']]==s['meal_result_ids']
 assert payload['meal_recommendations'][0]['choices'][0]['name']=='park餐厅0'
 assert payload['meal_recommendations'][1]['choices'][0]['name']=='fishing餐厅0'
 assert set(s['candidate_ids'])=={pid for g in groups for pid in g['place_ids']}


def test_shared_restaurant_has_distance_per_center_not_global_last_value(monkeypatch):
 s=trip();patch_providers(monkeypatch);ps=centers(s);ps[1]['location']=[114.07,22.55]
 async def search(*a,**kw):return [{**ps[0],'id':'shared','name':'共同餐厅','category':'餐饮','location':[114.061,22.55]}]
 monkeypatch.setattr(agent,'search_places',search)
 asyncio.run(compare_places(s,{'place_ids':['park','fishing'],'topic':'lunch','day':2}))
 a,b=s['meal_suggestions'];assert a['distances']['shared']<b['distances']['shared']
 payload=facts({'text':'分别对比','decision':agent.Decision()}, {'session':s,'executed_tasks':[]},s)
 assert payload['meal_recommendations'][0]['choices'][0]['distance_m']<payload['meal_recommendations'][1]['choices'][0]['distance_m']


def test_accepting_visit_closes_other_alternatives_not_just_selected_card(monkeypatch):
 s=trip();patch_providers(monkeypatch)
 places=[{**s['place_archive']['out-arr'],'id':'alt-'+str(i),'name':'海钓备选'+str(i),'category':'风景名胜'} for i in range(3)]
 stage(s,places,[2]);s['candidate_ids']=[p['id'] for p in places]
 asyncio.run(revise_trip(s,s['profile'],s['stop_ids']+['alt-0'],{'alt-0':{'day':2,'minutes':90}}))
 refresh(s)
 assert not s['visit_recommendations']
 assert all(pid not in s['candidate_ids'] for pid in ['alt-1','alt-2'])


def test_edit_replaces_branch_and_purges_old_versions_and_checkpoints(tmp_path):
 store=Store(tmp_path/'history.db');s=store.create();first=copy.deepcopy(s)
 s['profile']['city']='杭州';s['conversation_state']={'pending_request':'OLD_BRANCH_CANARY'}
 s['messages']=[{'id':'old','role':'user','text':'OLD_BRANCH_CANARY'},{'id':'old-a','role':'assistant','text':'旧回复'}]
 s=store.save(s,0,checkpoint=first,message_id='old');second=copy.deepcopy(s)
 s['messages']+=[{'id':'tail','role':'user','text':'OLD_TAIL_CANARY'}];s['trip_brief']['budget_per_person']=777
 s=store.save(s,1,checkpoint=second,message_id='tail')
 baseline,cut=store.edit_base(s,'old');assert cut==0 and baseline['profile']['city']=='' and not baseline['messages']
 baseline['revision']=s['revision'];checkpoint=copy.deepcopy(baseline)
 baseline['profile']['city']='莆田';baseline['messages']=[{'id':'new','role':'user','text':'改去莆田'}]
 saved=store.save(baseline,2,checkpoint=checkpoint,message_id='new',branch_revision=cut)
 assert saved['revision']==3 and [m['id'] for m in saved['messages'] if m['role']=='user']==['new']
 with sqlite3.connect(store.path) as db:
  bodies=[r[0] for r in db.execute('SELECT body FROM versions')]+[r[0] for r in db.execute('SELECT body FROM message_checkpoints')]
  assert all('OLD_BRANCH_CANARY' not in b and 'OLD_TAIL_CANARY' not in b and json.loads(b).get('trip_brief',{}).get('budget_per_person')!=777 for b in bodies)
  assert db.execute('SELECT message_id FROM message_checkpoints').fetchall()==[('new',)]
 assert 'OLD_BRANCH_CANARY' not in json.dumps(store.previous(saved),ensure_ascii=False)


def test_failed_or_abandoned_edit_does_not_delete_original_branch(tmp_path):
 store=Store(tmp_path/'history.db');s=store.create();before=copy.deepcopy(s)
 s['messages']=[{'id':'old','role':'user','text':'原请求'}];s=store.save(s,0,checkpoint=before,message_id='old')
 baseline,cut=store.edit_base(s,'old')
 assert store.get(s['id'])['messages'][0]['text']=='原请求'
 with pytest.raises(ValueError,match='STALE_REVISION'):store.save(baseline,0,checkpoint=before,message_id='new',branch_revision=cut)
 assert store.get(s['id'])['messages'][0]['id']=='old'


def test_legacy_edit_recovers_exact_prefix_without_replaying_old_settings(tmp_path):
 store=Store(tmp_path/'legacy.db');s=store.create();s['profile']['city']='深圳';s=store.save(s,0)
 s['messages']=[{'id':'legacy','role':'user','text':'增加一天'}];s['trip_brief']['days']=3;s=store.save(s,1)
 baseline,cut=store.edit_base(s,'legacy')
 assert cut==1 and baseline['profile']['city']=='深圳' and baseline['trip_brief']['days']==1


def test_edit_turn_rewinds_actual_agent_input_and_drops_caches(client,monkeypatch):
 from backend.app import main
 from backend.app.browse_context import contexts
 from backend.app.transport_choices import latest
 from backend.app.journeys import options_cache
 seen=[]
 async def invoke(payload):
  text=payload['text'];s=payload['session'];seen.append(copy.deepcopy(s))
  s['profile']['city']='杭州' if text.startswith('OLD_') else '莆田'
  if text.startswith('OLD_'):s['conversation_state']={'pending_request':text}
  return {'session':s,'answer':text+'回复','engine':'controlled-test'}
 monkeypatch.setattr(main.graph,'ainvoke',invoke)
 s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id'];tids=[]
 def send(text,edit=''):
  nonlocal s
  r=client.post(path+'/turns',json={'text':text,'expected_revision':s['revision'],'client_request_id':text,'edit_message_id':edit,'references':[],'context_token':'discarded-token' if edit else ''});assert r.status_code==200,r.text
  tid=r.json()['turn_id'];tids.append(tid);events=client.get('/api/v1/turns/'+tid+'/events').text;assert 'turn.completed' in events,events
  s=client.get(path).json();return events
 send('OLD_CANARY');old=next(m['id'] for m in s['messages'] if m['role']=='user');send('OLD_TAIL')
 contexts['discarded-token']={'sid':s['id'],'created':time.monotonic(),'places':[]};latest[s['id']]={'old':'OLD_CANARY'};options_cache['old-choice']={'sid':s['id']}
 events=send('改去莆田',old)
 assert 'conversation.rewound' in events
 assert 'OLD_CANARY' not in json.dumps(seen[-1],ensure_ascii=False)
 assert 'OLD_TAIL' not in json.dumps(s,ensure_ascii=False)
 assert s['profile']['city']=='莆田'
 assert 'discarded-token' not in contexts and s['id'] not in latest and 'old-choice' not in options_cache
 assert client.get('/api/v1/turns/'+tids[0]+'/events').status_code==404


def test_selecting_comparison_restaurant_closes_other_centers(monkeypatch):
 s=trip();patch_providers(monkeypatch);ps=centers(s);s['active_day']=2
 async def search(q,city,mode,origin=None,*a):
  tag='park' if origin==ps[0]['location'] else 'fishing'
  return [{**ps[0],'id':tag+'-food-'+str(i),'name':tag+'餐厅'+str(i),'category':'餐饮','location':[origin[0]+i*.001,origin[1]]} for i in range(3)]
 monkeypatch.setattr(agent,'search_places',search)
 asyncio.run(compare_places(s,{'place_ids':['park','fishing'],'topic':'lunch','day':2}))
 group=s['meal_suggestions'][0]
 asyncio.run(choose_meal(s,group['id'],'park-food-0',{'position':'start'}))
 assert len(s['meal_suggestions'])==1 and s['meal_suggestions'][0]['place_ids']==['park-food-0']
 assert not s.get('place_comparison')
 assert all(not pid.startswith('fishing-food') for pid in s['candidate_ids'])


def test_late_browse_result_from_old_branch_cannot_hydrate_new_one():
 from backend.app.browse_context import contexts,hydrate
 s=trip();s['branch_id']='new-branch'
 contexts['late-old']={'sid':s['id'],'branch_id':'old-branch','created':time.monotonic(),'places':[]}
 try:
  with pytest.raises(ValueError,match='预览已过期'):hydrate(s,'late-old',neighbors=True)
 finally:contexts.pop('late-old',None)


def test_old_transport_catalog_cannot_enter_a_rewound_branch_even_if_itinerary_matches():
 from backend.app.transport_choices import publish,catalog,latest
 s=trip()
 try:
  publish(s,{'options':[{'option_id':'discarded-choice','available':True}]})
  assert catalog(s)
  rewound=copy.deepcopy(s);rewound['branch_id']='new-conversation-branch'
  assert catalog(rewound) is None
 finally:latest.pop(s['id'],None)


def test_failed_edit_generation_keeps_the_complete_original_session(client,monkeypatch):
 from backend.app import main
 async def ok(payload):return {'session':payload['session'],'answer':'原回复','engine':'test'}
 monkeypatch.setattr(main.graph,'ainvoke',ok)
 s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
 r=client.post(path+'/turns',json={'text':'原请求','expected_revision':s['revision'],'client_request_id':'original'}).json()
 assert 'turn.completed' in client.get('/api/v1/turns/'+r['turn_id']+'/events').text
 before=client.get(path).json();mid=next(m['id'] for m in before['messages'] if m['role']=='user')
 async def fail(payload):
  payload['session']['profile']['city']='不应保存的临时地点'
  raise ValueError('模拟查询失败')
 monkeypatch.setattr(main.graph,'ainvoke',fail)
 t=client.post(path+'/turns',json={'text':'新请求','edit_message_id':mid,'expected_revision':before['revision'],'client_request_id':'failed-edit'}).json()
 assert 'turn.failed' in client.get('/api/v1/turns/'+t['turn_id']+'/events').text
 assert client.get(path).json()==before


def test_checkpoint_respects_disabled_chat_memory(tmp_path):
 store=Store(tmp_path/'no-memory.db');s=store.create();before=copy.deepcopy(s)
 with sqlite3.connect(store.path) as db:
  db.execute('CREATE TABLE IF NOT EXISTS app_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
  db.execute('INSERT INTO app_meta VALUES (?,?)',('account',json.dumps({'settings':{'remember_chat':False}})))
 s['messages']=[{'id':'private','role':'user','text':'不保留聊天'}]
 s=store.save(s,0,checkpoint=before,message_id='private')
 assert not s['messages']
 with sqlite3.connect(store.path) as db:assert db.execute('SELECT count(*) FROM message_checkpoints').fetchone()[0]==0


@pytest.mark.parametrize('keep_reference',[False,True])
def test_edit_drops_original_browse_neighbors_and_only_retains_explicit_attachments(client,monkeypatch,keep_reference):
 from backend.app import main
 from backend.app.browse_context import contexts
 from backend.app.providers import demo_places
 seen=[]
 async def invoke(payload):
  seen.append(copy.deepcopy(payload['session']))
  return {'session':payload['session'],'answer':'测试回复','engine':'test'}
 monkeypatch.setattr(main.graph,'ainvoke',invoke)
 s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
 p={**demo_places()[0],'id':'attached','name':'原消息引用地点'};neighbor={**p,'id':'neighbor','name':'原消息旧周边_CANARY'}
 contexts['original-preview']={'sid':s['id'],'created':time.monotonic(),'anchor_id':p['id'],'places':[p,neighbor],'groups':{'sights':['neighbor']},'notes':[]}
 try:
  t=client.post(path+'/turns',json={'text':'原请求','expected_revision':s['revision'],'client_request_id':'with-ref','context_token':'original-preview','references':[{'ref_id':'attached'}]}).json()
  assert 'turn.completed' in client.get('/api/v1/turns/'+t['turn_id']+'/events').text
  s=client.get(path).json();mid=next(m['id'] for m in s['messages'] if m['role']=='user')
  refs=[{'ref_id':'attached'}] if keep_reference else []
  t=client.post(path+'/turns',json={'text':'编辑后的请求','expected_revision':s['revision'],'client_request_id':'edit-ref','edit_message_id':mid,'references':refs}).json()
  assert 'turn.completed' in client.get('/api/v1/turns/'+t['turn_id']+'/events').text
  assert ('attached' in seen[-1]['place_archive'])==keep_reference
  assert 'neighbor' not in seen[-1]['place_archive']
  assert '原消息旧周边_CANARY' not in json.dumps(client.get(path).json(),ensure_ascii=False)
 finally:contexts.pop('original-preview',None)


def test_existing_chosen_dinner_does_not_erase_new_comparison(monkeypatch):
 s=trip();patch_providers(monkeypatch);centers(s)
 selected=s['stop_ids'][0]
 s['meal_suggestions']=[{'id':'old-dinner','day':1,'kind':'dinner','time':'18:00','selected_id':selected,'place_ids':[selected]}]
 asyncio.run(compare_places(s,{'place_ids':['park','fishing'],'topic':'general','day':2}))
 from backend.app.state import normalize
 normalize(s)
 assert s['place_comparison']['place_ids']==['park','fishing']
 assert s['meal_suggestions'][0]['selected_id']==selected


def test_existing_selected_lunch_does_not_close_fresh_restaurant_comparison(monkeypatch):
 s=trip();patch_providers(monkeypatch);ps=centers(s)
 selected=s['stop_ids'][0]
 s['meal_suggestions']=[{'id':'old-lunch','day':2,'kind':'lunch','time':'12:00','selected_id':selected,'place_ids':[selected]}]
 async def search(q,city,mode,origin=None,*a):
  tag='park' if origin==ps[0]['location'] else 'fishing'
  return [{**ps[0],'id':tag+'-food','name':tag+'餐厅','category':'餐饮','location':origin}]
 monkeypatch.setattr(agent,'search_places',search)
 asyncio.run(compare_places(s,{'place_ids':['park','fishing'],'topic':'lunch','day':2}))
 from backend.app.state import normalize
 normalize(s)
 assert s['place_comparison']['place_ids']==['park','fishing']
 assert len([g for g in s['meal_suggestions'] if g.get('comparison')])==2
 assert selected in s['stop_ids']


def test_generic_model_reply_cannot_omit_a_compared_restaurant_group(monkeypatch):
 from backend.app import conversation_reply
 s=trip();patch_providers(monkeypatch);ps=centers(s)
 async def search(q,city,mode,origin=None,*a):
  tag='park' if origin==ps[0]['location'] else 'fishing'
  return [{**ps[0],'id':tag+'-food','name':tag+'餐厅','category':'餐饮','location':origin}]
 monkeypatch.setattr(agent,'search_places',search)
 asyncio.run(compare_places(s,{'place_ids':['park','fishing'],'topic':'lunch','day':2}))
 class Response:
  def raise_for_status(self):pass
  def json(self):return {'choices':[{'message':{'content':json.dumps({'reply':'公园附近有很多吃的，海边也可以。'})}}]}
 class Client:
  def __init__(self,**kw):pass
  async def __aenter__(self):return self
  async def __aexit__(self,*a):pass
  async def post(self,*a,**kw):return Response()
 monkeypatch.setattr(agent,'model_key',lambda:'test-key')
 monkeypatch.setattr(agent.httpx,'AsyncClient',Client)
 d=agent.Decision(tasks=[agent.DecisionStep(place_comparison={'place_ids':['park','fishing'],'topic':'lunch','day':2})])
 answer=asyncio.run(conversation_reply.compose({'text':'分别有什么午餐','decision':d},{'session':s,'executed_tasks':[]},copy.deepcopy(s)))
 assert 'park餐厅' in answer and 'fishing餐厅' in answer
 assert '市民中心公园' in answer and '海边钓点' in answer
