"""Live mini understanding, synthetic trips only; no ticket/map calls or user DB."""
import asyncio,copy,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from test_itinerary_revision import fixture
from backend.app import agent

def scenario():
 s=fixture();s['mode']='live';s['active_day']=2
 p={**s['place_archive']['old-visit'],'id':'park','name':'市民中心公园','category':'公园'}
 s['place_archive']['park']=p;s['places'].append(p);s['stop_ids'].append('park');s['stop_settings']['park']={'day':2,'kind':'visit','minutes':90,'source':'用户设置'}
 return s

async def main():
 rows=[]
 cases=[
 ('extend-no-tickets','原来两天改成三天，第二天的公园照旧，第三天下午回莆田。先不要查车票，也别选新的景点。'),
 ('context-knowledge','那它和舞狮有什么区别？只介绍，不用找地方。'),
 ('correction-return-day','返程放到第三天……不对，还是第二天晚上回莆田，只比较高铁，不要应用，也不要动第一天去程。'),
 ('two-explicit-edits','把第二天市民中心公园的停留改成60分钟，原第二天公园移到第三天末尾，其他都保持。')]
 for name,text in cases:
  s=scenario();trace=[]
  if name=='context-knowledge':
   s['messages']=[{'role':'user','text':'英歌舞是什么？'},{'role':'assistant','text':'英歌舞是一种民俗表演。'}];s['web_research']={'query':'英歌舞','summary':'英歌舞是一种民俗表演。','day':2,'source_ids':['S1']};s['meal_suggestions']=[];s['visit_recommendations']=[]
  r=await agent.understand({'session':s,'text':text,'refs':[],'diagnostic_sink':trace});d=r['decision'];errors=[]
  if r.get('model_diagnostic'):errors.append(r['model_diagnostic'])
  if name=='extend-no-tickets':
   edits=[t.itinerary_revision for t in d.tasks if t.itinerary_revision]
   if not any(e.get('total_days')==3 and e.get('return_day')==3 and not e.get('replace_days') for e in edits):errors.append('Missing extension/return-day preservation')
   if any(t.arrival_advice or t.choose_place or t.named_place or t.use_search_results for t in d.tasks):errors.append('Unrequested query or selection')
  elif name=='context-knowledge':
   q=' '.join(t.web_research.get('query','') for t in d.tasks)
   if not ('英歌' in q and '舞狮' in q):errors.append('Lost prior knowledge subject')
   if any(t.web_research.get('nearby') for t in d.tasks):errors.append('Ignored intro-only request')
  elif name=='correction-return-day':
   routes=[t.transport_request for t in d.tasks if t.arrival_advice]
   if len(routes)!=1:errors.append('Duplicate return queries')
   if not any(x.get('purpose')=='return' and x.get('day')==2 and x.get('not_before')=='18:00' and x.get('modes')==['rail'] for x in routes):errors.append('Wrong corrected return day/time/mode')
   if any(t.journey_action.get('action') in ('select','apply') for t in d.tasks):errors.append('Selected without consent')
  else:
   changes=[u for t in d.tasks for u in t.stop_updates]
   moves=[t.move_request for t in d.tasks if t.move_request]
   if not any(u.place_id=='park' and u.minutes==60 for u in changes):errors.append('Missing duration edit')
   if not any(m.get('place_id')=='old-visit' and m.get('day')==3 for m in moves):errors.append('Missing other node move')
  rows.append({'name':name,'text':text,'passed':not errors,'errors':errors,'decision':d.model_dump(exclude_defaults=True),'trace':trace})
 out=Path('data/qa25');out.mkdir(exist_ok=True);(out/'live-understanding.json').write_text(json.dumps({'passed':all(r['passed'] for r in rows),'cases':rows},ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps([{'name':r['name'],'passed':r['passed'],'errors':r['errors']} for r in rows],ensure_ascii=True))
 if not all(r['passed'] for r in rows):raise SystemExit(1)
if __name__=='__main__':asyncio.run(main())
