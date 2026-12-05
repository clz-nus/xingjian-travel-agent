"""Explicit insertion positions for buttons and conversational additions."""
import uuid
import re


def ordered_insertion(state,pid,day,position,after_id='',remove_ids=None):
    if day<1 or day>state['trip_brief']['days']:raise ValueError('请选择本次旅行范围内的日期')
    ids=[value for value in state['stop_ids'] if value!=pid and value not in set(remove_ids or [])]
    same_day=[value for value in ids if state['stop_settings'].get(value,{}).get('day',1)==day]
    if position=='start':
        index=ids.index(same_day[0]) if same_day else next((i for i,value in enumerate(ids) if state['stop_settings'].get(value,{}).get('day',1)>day),len(ids))
    elif position=='after':
        if not after_id or after_id not in same_day:raise ValueError('插入位置已变化，请重新选择当前日期中的站点')
        index=ids.index(after_id)+1
    else:raise ValueError('请选择放在第一站，或某个地点之后')
    ids.insert(index,pid)
    return ids


def queue_insertion(state,pid,day=None,meal_group_id='',settings=None):
    if pid not in state['place_archive']:raise ValueError('待加入地点不存在')
    if pid in state['stop_ids']:return
    if any(item['place_id']==pid for item in state['pending_insertions']):return
    state['pending_insertions'].append({'id':str(uuid.uuid4()),'place_id':pid,'day':day or state['active_day'],'meal_group_id':meal_group_id,'settings':settings or {}})

def requested_placement(state,text,day,pid=''):
    daily=[value for value in state['stop_ids'] if value!=pid and state['stop_settings'].get(value,{}).get('day',1)==day]
    if any(word in text for word in ('第一站','最前','最开始')):return {'position':'start'}
    if any(word in text for word in ('最后','末尾')):return {'position':'after','after_id':daily[-1]} if daily else {'position':'start'}
    for target in daily:
        place=state['place_archive'][target]
        names=[place['name'],place['name'].removeprefix(place.get('city','').removesuffix('市'))]
        for name in names:
            if not name:continue
            if re.search(re.escape(name)+r'(?:的)?(?:之后|后面|后)',text):return {'position':'after','after_id':target}
            if re.search(re.escape(name)+r'(?:的)?(?:之前|前面|前)',text):
                index=daily.index(target)
                return {'position':'after','after_id':daily[index-1]} if index else {'position':'start'}
    return None


def authorized_order(text):
    return any(word in text for word in ('第一站','最前','最开始','最后','末尾','之后','后面','之前','前面','接着','再去','依次','顺序','安排行程','生成行程','规划'))
