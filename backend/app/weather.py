"""Dated forecast, never substitute fabricated weather outside the forecast horizon."""
from datetime import datetime,timezone,timedelta,date
import time
import httpx
from .providers import amap,ProviderError
from .geography import gcj_to_wgs

_cache={}

def weather_text(code):
    if code==0:return '晴'
    if code in (1,2,3):return '晴间多云' if code<3 else '多云'
    if code in (45,48):return '雾'
    if code in (51,53,55,56,57):return '毛毛雨'
    if code in (61,63,65,66,67,80,81,82):return '有雨'
    if code in (71,73,75,77,85,86):return '降雪'
    if code in (95,96,99):return '雷雨'
    return '天气待核实'


def advice(forecast,brief):
    result=[]
    if forecast.get('precipitation_probability',0)>=50 or forecast.get('code') in (61,63,65,80,81,82,95,96,99):
        result.append('有降水风险，可将博物馆或室内活动作为替代，携带雨具。')
    if forecast.get('temperature_max',0)>=30:
        result.append('午后偏热，减少曝晒时段的户外步行，安排补水与休息。')
    if forecast.get('temperature_min',20)<=8:
        result.append('早晚偏冷，注意保暖并预留室内休息。')
    if forecast.get('wind_max',0)>=30:
        result.append('风力偏大，滨海与高处活动需关注临近预警。')
    if brief.get('seniors') or brief.get('children'):
        result.append('同行有老人或儿童，注意温差并提高休息频率。')
    if brief.get('pets'):
        result.append('带宠物前核实各地点准入规定，雨天准备清洁用品。')
    return result or ['可保留室外活动安排，仍请在出发前复查当地预报与预警。']


async def trip_weather(state):
    profile,brief=state['profile'],state['trip_brief']
    start=profile.get('date')
    result={'source':'Open-Meteo','source_url':'https://open-meteo.com/','fetched_at':datetime.now(timezone.utc).isoformat(),'city':profile['city'],'days':[]}
    if not profile.get('city'):
        result['days']=[{'day':i+1,'date':(date.fromisoformat(start)+timedelta(days=i)).isoformat(),'available':False,'message':'填写目的地后显示天气。'} for i in range(brief['days'])] if start else []
        result['message']='填写目的地后显示天气。'
        return result
    if not start:
        result['message']='选择出发日期后显示各天天气。'
        return result
    today=datetime.now(timezone(timedelta(hours=8))).date()
    requested=[date.fromisoformat(start)+timedelta(days=i) for i in range(brief['days'])]
    for i,day in enumerate(requested,1):
        result['days'].append({'day':i,'date':day.isoformat(),'available':False,'message':'尚未进入最长 16 天预报范围，请临近出行再查。' if day>today+timedelta(days=15) else '历史日期不提供预期天气。' if day<today else '天气暂未获取。'})
    if state['mode']=='demo':
        result['message']='演示模式不展示模拟天气，切换真实模式后查询。'
        return result
    eligible=[d for d in requested if today<=d<=today+timedelta(days=15)]
    if not eligible:return result
    try:
        p=next((state['place_archive'][pid] for pid in state['stop_ids'] if pid in state['place_archive'] and state['place_archive'][pid].get('city','').removesuffix('市')==profile['city'].removesuffix('市')),None)
        if p:
            lon,lat=p['location']
        else:
            data=await amap.request('/v3/geocode/geo',{'address':profile['city'],'city':profile['city']})
            coordinates=(data.get('geocodes') or [{}])[0].get('location','')
            lon,lat=map(float,coordinates.split(','))
        lon,lat=gcj_to_wgs(lon,lat)
        key=(round(lat,2),round(lon,2))
        cached=_cache.get(key)
        if cached and time.monotonic()-cached[0]<1800:
            data=cached[1]
            result["fetched_at"]=cached[2]
        else:
            async with httpx.AsyncClient(timeout=10) as client:
                response=await client.get('https://api.open-meteo.com/v1/forecast',params={'latitude':lat,'longitude':lon,'timezone':'Asia/Shanghai','forecast_days':16,
                    'daily':'weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max'})
                response.raise_for_status()
                data=response.json()
            _cache[key]=(time.monotonic(),data,result["fetched_at"])
            if len(_cache)>64:_cache.pop(next(iter(_cache)))
        daily=data.get('daily') or {}
        dates=daily.get('time') or []
        for item in result['days']:
            if item['date'] not in dates:continue
            i=dates.index(item['date'])
            def field(name):
                values=daily.get(name) or []
                return values[i] if i<len(values) else None
            code=field('weather_code')
            if code is None:continue
            item.update(available=True,description=weather_text(code),code=code,temperature_max=field('temperature_2m_max'),temperature_min=field('temperature_2m_min'),
                        precipitation_probability=field('precipitation_probability_max'),wind_max=field('wind_speed_10m_max'),message='')
            item['advice']=advice({k:(v if v is not None else 0) for k,v in item.items()},brief)
        result['location_note']='按目的地附近网格估算，不代表景区入口实况；出发前需复查当地预警。'
    except (ProviderError,httpx.HTTPError,ValueError,KeyError,TypeError):
        result['message']='天气服务暂不可用，行程修改已保存，可稍后刷新天气。'
    return result