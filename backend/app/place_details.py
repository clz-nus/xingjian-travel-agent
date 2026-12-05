"""On-demand place context; missing external content must never block planning."""
import re
import json
from pathlib import Path
from datetime import datetime, timezone, timedelta, date
from urllib.parse import quote
import httpx
from .providers import amap, ProviderError, distance_m, safe_url


def reading_links(place):
    term=quote(place.get('city','')+' '+place['name']+' 游玩攻略 门票 官网')
    return [
        {'title':'查找游玩攻略与官方票价','url':'https://www.bing.com/search?q='+term,'kind':'search'},
        {'title':'查看高德地点详情','url':place.get('detail_url') or 'https://www.amap.com/search?query='+quote(place['name']),'kind':'map'}]


def reviewed_context(place):
    """Small reviewed starter catalog; exact name, city and coordinates prevent false matches."""
    path=Path(__file__).parent/'resources'/'place_guides.json'
    try:
        entries=json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):
        return None
    for entry in entries:
        if place.get('city','').removesuffix('市')!=entry['city'] or place['name'] not in entry['names']:
            continue
        if distance_m(place['location'],entry['location'])>3000:
            continue
        result={key:entry[key] for key in ('description','description_source','description_url','ticket_price','ticket_source','ticket_url')}
        checked=date.fromisoformat(entry['checked_at'])
        today=datetime.now(timezone(timedelta(hours=8))).date()
        result['ticket_checked_at']=entry['checked_at']
        result['guide_title']=entry['guide_title']
        if (today-checked).days>30:
            result['ticket_price']=None
            result['ticket_source']='资料已超过 30 天，请重新核实原文'
        return result
    return None


async def enrich_place(place, mode):
    result=dict(place)
    notes=[]
    if mode=='live' and place['id'].startswith('amap:'):
        try:
            fresh=await amap.detail(place['id'],place.get('city',''))
            if fresh:
                result.update(fresh)
        except ProviderError as exc:
            notes.append(exc.message+' 保留已有资料。')
    result.setdefault('description',place.get('address') or '暂未获取到地点介绍。')
    result.setdefault('description_source',place.get('source','待核实'))
    result.setdefault('photos',[])
    result.setdefault('ticket_price',None)
    result.setdefault('ticket_source',None)
    result['reading_links']=reading_links(result)
    # Public Wikipedia API needs no additional key. Only use exact nearby matches.
    if mode=='live':
        name=re.sub(r'[（(].*?[）)]','',result['name'])
        city=result.get('city','').removesuffix('市')
        short=name.removeprefix(city)
        try:
            async with httpx.AsyncClient(timeout=4,headers={'User-Agent':'TravelAgentLocalPrototype/0.3 (place-context)'}) as client:
                response=await client.get('https://zh.wikipedia.org/w/api.php',params={
                    'action':'query','format':'json','formatversion':2,'generator':'search','gsrsearch':name,
                    'gsrlimit':3,'prop':'extracts|pageimages|info|coordinates','exintro':1,'explaintext':1,
                    'exchars':700,'piprop':'thumbnail','pithumbsize':700,'inprop':'url','redirects':1,'converttitles':1})
                response.raise_for_status()
                for page in response.json().get('query',{}).get('pages',[]):
                    title=page.get('title','')
                    coordinates=page.get('coordinates') or []
                    if not short or short not in title or not coordinates:
                        continue
                    point=[coordinates[0]['lon'],coordinates[0]['lat']]
                    if distance_m(point,result['location'])>5000:
                        continue
                    url=page.get('fullurl','')
                    if page.get('extract') and safe_url(url):
                        result.update(description=page['extract'],description_source='维基百科（CC BY-SA，参见原文）',description_url=url)
                    photo=(page.get('thumbnail') or {}).get('source')
                    if safe_url(photo):
                        result['photos']=[*result['photos'],{'url':photo,'title':title,'source':'维基百科 / Wikimedia，授权见原文','source_url':url}][:6]
                    break
        except (httpx.HTTPError,ValueError,KeyError,TypeError):
            notes.append('未获取到匹配的百科介绍；可通过攻略入口查看其他资料。')
    reviewed=reviewed_context(result) if mode=='live' else None
    if reviewed:
        result.update(reviewed)
        result['reading_links'].insert(0,{'title':reviewed['guide_title'],'url':reviewed['description_url'],'kind':'official'})
        result['reading_links'].append({'title':'查看门票参考来源','url':reviewed['ticket_url'],'kind':'reference'})
    result['detail_notes']=notes
    result['details_loaded']=True
    return result