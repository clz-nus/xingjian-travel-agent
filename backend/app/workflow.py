"""Route the workspace from requested work, then from committed outcomes."""
import re

def requested_page(text):
 if re.search(r'交通|出行方式|怎么去|怎么走|步行|公交|地铁|驾车|打车|骑行|动车|高铁|飞机|航班|应用.*方案|采用.*方案|选用.*方案|第[一二三四五六七八九十\d]+个方案',text):return 'transport'
 if re.search(r'午餐|晚餐|美食|餐厅|吃饭|吃的|周边推荐',text):return 'nearby'
 if re.search(r'景点|搜索|找.*地方|地图|天气',text):return 'map'
 if re.search(r'行程|时间|停留|自由节点|酒店|顺序|换天',text):return 'itinerary'
 return ''

def result_views(before, after):
 """Destinations supported by results produced during this turn."""
 semantic=after.get('conversation_state') or {}
 tasks=semantic.get('executed_tasks',[])
 def produced(*fields):
  return not semantic.get('agent_owned') or any(task.get(field) for task in tasks for field in fields)
 views={}
 current=after.get('active_day',1)
 limit=(after.get('trip_brief') or {}).get('days',current)
 def add(page,day,label,**extra):
  day=min(max(day or current,1),limit)
  views.setdefault((page,day),{'page':page,'day':day,'label':label,**extra})
 old_settings=before.get('stop_settings',{})
 new_settings=after.get('stop_settings',{})
 old_ids=before.get('stop_ids',[])
 new_ids=after.get('stop_ids',[])
 days={settings.get(pid,{}).get('day',1) for ids,settings in ((old_ids,old_settings),(new_ids,new_settings)) for pid in ids}
 for day in sorted(days):
  old=[(pid,old_settings.get(pid)) for pid in old_ids if old_settings.get(pid,{}).get('day',1)==day]
  new=[(pid,new_settings.get(pid)) for pid in new_ids if new_settings.get(pid,{}).get('day',1)==day]
  if 'stop_ids' in before and old!=new:add('itinerary',day,'查看行程')
 if after.get('last_applied_transport')!=before.get('last_applied_transport') and after.get('last_applied_transport'):
  add('itinerary',after['last_applied_transport'].get('day'),'查看行程')
 for task in tasks:
  if task.get('arrival_advice'):
   route=after.get('arrival_options') or {}
  elif task.get('journey_action',{}).get('action')=='compare':
   route=after.get('journey_options') or {}
  else:
   continue
  if route and route.get('available', True):
   day=(route.get('placement') or {}).get('day') or (task.get('target_days') or [None])[0]
   add('transport',day or (after.get('transport_request') or {}).get('day'),'查看交通')
 if after.get('pending_insertions') and after['pending_insertions']!=before.get('pending_insertions'):
  add('map',after['pending_insertions'][-1].get('day'),'选择加入位置',panel='results')
 recommendation_results=(
  ('visit_recommendations','choices',('use_search_results',)),
  ('meal_suggestions','place_ids',('meal_requests','place_comparison')),
 )
 for key,items_field,task_fields in recommendation_results:
  if not produced(*task_fields):continue
  old={g.get('id'):g for g in before.get(key,[])}
  for group in after.get(key,[]):
   if group.get(items_field) and old.get(group.get('id'))!=group:
    add('nearby',group.get('day'),'查看推荐')
 knowledge=after.get('knowledge_recommendations') or {}
 if produced('web_research') and knowledge.get('choices') and knowledge!=before.get('knowledge_recommendations'):
  add('nearby',knowledge.get('day'),'查看推荐')
 comparison=after.get('place_comparison') or {}
 if produced('meal_requests','place_comparison') and comparison and comparison!=before.get('place_comparison'):
  add('nearby',comparison.get('day'),'查看对比')
 for task in tasks:
  if task.get('focus_place_id') or task.get('refresh_weather'):
   add('map',(task.get('target_days') or [current])[0],'查看地图')
 if not any(v['page']=='nearby' for v in views.values()) and after.get('candidate_ids') and after.get('candidate_ids')!=before.get('candidate_ids') and any(t.get('intent') in ('search','nearby') and not t.get('recommendation_only') for t in tasks):
  add('map',current,'查看地图',panel='results')
 if not any(v['page']=='itinerary' for v in views.values()) and any(after.get(k)!=before.get(k) for k in ('profile','trip_brief')) and 'profile' in before:
  add('itinerary',current,'查看行程')
 if not views and current!=before.get('active_day',current) and not (after.get('conversation_state') or {}).get('pending_question') and any(t.get('active_day') for t in tasks):
  add('itinerary',current,'查看行程')
 return list(views.values())


def outcome(before,after,text):
 if text.strip().startswith('撤销'):return {'page':'itinerary','reason':'已恢复此前安排'}
 semantic=after.get('conversation_state') or {}
 if semantic.get('agent_owned'):
  views=result_views(before,after)
  if len(views)>1:
   # Only a UI priority in this turn may select a primary view from a compound result.
   priority=re.search(r'(?:重点(?:是|想)?|优先(?:看|查|比较)?|主要(?:想|看)?|先(?:帮我)?(?:打开|查看|看))([^，。；！？,;!?]+)',text)
   if not priority:return {}
   page=requested_page(priority[1])
   views=[view for view in views if view['page']==page]
  if len(views)!=1:return {}
  view=views[0]
  return {**view,'reason':view['label']}
 if re.search(r'午餐|晚餐|美食|餐厅|吃饭|吃的',text) and after.get('meal_suggestions')!=before.get('meal_suggestions'):return {'page':'nearby','reason':'用餐推荐已更新'}
 if after.get('last_applied_transport')!=before.get('last_applied_transport'):return {'page':'itinerary','reason':'交通方案已应用，行程已同步'}
 if requested_page(text)=='transport':return {'page':'transport','reason':'查看交通方案'}
 if after.get('arrival_options')!=before.get('arrival_options') and after.get('arrival_options') and after.get('transport_request'):
  planned=after.get('stop_ids')!=before.get('stop_ids')
  return {'page':'itinerary' if planned else 'transport','reason':'查看分日游玩和返程安排' if planned else '查看当前交通段方案'}
 if after.get('pending_insertions') and after.get('pending_insertions')!=before.get('pending_insertions'):return {'page':'map','reason':'选择地点加入位置'}
 if after.get('candidate_ids')!=before.get('candidate_ids') and after.get('stop_ids')==before.get('stop_ids') and after.get('stop_settings')==before.get('stop_settings'):return {'page':'nearby' if re.search('餐厅|美食|吃饭',text) else 'map','panel':'results','reason':'查看本轮搜索结果'}
 if after.get('profile',{}).get('city')!=before.get('profile',{}).get('city') and not after.get('stop_ids'):return {'page':'map','reason':'查看新的目的地'}
 if any(after.get(k)!=before.get(k) for k in ('stop_ids','stop_settings','profile','trip_brief')):return {'page':'itinerary','reason':'查看更新后的行程'}
 if after.get('candidate_ids')!=before.get('candidate_ids'):return {'page':'nearby' if re.search('餐厅|美食|吃饭',text) else 'map','panel':'results','reason':'查看本轮搜索结果'}
 page=requested_page(text)
 return {'page':page,'reason':'查看相关安排'} if page else {}
