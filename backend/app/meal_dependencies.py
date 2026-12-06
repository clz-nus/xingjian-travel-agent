"""Keep meal suggestions attached to the current day's route, not old chat history."""
from datetime import datetime,timezone
from .capability_client import search_places
from .providers import ProviderError,distance_m
from .trip_brief import signature


def group_kind(group):
    return group.get('kind') or ('dinner' if 'dinner' in group['id'] else 'lunch')


def planned_anchor(state,group):
    day=group.get('day',1)
    from .recommendation_geography import same_city
    if group.get('requested_scope')=='city':return None
    city=group.get('city') or state['profile']['city']
    visits=[stop for stop in (state.get('plan') or {}).get('stops',[]) if stop.get('day',1)==day and stop.get('kind','visit')=='visit' and same_city(state['place_archive'].get(stop['place_id'],{}),city)]
    if group.get('anchor_policy')=='explicit' and group.get('anchor_id') in state['place_archive'] and same_city(state['place_archive'][group['anchor_id']],city):
        return state['place_archive'][group['anchor_id']]
    if not visits:
        anchor=state['place_archive'].get(group.get('anchor_id',''))
        return anchor if anchor and same_city(anchor,city) and (not state['stop_ids'] or state['stop_settings'].get(group.get('anchor_id',''),{}).get('day')==day) else None
    target=group.get('time') or ('12:00' if group_kind(group)=='lunch' else '18:00')
    before=[stop for stop in visits if stop['arrival']<target]
    after=[stop for stop in visits if stop['arrival']>=target]
    stop=(before[-1] if before else visits[0]) if group_kind(group)=='lunch' else (after[0] if after else visits[-1])
    return state['place_archive'].get(stop['place_id'])


def dependency(state,group,anchor):
    b=state['trip_brief']
    return signature({'anchor':anchor['id'] if anchor else None,'location':anchor.get('location') if anchor else None,
        'city':group.get('city') or state['profile']['city'],'scope':group.get('requested_scope'),'day':group.get('day',1),'time':group.get('time'),'query':group.get('query','餐厅'),'radius':group.get('radius_m',1500),
        'dietary':b['dietary'],'styles':b['styles'],'budget':b.get('budget_per_person'),'avoid':b.get('avoid'),'interests':b.get('interests'),'people':[b['adults'],b['seniors'],b['children'],b['pets']]})


def hide_outdated_meals(state):
    """Pure legacy repair: never display known-stale restaurants while refreshing."""
    stale=[]
    for group in state.get('meal_suggestions',[]):
        if not state.get('plan'):continue
        anchor=planned_anchor(state,group)
        same=(anchor and anchor['id']==group.get('anchor_id')) or (not anchor and group.get('search_scope')=='city')
        fingerprint=dependency(state,group,anchor)
        if same and group.get('dependency_signature') in (None,fingerprint) and group.get('status')!='stale':continue
        if group.get('status') not in ('stale','needs_anchor'):
            group['_previous_anchor_id']=group.get('anchor_id','')
        stale+=group.get('place_ids',[])
        group['place_ids']=[];group['distances']={}
        group['status']='stale' if anchor or group.get('search_scope')=='city' else 'needs_anchor'
        group['needs_refresh']=bool(anchor or group.get('search_scope')=='city')
        group['pending_anchor_id']=anchor['id'] if anchor else ''
        group['anchor_id']=anchor['id'] if anchor else ''
        group['notice']='行程已调整，附近餐厅需要按当前路线重新查询。' if anchor else '当天暂无游览地点，请先选用餐中心。'
    if stale and (state.get('last_search') or {}).get('query')=='用餐推荐':
        valid={pid for group in state['meal_suggestions'] for pid in group.get('place_ids',[])}
        state['candidate_ids']=[pid for pid in state['candidate_ids'] if pid not in set(stale)-valid]


async def refresh_meal_dependencies(state,force=False):
    notes=[]
    old_ids={pid for group in state.get('meal_suggestions',[]) for pid in group.get('place_ids',[])}
    for group in state.get('meal_suggestions',[]):
        if group.get('day',1)>state['trip_brief']['days']:
            group.update(place_ids=[],status='needs_anchor',notice='用餐所在日期已超出本次旅行，请调整日期。')
            continue
        anchor=planned_anchor(state,group)
        fp=dependency(state,group,anchor)
        same=(anchor and anchor['id']==group.get('anchor_id')) or (not anchor and group.get('search_scope')=='city')
        if not force and same and not group.get('needs_refresh') and group.get('dependency_signature') in (None,fp) and group.get('status') not in ('stale','needs_anchor','unavailable'):
            group['dependency_signature']=fp
            continue
        previous=group.get('_previous_anchor_id') or group.get('anchor_id','')
        group.update(place_ids=[],distances={},anchor_name=anchor['name'] if anchor else '',needs_refresh=False,dependency_signature=fp,anchor_id=anchor['id'] if anchor else '',pending_anchor_id='')
        group.pop('error',None)
        group.pop('_previous_anchor_id',None)
        if anchor is None and group.get('search_scope')!='city':
            group.update(status='needs_anchor',notice='当天暂无游览地点，请先选用餐中心。')
            continue
        query=group.get('query') or '餐厅'
        from .personalization import queries,personalize,relevant_candidates
        if query=='餐厅':query=queries(state['trip_brief'])[0]
        radius=group.get('radius_m',1500)
        try:
            results=await search_places(query,(anchor or {}).get('city') or group.get('city') or state['profile']['city'],state['mode'],anchor['location'] if anchor else None,radius)
            from .recommendation_geography import city_places
            from .personalization import rank_meals
            results=rank_meals(personalize(city_places(results,group.get('city') or state['profile']['city']),state['trip_brief']),anchor)
            results=[p for p in results if p['id']!=(anchor or {}).get('id') and (not anchor or distance_m(anchor['location'],p['location'])<=radius)]
            for p in relevant_candidates(results):
                meters=distance_m(anchor['location'],p['location']) if anchor else None
                if (meters is None or meters<=radius) and p['id']!=(anchor or {}).get('id'):
                    state['place_archive'][p['id']]={**p,**({'nearby_distance_m':meters,'nearby_anchor_id':anchor['id']} if anchor else {})}
                    group['place_ids'].append(p['id']);group['distances'][p['id']]=meters
            group.update(status='suggested',notice='',refreshed_at=datetime.now(timezone.utc).isoformat())
            chosen=group.get('selected_id')
            if chosen in state['stop_ids']:
                chosen_place=state['place_archive'][chosen]
                if state['stop_settings'].get(chosen,{}).get('day',1)!=group.get('day',1) or anchor and distance_m(anchor['location'],chosen_place['location'])>radius:
                    group['status']='review_required'
                    group['notice']='已选餐厅保留，但与调整后的路线或日期不匹配，请确认或更换。'
                else:group['status']='chosen'
            if anchor and previous!=anchor['id']:
                notes.append(f'第 {group.get("day",1)} 天{group["label"]}已随路线改到「{anchor["name"]}」附近，重新找到 {len(group["place_ids"])} 家候选。')
        except ProviderError as exc:
            group.update(status='unavailable',error=exc.message,notice='行程修改已保留，旧餐厅已隐藏，可重试查询。')
            notes.append(f'第 {group.get("day",1)} 天{group["label"]}的搜索中心已更新，但查询暂未完成：{exc.message}')
    if (state.get('last_search') or {}).get('query')=='用餐推荐':
        valid=[pid for group in state['meal_suggestions'] for pid in group.get('place_ids',[])]
        state['candidate_ids']=list(dict.fromkeys([pid for pid in state['candidate_ids'] if pid not in old_ids]+valid))
    if notes:state['messages'].append({'role':'assistant','engine':'餐饮同步','text':'\n'.join(notes)})
    return notes