"""Shared transport comparison and explicit selection for the workspace."""
from . import capability_client, journeys
from .transport_choices import apply_selected, publish


async def compare_arrival(session, request=None):
    """Query candidates and attach them to the turn, leaving scheduled stops alone."""
    effective_request = request or session.get('transport_request')
    if effective_request and not 1 <= effective_request['day'] <= session['trip_brief']['days']:
        raise ValueError('交通目标天超出行程，请先扩展天数，不能截断为当前天。')
    query_session = {**session}
    if effective_request:
        query_session.update(transport_request=effective_request, active_day=effective_request['day'])
        if session.get('plan'):
            query_session['plan'] = await capability_client.calculate_plan(query_session, reuse_routes=True)
    result = await capability_client.query_arrival(query_session)
    if effective_request:
        session.update(transport_request=effective_request, active_day=query_session['active_day'])
        if session.get('plan'):
            session['plan'] = query_session['plan']
    if result.get('available'):
        result = publish(session, result, 'arrival')
    session['arrival_options'] = result
    return result


def describe_arrival(result, day):
    if not result.get('available'):
        return result.get('message', '请补充出发地和目的地')
    where=result.get('placement',{});location=('「'+where.get('anchor_name','')+'」'+('之后' if where.get('position')=='after' else '之前')) if where.get('anchor_name') else ('当天开头' if where.get('position')=='start' else '当天末尾')
    lines=[f'这段交通将安排在第 {where.get("day",day)} 天 · {location}'+(' · 不早于 '+where['not_before'] if where.get('not_before') else ''),f'{result["origin_city"]} → {result["destination_city"]}，建议比较以下出行方式：']
    if where.get('warning'):lines.append(where['warning'])
    for index, option in enumerate(result['options'], 1):
        if not option.get('available'):continue
        route=option.get('route') or {}
        service=option.get('selected_service')
        if service:
            price=service.get('price')
            detail=f"{service['date']} {service['departure_time']}—{service['arrival_time']} · {service['duration_minutes']} 分钟"+(' · 参考票价 ¥'+str(price) if price is not None else ' · 票价待核实')
        else:detail=('干线暂估 '+'–'.join(map(str,option['duration_range']))+' 分钟，班次与票价待核实') if option.get('pending') else ('地图估算约 '+str(route.get('duration_minutes','待查'))+' 分钟')
        if option.get('total_duration_range'):detail+='；含接驳 / 等候全程暂估 '+'–'.join(map(str,option['total_duration_range']))+' 分钟'
        lines.append('• 方案 '+str(option.get('number',index))+' · '+option.get('label',option['mode'])+'：'+detail+('；结合本次偏好优先比较' if option.get('recommended') else ''))
        lines.extend('  '+note for note in option.get('notes',[]) if any(w in note for w in ('长时间驾车','周边城市机场','携宠限制','无障碍')))
    if result.get('ticket_query',{}).get('message'):lines.append(result['ticket_query']['message'])
    lines.append('可在交通页查看车站 / 机场组合与官方入口；出发城市不会作为游玩目的地。')
    return '\n'.join(lines)


async def handle_leg_action(session, action):
    """Only a selected option can enter the itinerary through this entry point."""
    if action.get('action') in ('select', 'apply'):
        if not action.get('option_id'):
            raise ValueError(action.get('message') or '请先查询并选定交通方案')
        await apply_selected(session, action['option_id'], record_message=False)
        selected = session.get('last_applied_transport', {})
        return (f'已应用「{selected.get("label", "所选交通方案")}」，'
                f'第 {session["active_day"]} 天的接驳、等候与行程时间已同步。'
                + selected.get('warning', ''))
    if action.get('action') == 'compare':
        result = await capability_client.compare_leg(session, action['from_id'], action['to_id'])
        journeys.record_comparison(session, publish(session, result))
    else:
        await journeys.apply_journey(session, action)
    return '已查询此段交通方案，请按卡片编号选择或点击应用。'
