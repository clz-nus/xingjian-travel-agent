"""Live model + AMap + 12306/FlyAI planning probe on isolated in-memory trip."""
import asyncio,json,time
from datetime import timedelta
from backend.app.state import normalize
from backend.app.cities import arrival_options
from backend.app.ticket_services import now
from backend.app.config import ROOT
async def main():
 s=normalize({'id':'probe-model-transport','revision':0,'mode':'live','profile':{'origin_city':'莆田','city':'深圳的出行方案','date':(now().date()+timedelta(days=1)).isoformat(),'start_time':'09:00','end_time':'22:00','transport':'driving'},'places':[],'stop_ids':[],'messages':[],'plan':None,'trip_brief':{'adults':2,'seniors':1,'days':1,'styles':['休闲','舒适']}})
 started=time.monotonic()
 result=await arrival_options(s)
 elapsed=round(time.monotonic()-started,1)
 assert len(result['options'])<=5
 assert result['destination_city']=='深圳'
 assert all(not any(x in o.get('label','') for x in ('北京','广州','重庆')) for o in result['options'])
 options=result['options'];real=[o for o in options if o.get('selected_service')]
 report={'elapsed_seconds':elapsed,'total_options':len(options),'query_counts':result['ticket_query'].get('query_counts'),'date':s['profile']['date'],'planning':result.get('route_planning'),'rail_options':len([o for o in options if o['mode']=='rail']),'verified_rail':len([o for o in real if o['mode']=='rail']),'verified_flights':len([o for o in real if o['mode']=='flight']),'ticket_status':result['ticket_query']['status'],'offers':len(result['ticket_query']['offers']),'services':[{'label':o.get('label'),'mode':o['mode'],'service_number':o['selected_service']['service_number'],'departure_time':o['selected_service']['departure_time'],'arrival_time':o['selected_service']['arrival_time'],'price':o['selected_service'].get('price'),'source':o['selected_service']['source']} for o in real[:8]],'notes':result['ticket_query'].get('notes',[])}
 warm_started=time.monotonic()
 warm=await arrival_options(s)
 report['warm_elapsed_seconds']=round(time.monotonic()-warm_started,1)
 assert len(warm['options'])<=5
 rail_choice=next((o for o in real if o['mode']=='rail'),None)
 if rail_choice:
  from backend.app.transport_choices import apply_selected
  await apply_selected(s,rail_choice['option_id'])
  report['applied_rail']={'service_number':rail_choice['selected_service']['service_number'],'nodes':[{'name':s['place_archive'][i]['name'],'kind':s['stop_settings'][i]['kind']} for i in s['stop_ids']],'finish_time':s['plan']['finish_time']}
 out=ROOT/'data/qa15';out.mkdir(exist_ok=True);(out/'live-planning-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({'elapsed_seconds':elapsed,'warm_elapsed_seconds':report['warm_elapsed_seconds'],'total_options':len(options),'query_counts':report['query_counts'],'model_used':report['planning']['model_used'],'rail_verified':report['verified_rail'],'flight_verified':report['verified_flights'],'offer_count':report['offers'],'examples':report['services'][:3]},ensure_ascii=True))
asyncio.run(main())
