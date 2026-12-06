"""Optional local MCP gateway to Xingjian's read-only travel capabilities."""
from datetime import date
import os
from typing import Annotated, Literal
from uuid import uuid4

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, StringConstraints

from .discovery_capability import discover_places
from .journeys import compare, scope
from .planning import build_plan
from .state import Profile
from .trip_brief import TripBrief


server = FastMCP(
    'Xingjian Travel',
    instructions='地点、交通和时间轴工具仅凭本次输入计算候选或预览。返回结果带有数据来源。',
)
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True)

City = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
SearchQuery = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
# String constraints are explicit so MCP clients can discover the expected shape.
Name = Annotated[str, Field(min_length=1, max_length=120)]
Clock = Annotated[str, Field(pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')]
Day = Annotated[int, Field(ge=1, le=14)]
GroundMode = Literal['walking', 'driving', 'transit']
TravelMode = Literal['walking', 'driving', 'transit', 'rail', 'flight']
Location = tuple[Annotated[float, Field(ge=-180, le=180)], Annotated[float, Field(ge=-90, le=90)]]


class PlaceInput(BaseModel):
    id: Annotated[str, Field(min_length=1, max_length=120)]
    name: Name
    city: City
    location: Location
    category: Annotated[str, Field(max_length=120)] = ''
    province: Annotated[str, Field(max_length=40)] = ''
    adcode: Annotated[str, Field(max_length=10)] = ''
    opening: Annotated[str | None, Field(max_length=180)] = None


class PreviewStop(BaseModel):
    place: PlaceInput
    day: Day = 1
    minutes: Annotated[int | None, Field(ge=0, le=1440)] = None
    not_before: Clock | None = None
    transport: GroundMode | None = None


class SearchResult(BaseModel):
    city: str
    query: str
    mode: Literal['demo', 'live']
    places: list[dict]


class ComparisonResult(BaseModel):
    mode: Literal['demo', 'live']
    from_id: str
    to_id: str
    scope: str
    options: list[dict]
    ticket_query: dict
    preference_advice: list[str]
    route_planning: dict | None = None


class ItineraryPreview(BaseModel):
    mode: Literal['demo', 'live']
    days: list[dict]
    warnings: list[str]


def data_mode() -> Literal['demo', 'live']:
    return 'live' if os.environ.get('XINGJIAN_MCP_MODE') == 'live' else 'demo'


def preview_state(profile: Profile, places=(), stop_settings=None, *, days=1):
    archive = {place.id: place.model_dump(mode='json') for place in places}
    return {
        'id': str(uuid4()), 'revision': 0, 'mode': data_mode(),
        'profile': profile.model_dump(), 'trip_brief': TripBrief(days=days).model_dump(),
        'active_day': 1, 'places': list(archive.values()), 'place_archive': archive,
        'stop_ids': list(stop_settings or ()), 'stop_settings': stop_settings or {},
    }


@server.tool(annotations=READ_ONLY)
async def search_places(
    city: City, query: SearchQuery,
) -> SearchResult:
    """按城市和主题找地点；地点卡可用于交通对比或时间轴预览。"""
    state = preview_state(Profile(city=city))
    result = await discover_places(state, query=query)
    return SearchResult(city=result.city, query=result.query, mode=state['mode'], places=result.places[:12])


@server.tool(annotations=READ_ONLY)
async def compare_transport(
    origin: PlaceInput, destination: PlaceInput, departure_date: date | None = None,
    earliest_departure: Clock = '09:00',
    modes: Annotated[list[TravelMode] | None, Field(max_length=5)] = None,
) -> ComparisonResult:
    """根据两个地点快照比较交通；方案含数据来源、查询状态或明确标注的估算。"""
    if origin.id == destination.id:
        raise ValueError('请选择不同的起点和终点')
    profile = Profile(
        origin_city=origin.city, city=destination.city,
        date=departure_date.isoformat() if departure_date else '', start_time=earliest_departure,
    )
    state = preview_state(profile, (origin, destination))
    if state['mode'] == 'demo' and scope(state['places'][0], state['places'][1]) != 'city':
        raise ValueError('演示模式先使用同城地点比较；跨城查询需要启用真实服务。')
    if modes:
        state['transport_request'] = {'modes': list(dict.fromkeys(modes))}
    result = await compare(state, origin.id, destination.id, selectable=False)
    return ComparisonResult(mode=state['mode'], **result)


@server.tool(annotations=READ_ONLY)
async def preview_itinerary(
    stops: Annotated[list[PreviewStop], Field(min_length=1, max_length=32)],
    start_date: date | None = None, start_time: Clock = '09:00', end_time: Clock = '22:00',
    transport: Literal['walking', 'driving'] = 'walking',
    days: Day | None = None,
) -> ItineraryPreview:
    """按显式传入的节点、顺序、日期与停留时长试算每日时间轴，不读取现有行程。"""
    if len({stop.place.id for stop in stops}) != len(stops):
        raise ValueError('本次预览包含重复地点 ID')
    final_day = max(stop.day for stop in stops)
    if days is not None and days < final_day:
        raise ValueError('行程天数必须覆盖所有节点')
    profile = Profile(city=stops[0].place.city, date=start_date.isoformat() if start_date else '',
                      start_time=start_time, end_time=end_time, transport=transport)
    settings = {stop.place.id: stop.model_dump(exclude={'place'}, exclude_none=True) for stop in stops}
    state = preview_state(profile, (stop.place for stop in stops), settings, days=days or final_day)
    plan = await build_plan(state)
    for leg in plan['legs']:
        leg.pop('route_key', None)
        leg.pop('route_checked_at', None)
    return ItineraryPreview(mode=state['mode'], days=plan['days'], warnings=plan['warnings'])


if __name__ == '__main__':
    server.run(transport='stdio')
