"""One canonical place comparison shared by chat and cards."""
from .trip_brief import signature
async def compare_places(s,a):
 from .agent import find_meals,MealRequest
 ids=list(dict.fromkeys(a['place_ids']))
 if not 2<=len(ids)<=4 or any(pid not in s['place_archive'] for pid in ids):raise ValueError('请选择2–4个已知地点进行对比')
 day=a.get('day') or s['active_day'];topic=a.get('topic','general')
 if not 1<=day<=s['trip_brief']['days']:raise ValueError('请选择当前行程中的日期')
 if any(s['place_archive'][pid].get('virtual') for pid in ids):raise ValueError('自由时间没有独立地点，请选择实际地点进行对比')
 if topic in ('lunch','dinner'):
  await find_meals(s,[MealRequest(day=day,kind=topic,anchor_id=pid,anchor_policy='explicit',comparison=True,query=a.get('query') or '餐厅') for pid in ids],[])
 publish_comparison(s,ids,day,topic)

def publish_comparison(s,ids,day,topic):
 from .recommendations import context_key
 s['place_comparison']={'context_key':context_key(s),'day':day,'topic':topic,'place_ids':ids,'places':[{k:s['place_archive'][pid].get(k) for k in ('id','name','category','address','cost','opening','description')} for pid in ids],'group_ids':[g['id'] for g in s['meal_suggestions'] if g.get('day',1)==day and g.get('anchor_id') in ids and g.get('kind')==topic]}
