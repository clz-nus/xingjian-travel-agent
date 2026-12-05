"""Portable trip exports and immutable archive snapshots."""
import json
from datetime import datetime,timezone
from urllib.parse import quote


def portable(state):
    keys=('profile','trip_brief','stop_ids','stop_settings','place_archive','plan','meal_suggestions','planning_notes','archive_references','weather','transport_request','applied_arrivals')
    return {'format':'xingjian-trip','version':1,'exported_at':datetime.now(timezone.utc).isoformat(),
            **{key:state.get(key) for key in keys}}


def markdown(state):
    p,b=state['profile'],state['trip_brief']
    lines=[f'# {p["city"]} · {b["days"]} 天游记计划','',f'出发日期：{p.get("date") or "待定"}',
           f'同行：成人 {b["adults"]}，老人 {b["seniors"]}，儿童 {b["children"]}，宠物 {b["pets"]}',
           '风格：'+('、'.join(b['styles']) or '待定'),'目的：'+('、'.join(b['purposes']) or '待定'),
           f'预算参考：{b["budget_per_person"] if b["budget_per_person"] is not None else "待定"} 元 / 人','']
    for day in (state.get('plan') or {}).get('days',[]):
        lines += [f'## 第 {day["day"]} 天 · {day.get("date") or "日期待定"}','',day['assessment']['summary'],'']
        if day['assessment']['needs_confirmation']:lines+=['**当天负荷偏高，尚待确认。**','']
        for stop in day['stops']:
            place=state['place_archive'][stop['place_id']]
            from .transport_context import administrative
            if administrative(place):continue
            lines += [f'### {stop["arrival"]}–{stop["departure"]} {place["name"]}',
                      f'- 停留：{stop["minutes"]} 分钟（{stop.get("duration_source","估算")}）',
                      '- 地址：'+(place.get('address') or '待核实'),'- 介绍：'+(place.get('description') or '待补充'),
                      '- 门票：'+(place.get('ticket_price') or '待核实')]
            if place.get('description_url'):lines+=['- 介绍来源：'+place['description_url']]
            if place.get('ticket_url'):lines+=['- 门票参考来源：'+place['ticket_url']]
            for leg in day['legs']:
                if leg['to_id']==stop['place_id']:
                    lines+=[f'- 前段交通：{leg.get("mode")}，约 {leg.get("duration_minutes") if leg.get("duration_minutes") is not None else "待查询"} 分钟，另留 {leg.get("buffer_minutes",10)} 分钟缓冲；来源：{leg["source"]}']
            lines+=['']
        for leg in day['legs']:
            from .transport_context import administrative
            a=state['place_archive'].get(leg['from_id'],{});z=state['place_archive'].get(leg['to_id'],{})
            if (administrative(a) or administrative(z)) and leg.get('duration_s')!=0:lines += ['- 交通范围衔接：'+a.get('name','')+' → '+z.get('name','')+'，约 '+str(leg.get('duration_minutes') if leg.get('duration_minutes') is not None else '待核实')+' 分钟']
        for note in day['warnings']:lines+=['- 待核实 / 提醒：'+note]
        forecast=next((item for item in state.get('weather',{}).get('days',[]) if item['day']==day['day']),None)
        if forecast:
            lines+=['','天气：'+(f'{forecast["description"]} {forecast.get("temperature_min")}–{forecast.get("temperature_max")}℃' if forecast.get('available') else forecast.get('message','天气暂不可用'))]
            lines+=['- '+tip for tip in forecast.get('advice',[])]
    lines+=['','天气、票价与路线均为参考，出发前请复查官方信息。']
    return '\n'.join(lines)+'\n'


def attachment_name(city,extension):
    return "attachment; filename*=UTF-8''"+quote(city+'-旅行计划.'+extension)