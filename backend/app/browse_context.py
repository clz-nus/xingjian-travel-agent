"""Read-only map browsing; commit trusted POIs only when the user edits the trip."""
import asyncio
import time
import uuid
from .providers import search_places,ProviderError
from .place_details import enrich_place

contexts={}


def context_for(state,token):
    ctx=contexts.get(token)
    if ctx is None or ctx['sid']!=state['id'] or ctx.get('branch_id','')!=state.get('branch_id','') or time.monotonic()-ctx['created']>1800:
        raise ValueError('当前地点预览已过期，请重新选择地点')
    return ctx


def hydrate(state,token,ids=None,neighbors=False):
    if not token:return
    ctx=context_for(state,token)
    chosen=set(ids or [])
    for place in ctx['places']:
        if neighbors or place['id'] in chosen or place['id']==ctx['anchor_id'] and place['id'] in state['place_archive']:
            state['place_archive'][place['id']]=place
    if neighbors:
        state['nearby_recommendations']={'anchor_id':ctx['anchor_id'],'groups':ctx['groups'],'notes':ctx['notes']}


async def browse(state,pid,previous_token=''):
    places=dict(state['place_archive'])
    if previous_token:
        try:places.update({p['id']:p for p in context_for(state,previous_token)['places']})
        except ValueError:pass
    if pid not in places:raise ValueError('地点不存在，请重新选择')
    original=places[pid]
    groups,found,notes={},[],[]
    brief=state['trip_brief']
    async def details():return original if original.get('details_loaded') else await enrich_place(original,state['mode'])
    async def nearby():
        if original.get('virtual'):
            notes.append('自由节点没有独立地点，可选择前后实际地点查看周边。')
            return
        if not brief['auto_recommendations']:return
        if brief['pets']:notes.append('宠物准入尚未核实，请向场所确认。')
        if brief['accessibility']:notes.append('无障碍条件尚未核实，请向场所确认。')
        from .personalization import queries,personalize,relevant_candidates
        food,sights=queries(brief)
        for kind,query in [('food',food),('sights',sights)]:
            try:
                results=await search_places(query,original.get('city') or state['profile']['city'],state['mode'],original['location'],1500)
                results=relevant_candidates(personalize([p for p in results if p['id']!=pid],brief))
                groups[kind]=[p['id'] for p in results]
                found.extend(results)
            except ProviderError as exc:
                groups[kind]=[]
                notes.append(exc.message)
    result=await asyncio.gather(details(),nearby(),return_exceptions=True)
    place=result[0] if isinstance(result[0],dict) else original
    if isinstance(result[0],Exception):notes.append('地点资料暂未加载，已有信息仍可查看。')
    if isinstance(result[1],Exception):notes.append('附近推荐暂不可用，可以稍后重试。')
    token=str(uuid.uuid4())
    record={'sid':state['id'],'branch_id':state.get('branch_id',''),'created':time.monotonic(),'anchor_id':pid,'place':place,'places':[place,*found],'groups':groups,'notes':notes}
    contexts[token]=record
    if len(contexts)>128:contexts.pop(next(iter(contexts)))
    return {key:value for key,value in record.items() if key not in ('created','sid')}|{'context_token':token,'session_id':state['id'],'day':state['active_day']}