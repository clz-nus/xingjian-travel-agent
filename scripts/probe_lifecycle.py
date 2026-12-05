"""Small real-model/forecast probe, isolated from saved user trips."""
import asyncio,json
from datetime import datetime,timezone,timedelta
from backend.app.config import ROOT
from backend.app.state import normalize
from backend.app.agent import graph
from backend.app.weather import trip_weather

async def run():
    s=normalize(json.loads((ROOT/'data'/'flexible-live-fixture.json').read_text(encoding='utf-8')))
    for preference in s['stop_settings'].values():
        preference['source']='助手建议'
    s['messages']=[{'role':'user','text':'以前预算1000元，选轻奢'},{'role':'assistant','text':'历史安排已记录'}]
    s['trip_brief'].update(budget_per_person=2000,styles=['经济'])
    text='这次2个成人1位老人，玩3天，从明天开始。预算从1000改为2000元，不要轻奢，改为经济；饮食清淡不吃辣。把人才公园放第一天，深圳湾公园放第二天，莲花山公园放第三天。每天活动最多6小时，步行不超过60分钟。'
    result=await graph.ainvoke({'session':s,'text':text,'refs':[],'available_archives':[]})
    s=result['session']
    assert s['trip_brief']['days']==3 and s['trip_brief']['adults']==2 and s['trip_brief']['seniors']==1
    assert s['trip_brief']['budget_per_person']==2000 and s['trip_brief']['styles']==['经济']
    assert '不吃辣' in s['trip_brief']['dietary']
    assert s['trip_brief']['max_daily_hours']==6 and s['trip_brief']['walking_limit_minutes']==60
    assert {pref.get('day',1) for pid,pref in s['stop_settings'].items() if pid in s['stop_ids']}=={1,2,3}
    assert all(len(day['stops'])==1 for day in s['plan']['days'])
    weather=s.get('weather') or await trip_weather(s)
    summary={'engine':result['engine'],'model_diagnostic':result.get('model_diagnostic',''),'days':len(s['plan']['days']),'stops_per_day':[len(day['stops']) for day in s['plan']['days']],
             'budget':s['trip_brief']['budget_per_person'],'styles':s['trip_brief']['styles'],'dietary':s['trip_brief']['dietary'],
             'durations':[stop['minutes'] for stop in s['plan']['stops']], 'sources':[stop['duration_source'] for stop in s['plan']['stops']],
             'forecast_days':sum(day.get('available',False) for day in weather.get('days',[])),'weather_message':weather.get('message','')}
    (ROOT/'data'/'lifecycle-live-fixture.json').write_text(json.dumps(s,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=True))
    if not any(day.get('available') for day in weather.get('days',[])):
        raise RuntimeError('Real forecast has no available dates; inspect provider/network before claiming live weather works')

if __name__=='__main__':asyncio.run(run())