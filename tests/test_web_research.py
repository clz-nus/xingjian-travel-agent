import asyncio,copy,json
import httpx,pytest
from backend.app import agent,web_search,travel_research
from backend.app.native_agent import decode
from backend.app.semantic_agent import compile_meaning
from backend.app.agent_plan import normalize_plan
from backend.app.state import normalize
from test_chat_context_and_draft import trip,patch_providers


def evidence(query='蚝烙'):
 return {'query':query,'provider':'fixture','queried_at':'2026-12-03T00:00:00+00:00','status':'ok','message':'','sources':[{'id':'src-'+query,'title':'官方文化介绍','url':'https://example.org/'+query,'site':'example.org','published_date':'2025-01-01','snippet':'蚝烙是地方特色小吃。英歌舞是民俗表演。旧活动报道，不代表现在举办。'}]}


def providers(monkeypatch,s):
 patch_providers(monkeypatch)
 async def search(request):return evidence(request['query'])
 async def explain(request,data,preferences=None):return {'summary':request.query+'的资料介绍，活动日期应另行核实。','source_ids':[data['sources'][0]['id']],'nearby_terms':[request.query]}
 monkeypatch.setattr(travel_research,'search_web',search);monkeypatch.setattr(travel_research,'explain',explain)


def test_native_agent_research_tool_does_not_need_date_or_mutate_itinerary():
 s=trip();s['profile']['date']='';before=copy.deepcopy(s)
 calls=[{'id':'web','function':{'name':'search_web','arguments':json.dumps({'query':'英歌舞是什么','nearby':True})}}]
 d=normalize_plan(compile_meaning(decode(calls,s,'英歌舞是什么'),s,'英歌舞是什么',[],'2026-12-03'),s,'英歌舞是什么')
 assert len(d.tasks)==1 and d.tasks[0].web_research['query']=='英歌舞是什么'
 assert not d.clarification and not d.brief_patch and not d.tasks[0].use_search_results
 assert s==before


def test_tavily_basic_query_cache_sanitizes_results_and_does_not_send_profile(monkeypatch):
 monkeypatch.setattr(web_search,'status',lambda:{'provider':'tavily','configured':True})
 monkeypatch.setattr(web_search,'setting',lambda name,*a:'test-key')
 real=httpx.AsyncClient;calls=[];web_search._cache.clear()
 async def handler(req):
  calls.append(req);return httpx.Response(200,json={'results':[{'title':'<b>文化</b>','url':'https://culture.example.org/info','content':'民俗文化介绍'},{'title':'重复','url':'https://culture.example.org/info#section','content':'重复'},{'url':'javascript:alert(1)','content':'危险链接'},{'url':'http://127.0.0.1/private','content':'内部地址'}]})
 monkeypatch.setattr(web_search.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
 first=asyncio.run(web_search.search_web({'query':'地方文化'}));second=asyncio.run(web_search.search_web({'query':'地方文化'}))
 assert first==second and len(calls)==1 and len(first['sources'])==1
 body=json.loads(calls[0].content)
 assert body['search_depth']=='basic' and body['auto_parameters'] is False and body['include_raw_content'] is False
 assert 'profile' not in body and 'messages' not in body
 assert first['sources'][0]['title']=='文化' and 'test-key' not in json.dumps(first)
 web_search._cache.clear()


@pytest.mark.parametrize('code',[401,429,432,500])
def test_search_provider_errors_are_explicit_not_evidence(monkeypatch,code):
 monkeypatch.setattr(web_search,'status',lambda:{'provider':'tavily','configured':True})
 monkeypatch.setattr(web_search,'setting',lambda name,*a:'test-error-key');web_search._cache.clear();real=httpx.AsyncClient
 async def handler(req):return httpx.Response(code,text='secret provider detail')
 monkeypatch.setattr(web_search.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
 result=asyncio.run(web_search.search_web({'query':'错误检查'}))
 assert result['status']=='unavailable' and result['sources']==[] and result['message']
 assert 'secret' not in json.dumps(result)


def test_search_missing_key_and_non_json_are_not_fabricated(monkeypatch):
 monkeypatch.setattr(web_search,'status',lambda:{'provider':'tavily','configured':False})
 result=asyncio.run(web_search.search_web({'query':'未配置'}));assert not result['sources'] and '配置' in result['message']
 monkeypatch.setattr(web_search,'status',lambda:{'provider':'tavily','configured':True})
 monkeypatch.setattr(web_search,'setting',lambda name,*a:'invalid-data-key');real=httpx.AsyncClient
 async def handler(req):return httpx.Response(200,text='Internal Server Error')
 monkeypatch.setattr(web_search.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
 assert asyncio.run(web_search.search_web({'query':'非法数据'}))['status']=='unavailable'


def test_searxng_json_adapter_uses_only_configured_server(monkeypatch):
 monkeypatch.setattr(web_search,'status',lambda:{'provider':'searxng','configured':True})
 monkeypatch.setattr(web_search,'setting',lambda name,*a:'http://127.0.0.1:8888');real=httpx.AsyncClient;requests=[]
 async def handler(req):requests.append(req);return httpx.Response(200,json={'results':[]})
 monkeypatch.setattr(web_search.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
 result=asyncio.run(web_search.search_web({'query':'自建测试','time_range':'week'}))
 assert result['status']=='empty' and requests[0].url.params['format']=='json'
 assert requests[0].url.host=='127.0.0.1'


def test_no_chosen_stops_means_web_intro_only_no_citywide_places(monkeypatch):
 s=trip();providers(monkeypatch,s);s['stop_ids']=[]
 async def forbidden(*a,**kw):raise AssertionError('No chosen anchor must never search citywide POIs')
 monkeypatch.setattr(travel_research,'search_places',forbidden)
 result=asyncio.run(travel_research.research(s,{'query':'蚝烙','day':2}))
 assert result['sources'] and not result['places'] and not s.get('knowledge_recommendations')


def test_only_related_pois_inside_selected_stop_radius_become_candidates(monkeypatch):
 s=trip();providers(monkeypatch,s);before=copy.deepcopy(s);anchor=s['place_archive']['out-arr'];loc=anchor['location']
 async def search(*a,**kw):return [{**anchor,'id':'near','name':'特色蚝烙店','category':'餐饮','location':loc},{**anchor,'id':'irrelevant','name':'普通咖啡','category':'餐饮','location':loc},{**anchor,'id':'far','name':'蚝烙店','category':'餐饮','location':[120,40]}]
 monkeypatch.setattr(travel_research,'search_places',search)
 result=asyncio.run(travel_research.research(s,{'query':'蚝烙','day':2,'anchor_ids':['out-arr']}))
 assert [p['id'] for p in result['places']]==['near']
 assert s['knowledge_recommendations']['choices'][0]['anchor_id']=='out-arr'
 assert s['stop_ids']==before['stop_ids'] and s['stop_settings']==before['stop_settings']
 assert 'near' not in s['stop_ids']
 normalize(s);assert 'near' in {p['id'] for p in s['places']}
 s['trip_brief']['dietary']='素食';normalize(s);assert not s.get('knowledge_recommendations')


def test_empty_nearby_does_not_show_irrelevant_old_recommendations(monkeypatch):
 s=trip();providers(monkeypatch,s);s['knowledge_recommendations']={'choices':[{'place_id':'old'}]}
 async def search(*a,**kw):return []
 monkeypatch.setattr(travel_research,'search_places',search)
 result=asyncio.run(travel_research.research(s,{'query':'英歌舞','day':2,'anchor_ids':['out-arr']}))
 assert not result['places'] and not s.get('knowledge_recommendations') and '没有核实' in result['summary']
 assert result['sources']


def test_uncommitted_anchor_rejected_before_any_network(monkeypatch):
 s=trip()
 async def forbidden(*a,**kw):raise AssertionError('Invalid anchors must fail before network')
 monkeypatch.setattr(travel_research,'search_web',forbidden)
 with pytest.raises(ValueError,match='当前行程'):asyncio.run(travel_research.research(s,{'query':'美食','anchor_ids':['unselected']}))


def test_explainer_cannot_invent_sources_or_map_terms(monkeypatch):
 monkeypatch.setattr(travel_research,'model_key',lambda:'test-model-key');real=httpx.AsyncClient
 async def handler(req):return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'summary':'资料介绍','source_ids':['src-蚝烙'],'nearby_terms':['蚝烙','不存在的活动']})}}]})
 monkeypatch.setattr(travel_research.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
 result=asyncio.run(travel_research.explain(travel_research.ResearchRequest(query='蚝烙'),evidence()))
 assert result['nearby_terms']==['蚝烙']


def test_compound_web_topics_return_both_introductions_and_sources(monkeypatch):
 s=trip();providers(monkeypatch,s)
 async def search(*a,**kw):return []
 monkeypatch.setattr(travel_research,'search_places',search)
 d=agent.Decision(tasks=[agent.DecisionStep(task_id='one',web_research={'query':'蚝烙','nearby':False,'day':2}),agent.DecisionStep(task_id='two',web_research={'query':'英歌舞','nearby':False,'day':2})])
 result=asyncio.run(agent.execute({'session':s,'text':'介绍蚝烙和英歌舞','refs':[],'decision':d,'agent_owned':True}))
 assert '蚝烙的资料介绍' in result['answer'] and '英歌舞的资料介绍' in result['answer']
 assert len(result['web_sources'])==2 and len(result['research_results'])==2


def test_web_endpoint_and_settings_key_never_echo_credentials(client,monkeypatch,tmp_path):
 from backend.app import main,workspace,config
 monkeypatch.setattr(config,'ROOT',tmp_path)
 body={'profile':workspace.DEFAULT['profile'],'settings':workspace.DEFAULT['settings'],'keys':{'TAVILY_API_KEY':'tvly-private-test'},'model':'gpt-4.1-mini'}
 saved=client.post('/api/v1/account',json=body)
 assert saved.status_code==200 and 'tvly-private-test' not in saved.text
 assert (tmp_path/'.env.local').exists()
 async def search(request):return {'status':'ok','sources':[],'query':request.query}
 monkeypatch.setattr(main,'search_web',search)
 result=client.post('/api/v1/web-search',json={'query':'文化介绍'})
 assert result.status_code==200 and result.json()['query']=='文化介绍'


def test_web_sources_persist_on_the_correct_assistant_message(client,monkeypatch):
 from backend.app import main
 async def invoke(payload):return {'session':payload['session'],'answer':'介绍','engine':'fixture','web_sources':evidence()['sources']}
 monkeypatch.setattr(main.graph,'ainvoke',invoke)
 s=client.post('/api/v1/conversations',json={'mode':'demo'}).json();path='/api/v1/conversations/'+s['id']
 response=client.post(path+'/turns',json={'text':'介绍蚝烙','expected_revision':s['revision'],'client_request_id':'web-sources','references':[]})
 events=client.get('/api/v1/turns/'+response.json()['turn_id']+'/events').text
 assert 'turn.completed' in events
 saved=client.get(path).json();assert saved['messages'][-1]['sources'][0]['url']=='https://example.org/蚝烙'
 assert 'sources' not in saved['messages'][-2]


def test_new_topic_and_accepting_related_stop_remove_abandoned_siblings(monkeypatch):
 s=trip();providers(monkeypatch,s);anchor=s['place_archive']['out-arr']
 async def search(*a,**kw):return [{**anchor,'id':str(i),'name':'蚝烙'+str(i)} for i in range(3)]
 monkeypatch.setattr(travel_research,'search_places',search)
 asyncio.run(travel_research.research(s,{'query':'蚝烙','day':2,'anchor_ids':['out-arr']}))
 assert s['candidate_ids']==['0','1','2']
 s['stop_ids'].append('0');s['stop_settings']['0']={'day':2,'kind':'meal','minutes':60}
 normalize(s)
 assert not s.get('knowledge_recommendations') and '1' not in s['candidate_ids'] and '2' not in s['candidate_ids']
 assert '0' in s['stop_ids']


def test_research_does_not_allow_duplicate_generic_sight_recommendations():
 s=trip()
 calls=[{'id':'web','function':{'name':'search_web','arguments':json.dumps({'query':'英歌舞','nearby':True})}},{'id':'generic','function':{'name':'plan_visits','arguments':json.dumps({'city':'深圳','days':[2],'goal':'英歌舞体验'})}}]
 with pytest.raises(ValueError,match='默认景点'):decode(calls,s,'介绍英歌舞，附近有相关体验才推荐')
