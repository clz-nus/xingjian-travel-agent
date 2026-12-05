import asyncio,copy
from backend.app import agent
from backend.app.providers import ProviderError,demo_places
from test_chat_context_and_draft import trip,patch_providers


def test_failed_search_blocks_dependent_planning_without_old_candidates(monkeypatch):
 s=trip();patch_providers(monkeypatch);before=copy.deepcopy(s['stop_ids'])
 async def fail(*args,**kw):raise ProviderError('fixture unavailable','QUERY_FAILED')
 monkeypatch.setattr(agent,'search_places',fail)
 d=agent.Decision(tasks=[agent.DecisionStep(task_id='find',intent='search',query='公园',city='深圳'),agent.DecisionStep(task_id='plan',intent='plan',use_search_results=True,target_days=[2],depends_on=['find'])])
 asyncio.run(agent.execute({'session':s,'text':'找公园并安排第二天','refs':[],'decision':d,'agent_owned':True}))
 assert s['stop_ids']==before
 assert [t['status'] for t in s['task_report']]==['needs_retry','blocked']


def test_multiple_searches_keep_latest_candidates_and_do_not_invent_nearby_anchor(monkeypatch):
 s=trip();patch_providers(monkeypatch);centers=[]
 async def search(query,city,mode,near=None,*args,**kw):
  centers.append(near)
  return [{**demo_places()[0],'id':query,'name':query,'city':city}]
 monkeypatch.setattr(agent,'search_places',search)
 d=agent.Decision(tasks=[agent.DecisionStep(task_id='a',intent='search',query='博物馆',city='深圳'),agent.DecisionStep(task_id='b',intent='search',query='咖啡馆',city='深圳')])
 asyncio.run(agent.execute({'session':s,'text':'查博物馆，再查咖啡馆','refs':[],'decision':d,'agent_owned':True}))
 assert centers==[None,None]
 assert s['candidate_ids']==['咖啡馆']

def test_independent_transport_query_survives_failed_optional_visit_search(monkeypatch):
 from backend.app import cities
 s=trip();patch_providers(monkeypatch);called=[]
 async def fail(*args,**kw):raise ProviderError('fixture unavailable','QUERY_FAILED')
 async def arrival(state):called.append(state['active_day']);return {'available':False,'message':'fixture no matching service'}
 monkeypatch.setattr(agent,'search_places',fail);monkeypatch.setattr(cities,'arrival_options',arrival)
 d=agent.Decision(tasks=[agent.DecisionStep(task_id='find',intent='search',query='公园',city='深圳'),agent.DecisionStep(task_id='plan',intent='plan',use_search_results=True,target_days=[2],depends_on=['find']),agent.DecisionStep(task_id='back',intent='transport',arrival_advice=True,target_days=[2],depends_on=['plan'],transport_request={'origin_city':'深圳','destination_city':'莆田','purpose':'return','day':2})])
 asyncio.run(agent.execute({'session':s,'text':'第二天玩一会下午回去','refs':[],'decision':d,'agent_owned':True}))
 assert called==[2] and s['task_report'][-1]['status']=='needs_input'
