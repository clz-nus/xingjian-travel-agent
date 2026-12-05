"""Synthetic trips and web evidence; real configured mini agent, no user-session reads."""
import asyncio,copy,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from pytest import MonkeyPatch
from test_chat_context_and_draft import trip,patch_providers
from backend.app import agent,planning,travel_research
from backend.app.state import prune

async def main():
 reports=[];fixture=None
 for question in ['盆菜是什么？先介绍一下就好，不用找店。','英歌舞是什么，第二天已选地点周边有没有相关体验？先推荐，不要加入。','当地蚝烙有什么特色，也看看第二天行程点附近有没有可以吃到的地方。']:
  s=trip();base=s['place_archive']['out-arr'];p={**base,'id':'chosen-park','name':'市民中心公园','category':'公园','location':[114.06,22.55]};s['place_archive'][p['id']]=p;s['stop_ids'].append(p['id']);s['stop_settings'][p['id']]={'day':2,'kind':'visit','minutes':90};s['active_day']=2;s['mode']='live';prune(s)
  mp=MonkeyPatch();patch_providers(mp);s['plan']=await planning.build_plan(s);before=copy.deepcopy(s);trace=[]
  async def web(request):return {'query':request['query'],'status':'ok','provider':'fixture','message':'','queried_at':'2026-12-03T00:00:00+00:00','sources':[{'id':'source-culture','title':'测试文化介绍资料','url':'https://example.org/culture','site':'example.org','published_date':'2025-01-01','snippet':'【人工测试资料】盆菜是将多种食材分层盛装的宴席菜。英歌舞是民俗表演。2025年的旧报道不代表旅行当天举行。蚝烙是用蚝和淀粉等煎制的地方小吃；食材含海鲜。相关场所是否营业或有表演需要确认。'}]}
  async def search(q,city,mode,origin=None,*args):
   return [{**p,'id':'local-food','name':'潮味蚝烙小馆','category':'餐饮','description':'人工测试地点，提供蚝烙','location':[114.061,22.55]},{**p,'id':'unrelated','name':'普通咖啡店','category':'咖啡','description':'没有相关活动信息'}] if '蚝烙' in q else []
  mp.setattr(travel_research,'search_web',web);mp.setattr(travel_research,'search_places',search)
  try:
   understood=await agent.understand({'session':s,'text':question,'refs':[],'diagnostic_sink':trace})
   assert not understood.get('model_diagnostic'),understood.get('model_diagnostic')
   d=understood['decision'];assert any(t.web_research for t in d.tasks),d.model_dump(exclude_defaults=True)
   assert not any(t.use_search_results or t.named_place or t.selected_place_ids for t in d.tasks),d.model_dump(exclude_defaults=True)
   result=await agent.execute({**understood,'session':s,'text':question,'refs':[]})
  finally:mp.undo()
  assert result['web_sources'] and s['stop_ids']==before['stop_ids'] and s['stop_settings']==before['stop_settings']
  if '蚝烙' in question:assert [c['place_id'] for c in s['knowledge_recommendations']['choices']]==['local-food']
  else:assert not s.get('knowledge_recommendations')
  reports.append({'question':question,'decision':d.model_dump(exclude_defaults=True),'answer':result['answer'],'sources':result['web_sources'],'trace':trace})
  s['messages']=[{'id':'u-research','role':'user','text':question},{'id':'a-research','role':'assistant','text':result['answer'],'sources':result['web_sources']}];fixture=s
 out=Path('data/qa23');out.mkdir(exist_ok=True);(out/'state.json').write_text(json.dumps(fixture,ensure_ascii=False),encoding='utf-8');(out/'model-report.json').write_text(json.dumps({'passed':True,'cases':reports},ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({'passed':True,'cases':len(reports),'related_ids':[c['place_id'] for c in fixture['knowledge_recommendations']['choices']]},ensure_ascii=True))
if __name__=='__main__':asyncio.run(main())
