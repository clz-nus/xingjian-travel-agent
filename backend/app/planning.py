"""Rebuild a flexible single-day timeline from persisted per-stop preferences."""
import json
import math
import time
from datetime import datetime, timedelta, date
import copy
from .trip_brief import assess_day
from .providers import get_route, ProviderError
from .journeys import timeline_endpoints, timeline_route


GROUND_ROUTE_MAX_AGE = 120


def estimate_visit(place, brief=None):
    from .transport_context import administrative
    if administrative(place):return 0,'行政区仅作为出行范围，不是游玩站点'
    category = place.get('category', '') + place.get('name', '')
    for words, minutes, reason in [
        (('餐饮', '餐厅', '美食'), 60, '预留约一小时用餐'),
        (('咖啡', '休息', '茶馆'), 40, '短暂停留与休息'),
        (('博物馆', '展览', '文化'), 120, '预留主要展区参观时间'),
        (('公园',), 90, '按散步和休息估算'),
        (('风景', '景点', '景区'), 120, '按主要区域游览估算'),
        (('街区', '步行街'), 90, '按街区慢逛估算'),
    ]:
        if any(word in category for word in words):
            if brief and brief.get('pace')=='休闲' and not any(word in category for word in ('餐','咖啡')):
                minutes=round(minutes*1.15/5)*5
            return minutes, reason + '；按地点类别与本次节奏估算，非官方统计，可修改'
    return 60, '一般地点的初步估算，可修改'


def clock(value):
    return datetime.strptime(value, '%H:%M')


def ground_route_key(state, places, ids, index, mode):
    if mode not in ('walking', 'driving', 'transit'):
        return None
    origin, target = timeline_endpoints(places, ids, index)
    fields = ('id', 'location', 'city', 'province', 'adcode', 'virtual')
    endpoints = [[point.get(field) for field in fields] for point in (origin, target)]
    return json.dumps([state['mode'], state['planning_date'], mode, endpoints], ensure_ascii=False)


async def _build_one_day(state, stop_ids=None, *, routes=None):
    routes = routes or {}
    ids = stop_ids if stop_ids is not None else state['stop_ids']
    places = {p['id']: p for p in state['places']}
    if len(ids) != len(set(ids)) or any(i not in places for i in ids):
        raise ValueError('包含未知或重复地点')
    if len(ids) > 16:
        raise ValueError('每次最多安排 16 个地点（含用餐）')
    profile = state['profile']
    start, end = clock(profile.get('start_time', '09:00')), clock(profile.get('end_time', '22:00'))
    if end <= start:
        raise ValueError('结束时间必须晚于开始时间')
    if ids:
        first=state.get('stop_settings',{}).get(ids[0],{})
        if first.get('kind') in ('origin','station','airport') and first.get('not_before'):start=min(start,clock(first['not_before']))
    cursor = start
    stops, legs, warnings = [], [], []
    total_walk = 0
    pending = False
    settings = state.get('stop_settings', {})
    for index, pid in enumerate(ids):
        place, preference = places[pid], settings.get(pid, {})
        if index:
            mode = preference.get('transport') or profile.get('transport', 'walking')
            try:
                key = ground_route_key(state, state.get('place_archive') or places, ids, index, mode)
                cached = routes.get(key)
                if cached is not None:
                    leg = copy.deepcopy(cached)
                else:
                    leg = await timeline_route(state,ids,index,mode,get_route)
                    if key is not None and not leg.get('pending'):
                        leg.update(route_key=key, route_checked_at=time.time())
                leg.pop('schedule_wait_minutes', None)
                if leg.get('scheduled_departure'):
                    scheduled=clock(leg['scheduled_departure'])
                    if cursor>scheduled:raise ProviderError('当前前序安排无法赶上 '+str(leg.get('service_number') or '')+' '+leg['scheduled_departure']+' 出发的班次，请调整或重新查询。','MISSED_SERVICE')
                    if cursor<scheduled:
                        leg['schedule_wait_minutes']=math.ceil((scheduled-cursor).total_seconds()/60)
                        cursor=scheduled
                if leg.get('pending'):pending=True
                # Round once so the displayed travel time equals timeline arithmetic.
                minutes = math.ceil(leg['duration_s'] / 60)
                leg.update(from_id=ids[index-1], to_id=pid, duration_minutes=minutes, buffer_minutes=leg.get('buffer_minutes',10))
                legs.append(leg)
                cursor += timedelta(minutes=minutes + leg['buffer_minutes'])
                if mode == 'walking':
                    total_walk += leg['distance_m']
                if mode == 'walking' and minutes > 45:
                    warnings.append(f'{places[ids[index-1]]["name"]} → {place["name"]}：步行约 {minutes} 分钟，可切换驾车或调整顺序。')
            except ProviderError as exc:
                pending = True
                warnings.append(exc.message + ' 此段耗时未知，后续时刻仅为暂排，不能视作实际到达时间。')
                legs.append({'from_id': ids[index-1], 'to_id': pid, 'points': [], 'duration_s': None,
                             'distance_m': None, 'source': '待查询', 'mode': mode, 'duration_minutes': None, 'buffer_minutes': 0})
        recommended, reason = estimate_visit(place,state.get('trip_brief'))
        minutes = preference.get('minutes') if preference.get('minutes') is not None else recommended
        earliest = preference.get('not_before')
        wait_minutes = 0
        if earliest:
            requested = clock(earliest)
            if cursor < requested:
                wait_minutes = math.ceil((requested - cursor).total_seconds() / 60)
                cursor = requested
            elif cursor > requested + timedelta(minutes=15):
                warnings.append(f'{place["name"]}：按当前路程无法在 {earliest} 到达，暂排 {cursor:%H:%M}，可换交通或调顺序。')
        arrival = cursor
        cursor += timedelta(minutes=minutes)
        stops.append({'place_id': pid, 'arrival': arrival.strftime('%H:%M'), 'departure': cursor.strftime('%H:%M'),
                      'arrival_day_offset':(arrival.date()-start.date()).days,'departure_day_offset':(cursor.date()-start.date()).days,
                      'minutes': minutes, 'suggested_minutes': recommended, 'duration_source': preference.get('source', '类别估算') if preference.get('minutes') is not None else '类别估算',
                      'duration_reason': preference.get('note') or reason, 'not_before': earliest or '', 'wait_minutes': wait_minutes,
                      'kind': preference.get('kind', 'visit'), 'transport_pending': pending})
        if not place.get('opening') and not place.get('virtual'):
            warnings.append(place['name'] + '：营业或开放时段待核实。')
    if cursor > end:
        warnings.append(f'当前安排预计到 {cursor:%H:%M}，超过期望结束时间 {end:%H:%M}；已保留你的修改，请调整停留、顺序或交通。')
    if ids:
        warnings.append('路线耗时来自地图查询；停留时长是可编辑估算。时间轴不含住处往返，每段另预留 10 分钟缓冲。')
    return {'stops': stops, 'legs': legs, 'walking_m': round(total_walk), 'start_time': start.strftime('%H:%M'),
            'finish_time': cursor.strftime('%H:%M'), 'finish_day_offset': (cursor.date() - start.date()).days,
            'warnings': list(dict.fromkeys(warnings)), 'known_cost_fen': None, 'status': 'draft',
            'transport': profile.get('transport', 'walking')}

async def build_plan(state, stop_ids=None, *, reuse_routes=False):
    ids=state['stop_ids'] if stop_ids is None else stop_ids
    known={p['id'] for p in state['places']}
    if len(ids)!=len(set(ids)) or any(pid not in known for pid in ids):
        raise ValueError('包含未知或重复地点')
    if len(ids)>64:
        raise ValueError('原型每次最多安排 64 个地点')
    brief=state.get('trip_brief') or {'days':1}
    settings=state.get('stop_settings',{})
    routes = {}
    if reuse_routes:
        now = time.time()
        for leg in (state.get('plan') or {}).get('legs', []):
            checked = leg.get('route_checked_at')
            if (leg.get('route_key') and isinstance(checked, (int, float))
                    and 0 <= now - checked < GROUND_ROUTE_MAX_AGE
                    and leg.get('duration_s') is not None and not leg.get('pending')):
                routes[leg['route_key']] = leg
    # Each day reads the same trip inputs. Timing and assessment are rebuilt from
    # fresh stop settings, even when all its routes are reusable.
    first_date = state['profile'].get('date')
    start_date = date.fromisoformat(first_date) if first_date else None
    days=[]
    for number in range(1,brief['days']+1):
        daily_ids=[pid for pid in ids if (settings.get(pid,{}).get('day') or 1)==number]
        planning_date = (start_date + timedelta(days=number-1)).isoformat() if start_date else ''
        candidate = {**state, 'stop_ids': daily_ids, 'planning_date': planning_date}
        plan=await _build_one_day(candidate,daily_ids,routes=routes)
        for stop in plan['stops']:stop['day']=number
        for leg in plan['legs']:leg['day']=number
        plan['day']=number
        plan['date']=planning_date
        # Legacy unit callers without a brief still receive the original flat plan.
        assessment_state={**state,'trip_brief':state.get('trip_brief') or __import__('backend.app.trip_brief',fromlist=['TripBrief']).TripBrief().model_dump()}
        assessment_state.setdefault('place_archive',{p['id']:p for p in state['places']})
        assessment_state['profile']={'start_time':'09:00','end_time':'22:00',**state['profile']}
        plan['assessment']=assess_day(assessment_state,plan,number)
        days.append(plan)
    active=next((p for p in days if p['day']==state.get('active_day',1)),days[0])
    return {**active,'days':days,'stops':[stop for p in days for stop in p['stops']],
            'legs':[leg for p in days for leg in p['legs']],
            'warnings':list(dict.fromkeys(w for p in days for w in p['warnings']))}
