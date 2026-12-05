"""Live synthetic dialogue and preference tests; never reads user sessions or DB."""
import asyncio,copy,json,time
from backend.app import agent
from backend.app.config import ROOT
from backend.app.conversation_reply import compose
from scripts.probe_conversation_experience import fixture

async def main():
 cases=[('known-settings','帮我查询一下莆田到深圳比较好的出行方式',1,'2026-12-04',None),('return-reordered','第二天我想下午回莆田，早上在深圳再玩会，你先帮我推荐一下合适的返回莆田的交通方式',2,'2026-12-05','14:00'),('pending-date','12月4日',1,'2026-12-04',None),('changed-settings','帮我找一下比较适合我们的出行方式',1,'2026-12-06',None),('reschedule-start','把整个行程的出发日期改到12月6日，并重新比较莆田去深圳的交通',1,'2026-12-06',None)]
 results=[]
 for name,text,day,date,clock in cases:
  s=fixture();trace=[]
  if name=='pending-date':
   s['profile']['date']=''
   s['conversation_state']={'pending_request':'帮我比较莆田到深圳的出行方式','pending_question':'你准备哪天出发？','semantic_frame':{'understanding':'比较莆田到深圳交通，待补充日期','goals':[]}}
  if name=='changed-settings':s['profile']['date']='2026-12-06';s['trip_brief'].update(seniors=0,styles=['经济'],budget_per_person=500)
  r=await agent.understand({'session':s,'text':text,'refs':[],'diagnostic_sink':trace});d=r['decision'];route=d.transport_request
  expected_origin='深圳' if name=='return-reordered' else '莆田';expected_to='莆田' if name=='return-reordered' else '深圳'
  ok=not r.get('model_diagnostic') and not d.clarification and route.get('day')==day and route.get('date')==date and (route.get('origin_city'),route.get('destination_city'))==(expected_origin,expected_to) and (not clock or route.get('not_before')==clock)
  results.append({'case':name,'passed':ok,'diagnostic':r.get('model_diagnostic'),'decision':d.model_dump(exclude_defaults=True),'trace':trace})
 for style,budget,preferred in [('舒适',1000,'fast'),('经济',150,'cheap')]:
  s=fixture();s['trip_brief'].update(styles=[style],budget_per_person=budget)
  if style=='经济':s['trip_brief']['seniors']=0
  opts=[]
  for pid,price,start,end,mins in [('fast',300,'09:30','13:00',210),('cheap',100,'09:30','16:30',420)]:
   opts.append({'option_id':pid,'mode':'rail','available':True,'label':'测试动车 '+pid,'selected_service':{'id':pid,'service_number':'TEST-'+pid,'date':'2026-12-04','departure_time':start,'arrival_time':end,'duration_minutes':mins,'price':price},'total_duration_range':[mins+70,mins+70]})
  s['arrival_options']={'selection_scope':'arrival','origin_city':'莆田','destination_city':'深圳','date':'2026-12-04','options':opts,'ticket_query':{'status':'queried','message':'人工构造的测试数据'}}
  d=agent.Decision();result={'session':s,'executed_tasks':[{'arrival_advice':True}],'new_places':[]}
  answer=await compose({'text':'结合我们的情况，选哪个合适？','decision':d},result,copy.deepcopy(s))
  selected=next((o['option_id'] for o in s['arrival_options']['options'] if o.get('recommended')),None)
  results.append({'case':'preference-'+style,'passed':selected==preferred,'selected':selected,'answer':answer,'application':s['arrival_options'].get('preference_application')})
 out=ROOT/'data/qa18';out.mkdir(exist_ok=True)
 (out/'dialogue-and-preferences.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({'passed':sum(r['passed'] for r in results),'total':len(results),'cases':[{k:r.get(k) for k in ('case','passed','diagnostic','selected','answer')} for r in results]},ensure_ascii=True))
if __name__=='__main__':asyncio.run(main())
