"""Explainable route-aware suggestions; meals and bases are never moved automatically."""
from .providers import distance_m

def choose_move(state,plan,day):
 from .trip_brief import stop_activity
 archive=state['place_archive'];stops=plan['stops'];choices=[]
 tomorrow=[archive[pid] for pid in state['stop_ids'] if state.get('stop_settings',{}).get(pid,{}).get('day',1)==day+1 and state.get('stop_settings',{}).get(pid,{}).get('kind','visit')=='visit']
 for i,stop in enumerate(stops):
  if stop_activity(state,stop)!='visit':continue
  p=archive[stop['place_id']];setting=state.get('stop_settings',{}).get(p['id'],{})
  if setting.get('not_before') and setting.get('source')=='用户设置':continue
  prev=archive[stops[i-1]['place_id']] if i else None;nxt=archive[stops[i+1]['place_id']] if i+1<len(stops) else None
  detour=(distance_m(prev['location'],p['location']) if prev else 0)+(distance_m(p['location'],nxt['location']) if nxt else 0)-(distance_m(prev['location'],nxt['location']) if prev and nxt else 0)
  score=stop['minutes']+max(0,detour)/150
  reasons=[f'可减少当天约 {stop["minutes"]} 分钟游览负荷，用餐和休息保留在原天']
  if detour>1500:reasons.append(f'该点约增加 {detour/1000:.1f} km 直线绕行，移出有助于减少折返（道路距离仍需查询）')
  best=p.get('best_visit_time') or ('傍晚' if any(w in p['name'] for w in ('观景','日落','海滨','山顶')) else '')
  if best and (best=='傍晚' and stop['arrival']<'16:00' or best=='上午' and stop['arrival']>='12:00'):
   score+=75;reasons.append(f'更适合{best}观赏，下一天可为它预留该时段；此为游览建议，非开放时间')
  if tomorrow:
   near=min(distance_m(p['location'],q['location']) for q in tomorrow)
   if near<5000:score+=80;reasons.append(f'距离次日已有游玩点约 {near/1000:.1f} km，便于组合安排')
   elif near>30000:score-=150;reasons.append('与次日现有点距离较远，需先复核次日交通和容量')
  nextplan=next((v for v in (state.get('plan') or {}).get('days',[]) if v['day']==day+1),None)
  nextload=(nextplan or {}).get('assessment',{})
  if nextload.get('active_minutes',0)+stop['minutes']>nextload.get('capacity_minutes',state['trip_brief']['max_daily_hours']*60):
   score-=250;reasons.append('次日可能也偏满，接受后仍需检查负荷，建议再减点或增加天数')
  choices.append({'id':p['id'],'score':score,'reasons':reasons})
 return max(choices,key=lambda c:c['score']) if choices else None
