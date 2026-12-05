"""Live recommendation latency probe with a wholly synthetic saved itinerary."""
import asyncio,copy,json,time
from backend.app import agent,planning
from backend.app.state import normalize
from backend.app.config import ROOT
from scripts.probe_conversation_experience import fixture
async def main():
 responses=[];base_client=agent.httpx.AsyncClient
 class ProbeClient(base_client):
  async def post(self,url,**kw):
   r=await super().post(url,**kw)
   if str(url).endswith('/chat/completions'):
    body=r.json();responses.append({'finish_reason':body.get('choices',[{}])[0].get('finish_reason'),'message':body.get('choices',[{}])[0].get('message')})
   return r
 agent.httpx.AsyncClient=ProbeClient
 s=fixture();s['id']='synthetic-recommendation19'
 s['trip_brief'].update(interests=['博物馆','自然'],dietary='清淡',budget_per_person=1000)
 p={'id':'chosen-bay','name':'深圳湾公园','city':'深圳','category':'公园','address':'滨海大道','location':[113.946,22.503],'suggested_minutes':90,'source':'人工测试已选地点'}
 s['place_archive']={p['id']:p};s['places']=[p];s['stop_ids']=[p['id']];s['stop_settings']={p['id']:{'day':2,'kind':'visit','minutes':90,'not_before':'09:00','source':'用户设置'}};s['active_day']=2
 normalize(s);s['plan']=await planning.build_plan(s);before=copy.deepcopy(s)
 text='第二天上午在深圳湾公园之后，再推荐几个适合老人轻松逛的地方，午餐找附近清淡点的，先让我挑，不要直接加进行程'
 started=time.monotonic();preview=[];trace=[]
 r=await agent.understand({'session':s,'text':text,'refs':[],'diagnostic_sink':trace});interpret=time.monotonic()-started
 assert not r.get('model_diagnostic'),r.get('model_diagnostic')
 def publish(state):preview.append({'seconds':round(time.monotonic()-started,2),'visits':sum(len(g['choices']) for g in state.get('visit_recommendations',[])),'meals':sum(len(g['place_ids']) for g in state.get('meal_suggestions',[]))})
 result=await agent.execute({**r,'session':s,'text':text,'refs':[],'publish':publish,'agent_owned':True})
 assert s['stop_ids']==before['stop_ids'] and s['stop_settings']==before['stop_settings']
 assert not s['pending_insertions']
 visits=[g for g in s.get('visit_recommendations',[]) if g['day']==2];meals=s['meal_suggestions']
 assert visits and len(visits[0]['choices'])>=3,'Fewer than three actual visit alternatives'
 assert meals and len(meals[0]['place_ids'])>=2,'Missing meal alternatives'
 assert not any(g.get('selected_id') for g in meals)
 out=ROOT/'data/qa19';out.mkdir(exist_ok=True)
 s['messages']=[{'role':'user','text':text},{'role':'assistant','text':result['answer'],'engine':r['engine']}]
 (out/'state.json').write_text(json.dumps(s,ensure_ascii=False),encoding='utf-8')
 report={'passed':True,'understanding_seconds':round(interpret,2),'first_preview_seconds':preview[0]['seconds'] if preview else None,'total_seconds':round(time.monotonic()-started,2),'preview':preview,'visit_choices':[{'name':s['place_archive'][c['place_id']]['name'],**c} for c in visits[0]['choices']],'meal_choices':[s['place_archive'][pid]['name'] for pid in meals[0]['place_ids']],'answer':result['answer'],'trace':trace,'responses':responses,'unchanged_stop_ids':s['stop_ids']}
 (out/'live-recommendation-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 assert all(c.get('minutes') for c in visits[0]['choices']),'Missing model visit duration suggestions; see synthetic report'
 print(json.dumps({k:report[k] for k in ('passed','understanding_seconds','first_preview_seconds','total_seconds','meal_choices','answer')},ensure_ascii=True))
if __name__=='__main__':asyncio.run(main())
