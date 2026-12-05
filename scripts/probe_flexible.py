"""Small opt-in real-provider probe; creates no user conversation or booking."""
import asyncio
import json
from backend.app.agent import graph
from backend.app.providers import search_places
from backend.app.place_details import enrich_place
from backend.app.state import normalize,replace_candidates
from backend.app.config import ROOT

async def run():
    state=normalize({'id':'live-flexible-fixture','revision':0,'mode':'live','profile':{'city':'杭州','date':'','start_time':'09:00','end_time':'18:00','transport':'walking'},'places':[],'stop_ids':[],'messages':[],'plan':None})
    found=[]
    for name in ('深圳人才公园','深圳湾公园','莲花山公园'):
        results=await search_places(name,'深圳','live')
        exact=next((p for p in results if p['name']==name or p['name']==name.removeprefix('深圳')),None)
        if exact is None:
            raise RuntimeError('Exact test POI was not found: '+name)
        found.append(exact)
    replace_candidates(state,found,'深圳景点','深圳')
    state['stop_ids']=[p['id'] for p in found]
    text='帮我把这些行程时间安排更合理些，再找午饭和晚饭的地方，人才公园早上逛，其他两个下午和晚上逛，吃饭不要离很远'
    result=await graph.ainvoke({'session':state,'text':text,'refs':[]})
    s=result['session']
    assert s['profile']['city']=='深圳'
    assert len(s['stop_ids'])==3 and len(s['stop_settings'])==3
    assert {g['id'] for g in s['meal_suggestions']}=={'lunch','dinner'}
    assert all(g['place_ids'] for g in s['meal_suggestions'])
    assert len(s['plan']['legs'])==2 and all(l['duration_s'] is not None for l in s['plan']['legs'])
    first=await enrich_place(s['place_archive'][s['stop_ids'][0]],'live')
    assert first.get('photos') and first.get('description')
    s['place_archive'][first['id']]=first
    s['places']=[s['place_archive'][p['id']] for p in s['places']]
    s['messages']=[{'role':'user','text':text},{'role':'assistant','text':result['answer']}]
    (ROOT/'data'/'flexible-live-fixture.json').write_text(json.dumps(s,ensure_ascii=False),encoding='utf-8')
    print(json.dumps({'engine':result['engine'],'city':s['profile']['city'],
        'timeline':[{'name':s['place_archive'][p['place_id']]['name'],'arrival':p['arrival'],'minutes':p['minutes'],'source':p['duration_source']} for p in s['plan']['stops']],
        'route_minutes':[l['duration_minutes'] for l in s['plan']['legs']],
        'meals':[{'kind':g['id'],'count':len(g['place_ids']),'anchor':s['place_archive'][g['anchor_id']]['name']} for g in s['meal_suggestions']],
        'photo_count':len(first.get('photos',[])),'description_source':first.get('description_source'),'ticket_price':first.get('ticket_price'),
        'warning_count':len(s['plan']['warnings'])},ensure_ascii=False))

if __name__=='__main__':
    asyncio.run(run())