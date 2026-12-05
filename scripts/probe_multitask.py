"""Isolated live check of destination recognition and multi-task execution."""
import asyncio,json
from pathlib import Path
from backend.app import agent
from backend.app.state import normalize
from backend.app.trip_brief import current_memory

async def run():
 s=normalize({'id':'live-multitask-probe','revision':0,'mode':'live','profile':{'city':'深圳','origin_city':'','date':'','start_time':'09:00','end_time':'22:00','transport':'walking'},'places':[],'stop_ids':[],'messages':[],'plan':None})
 s['current_memory']=current_memory(s)
 text='我要从杭州去深圳，在深圳玩三天，2026-12-03出发，3位成人和1位老人，饮食清淡；推荐景点、午餐和晚餐；比较动车和飞机；查询天气，最后导出PDF'
 interpreted=await agent.understand({'session':s,'text':text,'refs':[]})
 progress=[];calls=[];original=agent.search_places
 async def tracked(query,city,mode,near=None,radius=1500):
  calls.append({'query':query,'city':city,'nearby':near is not None});return await original(query,city,mode,near,radius)
 agent.search_places=tracked
 try:result=await agent.execute({'session':s,'decision':interpreted['decision'],'text':text,'refs':[],'progress':progress.append})
 finally:agent.search_places=original
 report={'engine':interpreted['engine'],'warning':interpreted.get('warning',''),'diagnostic':interpreted.get('model_diagnostic',''),'profile':s['profile'],'people':{k:s['trip_brief'][k] for k in ('days','adults','seniors','dietary')},'queries':calls,'tasks':s.get('task_report'),'candidate_count':len(s['candidate_ids']),'meals':[{'kind':g.get('kind'),'count':len(g['place_ids']),'anchor':s['place_archive'].get(g['anchor_id'],{}).get('name')} for g in s['meal_suggestions']],'transport_modes':list(dict.fromkeys(o['mode'] for o in s.get('arrival_options',{}).get('options',[]) if o.get('available'))),'weather_city':s.get('weather',{}).get('city'),'actions':result.get('ui_actions'),'progress':progress}
 path=Path(__file__).resolve().parents[1]/'data/qa08';path.mkdir(exist_ok=True);(path/'live-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(report,ensure_ascii=True))
 assert s['profile']['city']=='深圳' and s['profile']['origin_city']=='杭州'
 assert all(c['city'].removesuffix('市')=='深圳' for c in calls)
 assert len(s['meal_suggestions'])>=2 and result.get('ui_actions')
asyncio.run(run())
