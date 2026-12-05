import sys,asyncio,json,copy,runpy
from pathlib import Path
sys.path.insert(0,str(Path('tests').resolve()))
from backend.app import agent,planning
from test_itinerary_revision import fixture,TEXT
async def main():
 rows=[]
 for name,text in [('compound',TEXT),('confirm','是的')]:
  s=fixture();s['mode']='live';s['plan']=await planning.build_plan({**s,'mode':'demo'})
  if name=='confirm':s['conversation_state']={'pending_request':TEXT,'pending_question':'第二天改为公园和海钓，第三天返回，按这个修改吗？','semantic_frame':{}}
  trace=[];r=await agent.understand({'session':s,'text':text,'refs':[],'diagnostic_sink':trace})
  d=r['decision'];revision=[t.itinerary_revision for t in d.tasks if t.itinerary_revision];named=[t.named_place for t in d.tasks if t.named_place];visits=[t for t in d.tasks if t.use_search_results];routes=[t.transport_request for t in d.tasks if t.arrival_advice]
  errors=[]
  if not revision or revision[0].get('total_days')!=3 or revision[0].get('replace_days')!=[2] or revision[0].get('return_day')!=3:errors.append('Missing complete structural revision')
  if not named or named[0]['day']!=2:errors.append('Missing explicitly chosen morning place')
  if not visits or visits[0].target_days!=[2] or visits[0].planning_start!='14:00':errors.append('Missing scoped afternoon recommendations')
  if any(route.get('day')!=3 for route in routes):errors.append('Incorrect return query day')
  if d.clarification or r.get('model_diagnostic'):errors.append(d.clarification or r['model_diagnostic'])
  if not errors:
   from pytest import MonkeyPatch
   from test_chat_context_and_draft import patch_providers
   mp=MonkeyPatch();patch_providers(mp)
   async def search(q,city,mode,*args):
    base=s['place_archive']['old-visit']
    return [{**base,'id':'new-park','name':'深圳市民中心公园','city':'深圳'}] if '市民' in q else [{**base,'id':'fishing-'+str(i),'name':'海钓备选'+str(i),'city':'深圳'} for i in range(3)]
   mp.setattr(agent,'search_places',search);mp.setattr(agent,'model_key',lambda:'')
   try:
    before=copy.deepcopy(s)
    result=await agent.execute({**r,'session':s,'text':text,'refs':[]})
    assert s['trip_brief']['days']==3 and len(s['plan']['days'])==3
    assert s['stop_ids'][:2]==before['stop_ids'][:2]
    assert 'old-visit' not in s['stop_ids'] and s['stop_settings']['new-park']['day']==2
    assert 'return' not in s['applied_arrivals'] and s['transport_request']['day']==3
    assert s['transport_request']['date']=='2026-12-06'
    assert all(pid not in s['stop_ids'] for pid in ('back-dep','back-arr'))
    assert s['plan']['days'][2]['stops']==[] and s['plan']['days'][2]['legs']==[]
    assert not any(pid.startswith('fishing') for pid in s['stop_ids'])
    out=Path('data/qa20');out.mkdir(exist_ok=True);(out/(name+'-state.json')).write_text(json.dumps(s,ensure_ascii=False),encoding='utf-8')
   except AssertionError as exc:errors.append('Execution state mismatch: '+str(exc))
   finally:mp.undo()
  rows.append({'case':name,'passed':not errors,'errors':errors,'decision':d.model_dump(exclude_defaults=True),'trace':trace})
 out=Path('data/qa20');out.mkdir(exist_ok=True);(out/'semantic.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps([{'case':r['case'],'passed':r['passed'],'errors':r['errors']} for r in rows],ensure_ascii=True))
if __name__=='__main__':asyncio.run(main())
