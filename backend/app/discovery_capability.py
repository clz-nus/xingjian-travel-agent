"""Place discovery and meal candidates shared by application entry points."""
import asyncio
from dataclasses import dataclass
from datetime import datetime
import re

from .providers import ProviderError, distance_m, search_places


@dataclass
class PlaceCandidates:
    city: str
    day: int
    query: str
    anchor: dict | None
    places: list[dict]


async def discover_places(session, *, city='', day=None, query='', references=(), nearby=False,
                          search_queries=(), recommendation_only=False, searcher=search_places):
    """Return grounded candidates without changing the session or its selected stops."""
    from .recommendation_geography import anchor_for_search,city_places
    city = city or session['profile']['city']
    day = day or session['active_day']
    ref = anchor_for_search(session, city, day, references, nearby=nearby)
    if not city:
        return PlaceCandidates(city='', day=day, query=query or '景点', anchor=None, places=[])
    requested_query = query or '景点'
    query = requested_query
    from .personalization import retrieval_query
    query=retrieval_query(query,session['trip_brief'],city)
    prefix=re.escape(city.removesuffix('市')) if city else ''
    if re.fullmatch('(?:'+prefix+r'(?:市)?)?(?:市内|当地|的|周边|旅游|游玩|推荐|热门|好玩|适合散步的)*景点(?:推荐)?',query):query='景点'
    queries=list(dict.fromkeys(search_queries or [query]))[:2]
    async def retrieve(q):return await searcher(q,city,session['mode'],ref['location'] if ref else None,5000 if recommendation_only else 1500)
    batches=await asyncio.gather(*(retrieve(q) for q in queries),return_exceptions=True)
    found=[]
    for search_query,batch in zip(queries,batches):
        if isinstance(batch,Exception):continue
        found.extend({**p,'discovery_queries':[search_query]} for p in batch)
    if not found and batches and isinstance(batches[0],Exception):raise batches[0]
    merged={}
    for p in found:
        existing=merged.get(p['id'])
        if existing:existing['discovery_queries']=list(dict.fromkeys(existing.get('discovery_queries',[])+p.get('discovery_queries',[])))
        else:merged[p['id']]=p
    found=city_places(list(merged.values()),city)

    if query in ('景点','公园','自然景点'):
        found=[p for p in found if not re.search(r'售票处|停车场|出入口|卫生间|检票处|便利店',p.get('name',''))]
    from .personalization import personalize,collapse_places
    if query in ('景点','公园','自然景点','博物馆'):found=collapse_places(found)
    found=personalize(found,session['trip_brief'])
    return PlaceCandidates(city, day, requested_query, ref, found)


async def find_meals(s, requests, refs, *, searcher=search_places):
    groups,found,notes=[],[],[]
    for meal in requests:
        label='午餐' if meal.kind=='lunch' else '晚餐'
        day=meal.day or s.get('active_day',1)
        if day>s['trip_brief']['days']:raise ValueError('用餐安排超出本次旅行天数')
        group_id=meal.kind if day==1 else f'day{day}-{meal.kind}'
        if meal.comparison and meal.anchor_id:group_id+='@'+meal.anchor_id
        target=meal.time or ('12:00' if meal.kind=='lunch' else '18:00')
        datetime.strptime(target,'%H:%M')
        from .recommendation_geography import same_city,city_places
        city=meal.city or (s['place_archive'].get(meal.anchor_id,{}) if meal.anchor_policy=='explicit' else {}).get('city') or s['profile']['city']
        visits=[stop for stop in (s.get('plan') or {}).get('stops',[]) if stop.get('kind','visit')=='visit' and stop.get('day',1)==day and same_city(s['place_archive'].get(stop['place_id'],{}),city)]
        anchor=s['place_archive'].get(meal.anchor_id) if meal.anchor_policy=='explicit' else None
        if anchor and not same_city(anchor,city):anchor=None
        if anchor is None and visits:
            # Lunch after the last morning visit; dinner before the first evening visit.
            before=[stop for stop in visits if stop['arrival']<target]
            after=[stop for stop in visits if stop['arrival']>=target]
            stop=(before[-1] if before else visits[0]) if meal.kind=='lunch' else (after[0] if after else visits[-1])
            anchor=s['place_archive'].get(stop['place_id'])
        if anchor is None:
            anchor=next((s['place_archive'][pid] for pid in refs+[pid for pid in s['stop_ids'] if s['stop_settings'].get(pid,{}).get('day',1)==day] if pid in s['place_archive'] and same_city(s['place_archive'][pid],city)),None)
        if meal.search_scope=='city':anchor=None
        group={'id':group_id,'kind':meal.kind,'day':day,'label':label,'time':target,'anchor_name':anchor['name'] if anchor else '', 'anchor_id':anchor['id'] if anchor else '','search_scope':'around' if anchor else 'city','city':city,'requested_scope':meal.search_scope,'place_ids':[],
               'distances':{},'comparison':meal.comparison,'radius_m':meal.radius_m,'query':meal.query,'status':'suggested','anchor_policy':'explicit' if meal.anchor_policy=='explicit' or anchor and anchor['id'] in refs else 'auto'}
        try:
            from .personalization import queries,personalize,relevant_candidates
            effective_query=queries(s['trip_brief'])[0] if meal.query=='餐厅' or not re.search(r'餐|饭|小吃|咖啡|美食|清真|素食|面|粥|菜',meal.query) else meal.query
            results=await searcher(effective_query,(anchor or {}).get('city') or city,s['mode'],anchor['location'] if anchor else None,meal.radius_m)
            if not results and effective_query!='餐厅' and not re.search(r'素|清真|过敏|麸质',s['trip_brief'].get('dietary','')):
                results=await searcher('餐厅',(anchor or {}).get('city') or city,s['mode'],anchor['location'] if anchor else None,meal.radius_m)
                notes.append('严格关键词未找到候选，已在同一距离范围比较附近餐厅，具体菜品仍需核实饮食要求。')
            results=personalize(city_places(results,city),s['trip_brief'])
            from .personalization import rank_meals
            results=rank_meals(results,anchor)
            results=[p for p in results if p['id']!=(anchor or {}).get('id') and (not anchor or distance_m(anchor['location'],p['location'])<=meal.radius_m)]
            for p in relevant_candidates(results):
                meters=distance_m(anchor['location'],p['location']) if anchor else None
                if meters is None or meters<=meal.radius_m:
                    p={**p,**({'nearby_distance_m':meters,'nearby_anchor_id':anchor['id']} if anchor else {})}
                    found.append(p)
                    group['place_ids'].append(p['id']);group['distances'][p['id']]=meters
                    s['place_archive'][p['id']]=p
            notes.append(f'第 {day} 天{label}：'+(f'围绕「{anchor["name"]}」{meal.radius_m}米内' if anchor else f'在{city}市域内')+f'找到 {len(group["place_ids"])} 家候选；选择后才加入。')
        except ProviderError as exc:
            group['status']='unavailable'
            group['error']=exc.message
            notes.append(f'第 {day} 天{label}查询失败：{exc.message} 其他时间修改已保留，可以重试。')
        groups.append(group)
    from .meal_dependencies import dependency
    for group in groups:
        anchor=s['place_archive'].get(group['anchor_id'])
        group['dependency_signature']=dependency(s,group,anchor)
    ids=[g['id'] for g in groups]
    s['meal_result_ids']=list(dict.fromkeys((s.get('meal_result_ids',[]) if s.get('_collect_meals') else [])+ids))
    kinds={g['id'] for g in groups}
    s['meal_suggestions']=[g for g in s['meal_suggestions'] if g['id'] not in kinds]+groups
    comparative=[g for g in s['meal_suggestions'] if g.get('comparison') and g['id'] in s['meal_result_ids']]
    if comparative:
        for group in comparative:
            peers=[g for g in comparative if g.get('day',1)==group.get('day',1) and g['kind']==group['kind']]
            anchors=list(dict.fromkeys(g['anchor_id'] for g in peers))
            if len(anchors)>1:
                from .place_comparison import publish_comparison
                publish_comparison(s,anchors,group.get('day',1),group['kind'])
                break
    if groups:
        s['candidate_ids']=list(dict.fromkeys(pid for g in s['meal_suggestions'] if g.get('status') in ('suggested','chosen') and g['id'] in s['meal_result_ids'] for pid in g['place_ids']))
        s['last_search']={'query':'用餐推荐','city':groups[0]['city'],'near':groups[0]['anchor_id']}
    return found,notes
