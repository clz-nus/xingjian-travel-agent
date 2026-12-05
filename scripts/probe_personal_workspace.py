"""Read-only live probe. Uses configured providers without writing user sessions."""
import asyncio,json
from pathlib import Path
from backend.app.state import normalize,replace_candidates,revise_trip
from backend.app.providers import search_places,ProviderError
from backend.app.journeys import compare
from backend.app.agent import understand,execute

async def main():
 report={}
 try:
  first=(await search_places('深圳人才公园','深圳','live'))[0]
  last=(await search_places('西湖风景名胜区','杭州','live'))[0]
  s=normalize({'id':'live-route-probe','revision':0,'mode':'live','profile':{'city':'深圳','date':'','start_time':'09:00','end_time':'22:00','transport':'driving'},'places':[],'stop_ids':[],'messages':[],'plan':None})
  replace_candidates(s,[first,last],'景点','深圳');s['stop_ids']=[first['id'],last['id']];s['stop_settings']={first['id']:{'day':1,'minutes':90},last['id']:{'day':1,'minutes':90}};s['trip_brief'].update(seniors=1,dietary='清淡不吃辣',interests=['自然'],styles=['经济','舒适'])
  result=await compare(s,first['id'],last['id'])
  report['transport']={'scope':result['scope'],'options':[{'mode':o['mode'],'available':o['available'],'label':o.get('label'),'source':(o.get('route') or {}).get('source'),'notes':o.get('notes',[]),'error':o.get('error')} for o in result['options']]}
  # Verify the economical model understands a compound change using only current memory.
  from backend.app.trip_brief import current_memory
  s['current_memory']=current_memory(s)
  interpreted=await understand({'session':s,'text':'在深圳人才公园之后加入一个自由节点，内容是给老人休息，安排35分钟；出行是两位成人加一位老人，偏好清淡经济。','refs':[first['id']]})
  d=interpreted['decision'];report['model']={'engine':interpreted['engine'],'free_nodes':[n.model_dump() for n in d.free_nodes],'brief_patch':d.brief_patch,'warning':interpreted.get('warning','')}
 except (ProviderError,ValueError,IndexError,KeyError) as exc:report['error']=getattr(exc,'message',type(exc).__name__)
 path=Path(__file__).resolve().parents[1]/'data/qa07/live-report.json';path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(report,ensure_ascii=False))

asyncio.run(main())
