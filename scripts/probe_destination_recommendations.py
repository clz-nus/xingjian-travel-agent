"""Synthetic multi-city intent cases; configured mini planner, no user records."""
import asyncio,copy,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from test_chat_context_and_draft import trip
from backend.app import agent

async def check(text,followup=False):
 s=trip();s['mode']='live';s['trip_brief']['days']=3;s['active_day']=3;s['stop_settings']['out-arr']['day']=3
 s['transport_request']={'id':'transfer','origin_city':'深圳','destination_city':'广州','purpose':'transfer','day':3,'selection_status':'unselected'}
 s['messages']=[{'role':'user','text':'第三天我从深圳去广州，在广州玩，不在深圳北站附近游玩'},{'role':'assistant','text':'第三天去广州，交通还没有选定，可以先挑广州的游玩和美食。'}]
 if followup:
  s['last_search']={'query':'景点','city':'广州','near':''}
  s['visit_recommendations']=[{'day':3,'city':'广州','goal':'广州特色景点','status':'suggested','choices':[],'place_ids':[]}]
 trace=[];r=await agent.understand({'session':s,'text':text,'refs':['out-arr'],'diagnostic_sink':trace});d=r['decision']
 out={'question':text,'decision':d.model_dump(exclude_defaults=True),'diagnostic':r.get('model_diagnostic'),'trace':trace}
 assert not r.get('model_diagnostic'),out
 visits=[t for t in d.tasks if t.intent in ('search','nearby')]
 assert visits and all(t.city.removesuffix('市')=='广州' and t.search_scope!='nearby' for t in visits),out
 assert all(t.target_days==[3] for t in visits),out
 assert any(t.meal_requests or t.web_research for t in d.tasks),out
 assert all(m.city.removesuffix('市')=='广州' for t in d.tasks for m in t.meal_requests),out
 assert not any(t.choose_place or t.named_place for t in d.tasks),out
 return out

async def main():
 cases=[('帮我看看广州有什么好玩的和好吃的推荐一下',False),('太少了吧，广州应该有很多特色吃的和玩的吧',True),('到了以后想逛逛当地有特色的地方，顺便看看午饭，有哪些可以选？',True)]
 results=[]
 for text,followup in cases:
  try:results.append(await check(text,followup));print('PASS:',text,flush=True)
  except AssertionError as exc:
   results.append({'passed':False,'error':str(exc)});print('FAILED:',text,flush=True)
 out=Path('data/qa27');out.mkdir(exist_ok=True);(out/'destination-mini.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
 assert all(x.get('passed') is not False for x in results),'Destination semantics probe failed; inspect report'
 print('DESTINATION REAL MINI: PASS')
if __name__=='__main__':asyncio.run(main())
