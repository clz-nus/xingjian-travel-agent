import asyncio
import hashlib
import math
import time
from datetime import datetime, timezone
import httpx
from .config import present, setting

class ProviderError(Exception):
    def __init__(self, message, code="PROVIDER_ERROR"):
        self.message, self.code = message, code
        super().__init__(message)

DEMO = [
    ("westlake", "西湖湖滨", 120.1568, 30.2500, "景点", "湖边漫步与休闲", 75),
    ("museum", "浙江省博物馆（孤山馆区）", 120.1408, 30.2528, "文化", "人文展览与建筑", 90),
    ("park", "太子湾公园", 120.1326, 30.2258, "公园", "自然风景与摄影", 60),
    ("dinner", "湖滨晚餐示例店", 120.1695, 30.2359, "餐饮", "演示餐饮点，非真实商户", 60),
    ("food", "湖滨午餐示例店", 120.1608, 30.2530, "餐饮", "演示餐饮点，非真实商户", 60),
    ("tea", "湖边休息示例点", 120.1524, 30.2518, "休息", "演示休息点，设施待核实", 30),
    ("street", "河坊街", 120.1705, 30.2349, "街区", "城市漫游与美食", 75),
]

def demo_places():
    return [{"id": "demo:" + pid, "name": name, "location": [x, y], "category": cat, "address": text,
             "city": "杭州", "source": "演示数据", "coordinate_system": "GCJ02", "cost": None,
             "rating": None, "suggested_minutes": minutes, "opening": None,
             "fetched_at": datetime.now(timezone.utc).isoformat()} for pid,name,x,y,cat,text,minutes in DEMO]


def safe_url(value):
    return value if isinstance(value,str) and value.startswith(('https://','http://')) else ''


def distance_m(a,b):
    lat=math.radians((a[1]+b[1])/2)
    return round(math.hypot((a[0]-b[0])*111320*math.cos(lat),(a[1]-b[1])*111320))


def parse_place(raw,city):
    try:
        coords=[float(v) for v in raw['location'].split(',')]
        if len(coords)!=2 or not all(math.isfinite(v) for v in coords):
            return None
        pid,name=raw['id'],raw['name']
    except (KeyError,ValueError,TypeError):
        return None
    business=raw.get('business') if isinstance(raw.get('business'),dict) else {}
    photos=[]
    for photo in (raw.get('photos') or []) if isinstance(raw.get('photos'),list) else []:
        if isinstance(photo,dict) and safe_url(photo.get('url')):
            photos.append({'url':photo['url'],'title':photo.get('title') or name,'source':'高德地图','source_url':'https://www.amap.com/detail/'+pid})
    full_category=raw.get('type') or '地点'
    actual_city=raw.get('cityname') or city
    address=raw.get('address') if isinstance(raw.get('address'),str) else ''
    tag=business.get('tag') if isinstance(business.get('tag'),str) else ''
    return {'id':'amap:'+pid,'name':name,'location':coords,'category':full_category,'address':address,'city':actual_city,'province':raw.get('pname') or '', 'adcode':raw.get('adcode') or '',
            'type_code':raw.get('typecode') or '', 'source':'高德地图','coordinate_system':'GCJ02','rating':business.get('rating') or None,'cost':business.get('cost') or None,
            'opening':business.get('opentime_today') or business.get('opentime_week') or None,
            'description':f'{name}位于{actual_city}{address}，地点类型：{full_category.replace(";"," / ")}。'+(f'商户标签：{tag}。' if tag else ''),
            'description_source':'高德地点资料整理','photos':photos[:6],'ticket_price':None,'ticket_source':None,
            'phone':business.get('tel') or '', 'detail_url':'https://www.amap.com/detail/'+pid,
            'fetched_at':datetime.now(timezone.utc).isoformat()}

class Amap:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.last = 0.0
        self.cache = {}
        self.inflight = {}
        self.slots = asyncio.Semaphore(3)

    async def request(self, path, params):
        if not present("AMAP_WEB_SERVICE_KEY"):
            raise ProviderError("尚未配置高德 Web服务 Key", "PROVIDER_NOT_CONFIGURED")
        cachekey = path + repr(sorted(params.items()))
        cached = self.cache.get(cachekey)
        if cached and time.monotonic() - cached[0] < 120:
            return cached[1]
        previous=self.inflight.get(cachekey)
        async def fetch():
            async with self.slots:
                # Limit launch rate, not the entire network round trip.
                async with self.lock:
                    await asyncio.sleep(max(0, .38 - (time.monotonic() - self.last)))
                    self.last = time.monotonic()
                try:
                    async with httpx.AsyncClient(timeout=12) as client:
                        response = await client.get("https://restapi.amap.com" + path,
                                                    params={**params, "key": setting("AMAP_WEB_SERVICE_KEY")})
                        response.raise_for_status()
                        return response.json()
                except (httpx.HTTPError, ValueError):
                    raise ProviderError("高德查询未完成，请检查网络后重试。", "PROVIDER_UNAVAILABLE") from None
        task=previous if previous is not None and not previous.done() else asyncio.create_task(fetch());self.inflight[cachekey]=task
        try:data=await asyncio.shield(task)
        finally:
            if task.done() and self.inflight.get(cachekey) is task:self.inflight.pop(cachekey,None)
        if data.get("status") != "1":
            code = str(data.get("infocode", "unknown"))
            raise ProviderError("高德拒绝了查询（错误码 " + code + "），请检查 Key 类型、权限或额度。", code)
        self.cache[cachekey] = time.monotonic(), data
        if len(self.cache) > 256:
            self.cache.pop(next(iter(self.cache)))
        return data

    async def search(self, query, city, near=None, radius=1500):
        params = {"keywords": query, "page_size": 20, "show_fields": "business,photos"}
        if query in ("景点","公园","自然景点","风景名胜"):params["types"]="110000"
        elif query in ("餐厅","美食"):params["types"]="050000"
        if near:
            path = "/v5/place/around"
            params.update(location=",".join(map(str, near)), radius=radius, sortrule="distance")
        else:
            path = "/v5/place/text"
            params.update(region=city, city_limit="true")
        data = await self.request(path, params)
        return [{**place,'provider_search_rank':i+1,'provider_search_scope':'nearby' if near else 'city'} for i,raw in enumerate(data.get('pois', [])) if (place := parse_place(raw,city))]

    async def detail(self, pid, city):
        data = await self.request('/v5/place/detail', {'id': pid.removeprefix('amap:'), 'show_fields': 'business,photos'})
        return next((place for raw in data.get('pois',[]) if (place := parse_place(raw, city))), None)

    async def route(self, start, end, mode):
        params = {"origin": ",".join(map(str,start)), "destination": ",".join(map(str,end)),
                  "show_fields": "cost,polyline"}
        path = "/v5/direction/" + ("driving" if mode == "driving" else "walking")
        data = await self.request(path, params)
        paths = data.get("route", {}).get("paths") or []
        if not paths:
            raise ProviderError("这两个地点之间未找到可用路线。", "NO_ROUTE")
        route = paths[0]
        duration = (route.get("cost") or {}).get("duration") or route.get("duration")
        if duration is None:
            raise ProviderError("路线未返回耗时，无法核算时间。", "INCOMPLETE_ROUTE")
        points = []
        for step in route.get("steps", []):
            for pair in (step.get("polyline") or "").split(";"):
                try:
                    point = [float(v) for v in pair.split(",")]
                    if len(point) == 2:
                        points.append(point)
                except ValueError:
                    pass
        return {"distance_m": float(route["distance"]), "duration_s": float(duration),
                "points": points, "mode": mode, "source": "高德地图估算", "coordinate_system": "GCJ02"}

amap = Amap()

async def search_places(query, city, mode, near=None, radius=1500):
    if mode == "live":
        return await amap.search(query, city, near, radius)
    if city not in ("杭州", "杭州市"):
        raise ProviderError("演示数据只覆盖杭州，请切换真实模式查询其他城市。", "DEMO_CITY")
    all_places = demo_places()
    if any(w in query for w in ("餐", "美食", "吃")):
        return [p for p in all_places if p["id"] in ("demo:food", "demo:dinner")]
    if any(w in query for w in ("休息", "茶", "咖啡")):
        return [p for p in all_places if p["id"] == "demo:tea"]
    return all_places

async def get_route(start, end, transport, mode):
    if mode == "live":
        return await amap.route(start, end, transport)
    x1,y1 = start
    x2,y2 = end
    meters = math.hypot((x2-x1)*96000, (y2-y1)*111000)*1.25
    return {"distance_m": round(meters), "duration_s": round(meters/(7 if transport=="driving" else 1)),
            "points": [start,end], "mode": transport, "source": "演示估算·示意连线", "coordinate_system": "GCJ02"}
