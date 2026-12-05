"""Feedback turn evaluation with synthetic choices, never user DB data."""
import asyncio,copy,json,sys
from pathlib import Path
sys.path.insert(0,str(Path('tests').resolve()))
from pytest import MonkeyPatch
from test_itinerary_revision import fixture,TEXT
from test_chat_context_and_draft import patch_providers
from backend.app import agent,planning
from backend.app.itinerary_revision import revise_days
from backend.app.recommendations import stage
async def main():
 mp=MonkeyPatch();patch_providers(mp)
 s=fixture();await revise_days(s,{'total_days':3,'replace_days':[2],'return_day':3})
 park={**s['place_archive']['old-visit'],'id':'chosen-park','name':'市民中心公园','location':[114.06,22.55]}
 s['place_archive'][park['id']]=park;s['stop_ids'].append(park['id']);s['stop_settings'][park['id']]={'day':2,'kind':'visit','minutes':90,'not_before':'09:00'};s['active_day']=2
 from backend.app.state import prune
 prune(s);s['plan']=await planning.build_plan(s)
 offices=[{**park,'id':'office-'+str(i),'name':'测试海钓俱乐部'+str(i),'category':'体育休闲服务','address':'市中心写字楼B座35层','description':'商家登记地址，实际出海地点未核实。'} for i in range(3)]
 stage(s,offices,[2],'下午海钓备选','14:00');s['mode']='live'
 s['messages']=[{'role':'user','text':TEXT},{'role':'assistant','text':'海钓可以先比较这几家俱乐部，实际出海地点还需要核实，尚未加入。'}]
 mp.undo();rows=[]
 for text in ['有没有海边的海钓内容，这个看上去还在市内','这几个我还没选，先别安排。能再看看靠海的选项吗？']:
  current=copy.deepcopy(s);before=copy.deepcopy(current);trace=[]
  r=await agent.understand({'session':current,'text':text,'refs':[],'diagnostic_sink':trace});d=r['decision'];errors=[]
  if r.get('model_diagnostic') or d.clarification:errors.append(r.get('model_diagnostic') or d.clarification)
  if d.profile_patch.model_fields_set or d.brief_patch or any(t.itinerary_revision or t.named_place or t.choose_place or t.stop_updates or t.free_nodes or t.move_request or t.journey_action.get('action') in ('select','apply') for t in d.tasks):errors.append('Feedback caused a formal mutation')
  if not any(t.intent=='search' for t in d.tasks):errors.append('Missing refined search')
  if any(t.target_days and t.target_days!=[2] for t in d.tasks):errors.append('Changed the wrong day')
  mp=MonkeyPatch();patch_providers(mp)
  async def search(*a,**kw):return [{**park,'id':'coast-'+str(i),'name':'测试海岸钓点'+str(i),'category':'风景名胜','address':'海边码头','description':'测试数据：未核实经营和活动准入','location':[114.5+i*.002,22.5]} for i in range(3)]
  mp.setattr(agent,'search_places',search);mp.setattr(agent,'model_key',lambda:'')
  try:
   result=await agent.execute({**r,'session':current,'text':text,'refs':[]})
   if current['stop_ids']!=before['stop_ids'] or current['stop_settings']!=before['stop_settings']:errors.append('Feedback occupied itinerary time')
   if current['plan']['days'][2]['stops']:errors.append('Day three is not empty')
  finally:mp.undo()
  rows.append({'text':text,'passed':not errors,'errors':errors,'decision':d.model_dump(exclude_defaults=True),'trace':trace})
 out=Path('data/qa21');out.mkdir(exist_ok=True);(out/'feedback-semantics.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
 (out/'unselected-state.json').write_text(json.dumps(current,ensure_ascii=False),encoding='utf-8')
 print(json.dumps([{'passed':r['passed'],'errors':r['errors']} for r in rows],ensure_ascii=True))
if __name__=='__main__':asyncio.run(main())
