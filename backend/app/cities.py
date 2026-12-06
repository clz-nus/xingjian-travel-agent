"""Resolve explicit city roles and city-level transport without assuming a destination."""
import re
from .transport_geography import city_name
from fastapi import HTTPException
from .providers import amap,ProviderError
from .journeys import compare,scope

KNOWN=('杭州','上海','北京','南京','苏州','成都','广州','深圳','西安','武汉','重庆','莆田','涵江','仙游','泉州','长沙','厦门','青岛','珠海','佛山','东莞','惠州','天津','宁波','昆明','贵阳','南宁','福州','济南','郑州','合肥','哈尔滨','长春','沈阳','海口','三亚','拉萨','兰州','乌鲁木齐','石家庄','太原','南昌','无锡','大连')
CITY='(?:'+'|'.join(sorted(KNOWN,key=len,reverse=True))+')(?:市)?'

def city_roles(text):
 result={}
 pair=re.search(r'(?:从|由)\s*('+CITY+r')\s*(?:出发)?\s*(?:去往|前往|飞往|回到|返回|回|去|到)\s*('+CITY+r')',text)
 if not pair:
  pair=re.search(r'(?:从|由)\s*([\u4e00-\u9fff]{2,8}?)(?:市)?\s*(?:出发)?\s*(?:去往|前往|飞往|回到|返回|回|去|到)\s*([\u4e00-\u9fff]{2,8}?)(?:市)?(?=游玩|玩|旅游|旅行|出差|[，,。；;\s]|$)',text)
 if pair:result={'origin_city':pair[1].removesuffix('市'),'city':pair[2].removesuffix('市')}
 origin=re.search(r'(?:出发地|出发城市)(?:是|为|改为|改成|：|:)?\s*('+CITY+r')',text)
 if origin:result['origin_city']=origin[1].removesuffix('市')
 destination=re.search(r'(?:目的地|目的城市)(?:是|为|改为|改成|：|:)?\s*('+CITY+r')',text)
 if not destination:destination=re.search(r'(?:去往|前往|到|去|在)\s*('+CITY+r')(?:市)?(?:玩|旅游|游玩|旅行|出差|逛|度假)',text)
 if destination:result['city']=destination[1].removesuffix('市')
 return result

async def locate_city(city,mode='live'):
 city=city_name(city)
 if not city:raise ValueError('请先填写目的地城市')
 if mode=='demo' and city.removesuffix('市')=='杭州':
  return {'city':'杭州','name':'杭州','location':[120.1551,30.2741],'province':'浙江','source':'演示城市坐标'}
 data=await amap.request('/v3/geocode/geo',{'address':city,'city':city})
 rows=data.get('geocodes') or []
 if not rows:raise ValueError('未找到该城市，请补充完整城市名称')
 row=rows[0]
 actual=row.get('city') or (row.get('province') if city in ('北京','上海','天津','重庆') else '')
 if isinstance(actual,str) and actual and city in KNOWN and city_name(actual)!=city:raise ValueError('城市定位结果与 '+city+' 不符，请确认目的地名称')
 location=[float(v) for v in row.get('location','').split(',')]
 if len(location)!=2:raise ValueError('城市坐标暂不可用')
 return {'city':city,'name':city,'location':location,'province':row.get('province') or '', 'adcode':row.get('adcode') or '', 'source':'高德城市定位'}

async def query_arrival(state):
 from .transport_context import placement
 from datetime import date,timedelta
 p=state['profile'];request=state.get('transport_request') or {};where=placement(state,request)
 origin=city_name(request.get('origin_city') or p.get('origin_city',''));destination=city_name(request.get('destination_city') or p.get('city',''))
 if not origin or not destination:return {'available':False,'message':'填写出发城市和目的地后，可以比较动车、飞机与驾车。','options':[]}
 if origin.removesuffix('市')==destination.removesuffix('市'):return {'available':False,'message':'出发地与目的地在同一城市，可在相邻地点间比较市内交通。','options':[]}
 import asyncio
 a,b=await asyncio.gather(locate_city(origin,state['mode']),locate_city(destination,state['mode']))
 a.update(id='city-origin',category='城市中心',address='城市中心，非实际出发地址');b.update(id='city-destination',category='城市中心',address='城市中心，非实际到达地址')
 a['administrative_location']=list(a['location']);b['administrative_location']=list(b['location'])
 anchor=state['place_archive'].get(where.get('anchor_id',''))
 if anchor and where.get('position')=='after' and anchor.get('city','').removesuffix('市')==origin.removesuffix('市'):a['location']=anchor['location']
 if anchor and where.get('position')=='before' and anchor.get('city','').removesuffix('市')==destination.removesuffix('市'):b['location']=anchor['location']
 derived_date=(date.fromisoformat(p['date'])+timedelta(days=where['day']-1)).isoformat() if p.get('date') else ''
 query_date=derived_date if request.get('date_kind')=='derived' else request.get('date') or derived_date
 query_profile={**p,'origin_city':origin,'city':destination,'date':query_date,'start_time':where.get('effective_departure') or where.get('not_before') or p['start_time']}
 temp={**state,'profile':query_profile,'place_archive':{**state['place_archive'],a['id']:a,b['id']:b}}
 result=await compare(temp,a['id'],b['id'],selectable=False)
 return {**result,'endpoints':[a,b],'placement':where,'available':True,'origin_city':origin,'destination_city':destination,'date':query_date,'brief_signature':__import__('backend.app.trip_brief',fromlist=['signature']).signature(state['trip_brief']),'message':'按两座城市的中心比较，实际出发地址、车站和机场仍可调整；班次、直达可行性和票价待官方核实。'}


async def arrival_options(state):
 from .transport_choices import publish
 from .capability_client import query_arrival as query_capability
 result=await query_capability(state)
 return publish(state,result,'arrival') if result.get('available') else result

def register(app):
 from . import main as m
 @app.get('/api/v1/cities/locate')
 async def city_location(city:str,mode:str='live'):
  try:return await locate_city(city,mode)
  except (ValueError,ProviderError) as exc:raise HTTPException(422,getattr(exc,'message',str(exc))) from None
 @app.get('/api/v1/conversations/{sid}/arrival-options')
 async def city_arrival(sid:str):
  try:return await arrival_options(m.session(sid))
  except (ValueError,ProviderError) as exc:raise HTTPException(422,getattr(exc,'message',str(exc))) from None
