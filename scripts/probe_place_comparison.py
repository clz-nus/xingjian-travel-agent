import asyncio,copy,json,sys
from pathlib import Path
sys.path.insert(0,str(Path('tests').resolve()))
from pytest import MonkeyPatch
from test_chat_context_and_draft import trip,patch_providers
from test_comparison_and_history import centers
from backend.app import agent,planning
from backend.app.state import prune
from backend.app.recommendations import context_key
async def main():
 s=trip();ps=centers(s);s['stop_ids']+=['park','fishing'];s['stop_settings'].update({'park':{'day':2,'kind':'visit','minutes':90,'not_before':'09:00'},'fishing':{'day':2,'kind':'visit','minutes':120,'not_before':'14:00'}});s['active_day']=2
 prune(s);s['plan']=await planning.build_plan(s);s['mode']='live'
 s['messages']=[{'id':'u-park','role':'user','text':'第二天上午选市民中心公园，下午已经选好这个海钓点了'},{'id':'a-park','role':'assistant','text':'这两个地点已经加入第二天。'}]
 text='第二天我打算在实名中心公园或者钓鱼的附近附近吃午餐，分别有什么推荐的？';trace=[]
 r=await agent.understand({'session':s,'text':text,'refs':[],'diagnostic_sink':trace});d=r['decision']
 assert not r.get('model_diagnostic'),r.get('model_diagnostic')
 assert any(set(t.place_comparison.get('place_ids',[]))=={'park','fishing'} and t.place_comparison.get('topic')=='lunch' for t in d.tasks) or {m.anchor_id for t in d.tasks for m in t.meal_requests}=={'park','fishing'},d.model_dump(exclude_defaults=True)
 mp=MonkeyPatch();patch_providers(mp)
 async def search(q,city,mode,origin=None,*a):
  tag='park' if origin==ps[0]['location'] else 'fishing'
  return [{**ps[0],'id':tag+'-food-'+str(i),'name':('公园' if tag=='park' else '海边')+'餐厅'+str(i),'category':'餐饮','cost':str(30+i*10),'location':[origin[0]+i*.001,origin[1]],'photos':[],'description':'人工测试餐厅资料'} for i in range(4)]
 mp.setattr(agent,'search_places',search);before=copy.deepcopy(s)
 try:result=await agent.execute({**r,'session':s,'text':text,'refs':[]})
 finally:mp.undo()
 assert s['stop_ids']==before['stop_ids'] and s['stop_settings']==before['stop_settings']
 groups=[g for g in s['meal_suggestions'] if g['id'] in s['meal_result_ids']]
 assert len(groups)==2 and {g['anchor_id'] for g in groups}=={'park','fishing'}
 assert all(all(pid.startswith(g['anchor_id']+'-food') for pid in g['place_ids']) for g in groups)
 assert all(any(s['place_archive'][pid]['name'] in result['answer'] for pid in g['place_ids']) for g in groups),result['answer']
 s['messages'] += [{'id':'u-compare','role':'user','text':text},{'id':'a-compare','role':'assistant','text':result['answer'],'engine':r['engine']}]
 out=Path('data/qa22');out.mkdir(exist_ok=True);(out/'comparison-state.json').write_text(json.dumps(s,ensure_ascii=False),encoding='utf-8')
 (out/'comparison-report.json').write_text(json.dumps({'passed':True,'trace':trace,'decision':d.model_dump(exclude_defaults=True),'groups':groups,'answer':result['answer']},ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({'passed':True,'centers':[g['anchor_name'] for g in groups],'answer':result['answer']},ensure_ascii=True))
if __name__=='__main__':asyncio.run(main())
