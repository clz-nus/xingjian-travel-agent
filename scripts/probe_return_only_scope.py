"""Reproduce return-only question with synthetic state and real mini planner."""
import asyncio,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from test_itinerary_revision import fixture
from backend.app import agent
async def main():
 s=fixture();s['mode']='live';s['trip_brief']['days']=3;s['active_day']=3
 s['transport_request'].update(day=3,date='2026-12-06')
 s['messages']=[{'role':'user','text':'准备前两天在深圳玩，第三天回莆田'},{'role':'assistant','text':'前两天的已选行程保留，第三天返程方案还未应用。'}]
 text='我第三天不需要游览，直接回去，坐那班动车好，以及从哪个站走更近？'
 trace=[];r=await agent.understand({'session':s,'text':text,'refs':[],'diagnostic_sink':trace});d=r['decision']
 assert not r.get('model_diagnostic'),r.get('model_diagnostic')
 assert any(t.arrival_advice or t.journey_action.get('action')=='compare' for t in d.tasks),d.model_dump(exclude_defaults=True)
 assert not any(t.use_search_results or t.intent in ('search','nearby') or t.choose_place or t.named_place for t in d.tasks),d.model_dump(exclude_defaults=True)
 assert all(not t.target_days or t.target_days==[3] for t in d.tasks),d.model_dump(exclude_defaults=True)
 out=Path('data/qa26');out.mkdir(exist_ok=True);(out/'live-scope.json').write_text(json.dumps({'passed':True,'question':text,'decision':d.model_dump(exclude_defaults=True),'trace':trace},ensure_ascii=False,indent=2),encoding='utf-8')
 print('RETURN-ONLY REAL MINI: PASS')
if __name__=='__main__':asyncio.run(main())
