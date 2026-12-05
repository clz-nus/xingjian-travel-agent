"""Explicit node placement, including moving an automatically inserted transport chain."""
import copy
from .transport_context import administrative

async def move_stop(s,pid,day,position='end',anchor='',whole=False,record_message=True):
 from .state import revise_trip
 if pid not in s['stop_ids']:raise ValueError('这个节点已不在当前行程中')
 if day<1 or day>s['trip_brief']['days']:raise ValueError('请选择当前旅行中的一天')
 if position not in ('start','end','before','after'):raise ValueError('请选择有效的放置方式')
 record=next((r for r in s.get('applied_arrivals',{}).values() if pid in r.get('managed_ids',[])),None)
 moved=[i for i in s['stop_ids'] if record and i in record.get('managed_ids',[])] if whole and record else [pid]
 rest=[i for i in s['stop_ids'] if i not in moved]
 if position in ('before','after'):
  if anchor not in rest or s['stop_settings'].get(anchor,{}).get('day',1)!=day:raise ValueError('请选择目标当天的另一个节点作为参照')
  index=rest.index(anchor)+(position=='after')
 else:
  same=[i for i in rest if s['stop_settings'].get(i,{}).get('day',1)==day]
  if same:index=rest.index(same[0]) if position=='start' else rest.index(same[-1])+1
  else:index=next((n for n,i in enumerate(rest) if s['stop_settings'].get(i,{}).get('day',1)>day),len(rest))
 rest[index:index]=moved
 candidate=copy.deepcopy(s);old_day=s['stop_settings'].get(pid,{}).get('day',1)
 updates={i:{'day':day} for i in moved}
 dated=False
 if old_day!=day:
  for i in moved:
   old=s['stop_settings'].get(i,{})
   if old.get('journey') and old['journey'].get('date'):
    journey=copy.deepcopy(old['journey']);dated=True
    journey.update(pending=True,stale=True,date='',departure_time=None,arrival_time=None,service_id=None,service_number=None,source='日期已变化，原干线时长仅作暂排，请重新查询班次')
    updates[i]['journey']=journey
   if old.get('kind') in ('station','airport') and old.get('source')!='用户设置':updates[i]['not_before']=None
 if whole and record and not (record.get('placement') or {}).get('time_explicit'):
  for i in moved:
   if administrative(s['place_archive'][i]):updates[i]['not_before']=None
 await revise_trip(candidate,candidate['profile'],rest,updates,active_day=day)
 if whole and record:
  for r in candidate.get('applied_arrivals',{}).values():
   if r.get('managed_ids')==record.get('managed_ids'):
    r['day']=day;r['placement']={**(r.get('placement') or {}),'day':day,'position':position,'anchor_id':anchor,'anchor_name':candidate['place_archive'].get(anchor,{}).get('name',''),'reason':'用户调整了交通段的位置'}
    if dated:
     modes=[candidate['stop_settings'].get(i,{}).get('journey',{}).get('mode') for i in moved if candidate['stop_settings'].get(i,{}).get('journey')]
     r['label']=('飞机 / 接驳' if 'flight' in modes else '动车 / 高铁')+'（新日期班次待查询）';r['choice_key']=''
    if not r['placement'].get('time_explicit'):r['placement']['not_before']=''
    if r.get('segment_key') and (candidate.get('transport_request') or {}).get('id')==r['segment_key']:candidate['transport_request'].update(day=day,day_explicit=True,explicit_anchor=position in ('before','after'),position=position,anchor_id=anchor,date='',reason='用户调整了交通段的位置')
 message=f'已将「{s["place_archive"][pid]["name"]}」'+('所在的交通链' if whole and record else '')+f'移到第 {day} 天，路线和后续时间已重算。'
 if dated:message+=' 班次日期已变化，请重新核实车次或航班。'
 candidate['last_position_change']=message
 if record_message:candidate['messages'].append({'role':'assistant','engine':'行程编辑','text':message})
 s.clear();s.update(candidate)
 return s


def requested_move(s,text,refs=None):
 import re
 from .transport_context import number
 if not re.search(r'移动|挪|放到|放在|移到|移至|调整位置',text):return None
 names=[(text.find(s['place_archive'][pid]['name']),pid) for pid in s['stop_ids'] if s['place_archive'][pid].get('name') in text and not administrative(s['place_archive'][pid])]
 names.sort()
 mentioned=[pid for _,pid in names]
 referenced=[pid for pid in (refs or []) if pid in mentioned or not mentioned]
 pid=referenced[0] if len(referenced)==1 else names[0][1] if names else (refs or [''])[0]
 if names and len({s['place_archive'][i]['name'] for i in mentioned})==1 and len(mentioned)>1:
  name=s['place_archive'][pid]['name'];source=re.search(r'第\s*([一二三四五六七八九十两\d]+)\s*天的?'+re.escape(name),text)
  source_day=number(source[1]) if source else s['active_day']
  matches=[i for i in mentioned if s['stop_settings'].get(i,{}).get('day',1)==source_day]
  if len(referenced)==1:pid=referenced[0]
  elif len(matches)==1:pid=matches[0]
  else:return None
 if pid not in s['stop_ids']:return None
 m=re.search(r'(?:移到|移至|挪到|放到|放在)\s*第\s*([一二三四五六七八九十两\d]+)\s*天',text) or re.search(r'第\s*([一二三四五六七八九十两\d]+)\s*天',text)
 day=number(m[1]) if m else s['stop_settings'].get(pid,{}).get('day',1)
 if re.search('最后一天',text):day=s['trip_brief']['days']
 position='start' if re.search('开头|最前|第一站',text) else 'end';anchor=''
 for _,other in names:
  if other==pid or s['place_archive'][other]['name']==s['place_archive'][pid]['name']:continue
  tail=text.split(s['place_archive'][other]['name'],1)[1][:5]
  if re.search('之前|前面|前',tail):position='before';anchor=other
  elif re.search('之后|后面|后',tail):position='after';anchor=other
  if anchor:
   if not m:day=s['stop_settings'].get(other,{}).get('day',1)
   break
 whole=any(pid in r.get('managed_ids',[]) for r in s.get('applied_arrivals',{}).values()) and not re.search('仅|只移动|只移这个',text)
 return {'place_id':pid,'day':day,'position':position,'anchor_id':anchor,'whole_transport':whole}
