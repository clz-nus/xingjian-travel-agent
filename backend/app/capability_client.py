"""MCP client used by the backend. A turn reuses one private connection."""

from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import timedelta

from mcp import ClientSession
from mcp.shared.exceptions import McpError
from mcp.shared.memory import create_connected_server_and_client_session

from .capability_server import CapabilityResult, TripInputs, server
from .providers import ProviderError


_current_session: ContextVar[ClientSession | None] = ContextVar("capability_session", default=None)


@asynccontextmanager
async def capability_session():
    existing = _current_session.get()
    if existing is not None:
        yield existing
        return
    failure = None
    async with create_connected_server_and_client_session(
        server, read_timeout_seconds=timedelta(seconds=90),
    ) as session:
        token = _current_session.set(session)
        try:
            yield session
        except (ProviderError, ValueError) as exc:
            failure = exc
        finally:
            _current_session.reset(token)
    if failure is not None:
        raise failure


async def invoke(name, **arguments):
    async with capability_session() as session:
        try:
            response = await session.call_tool(name, arguments)
            if response.isError:
                raise ProviderError("这项查询暂时没能完成，请稍后重试。", "MCP_TOOL_ERROR")
            result = CapabilityResult.model_validate(response.structuredContent)
        except (McpError, ValueError) as exc:
            raise ProviderError("这项查询暂时没能完成，请稍后重试。", "MCP_CALL_ERROR") from exc
        if result.error:
            if result.error.kind == "provider":
                raise ProviderError(result.error.message, result.error.code)
            raise ValueError(result.error.message)
        if result.data is None:
            raise ProviderError("这项查询暂时没能完成，请稍后重试。", "MCP_EMPTY_RESULT")
        return result.data


def _trip_payload(state, *, place_ids=(), plan_fields=(), stop_ids=None):
    archive = state.get("place_archive") or {p["id"]: p for p in state.get("places", [])}
    ids = state.get("stop_ids", []) if stop_ids is None else stop_ids
    wanted = set(ids) | set(place_ids)
    plan = state.get("plan")
    return TripInputs(
        mode=state["mode"], profile=state["profile"], trip_brief=state.get("trip_brief", {}),
        active_day=state.get("active_day", 1), stop_ids=ids,
        stop_settings={pid: setting for pid, setting in state.get("stop_settings", {}).items() if pid in wanted},
        place_archive={pid: place for pid, place in archive.items() if pid in wanted},
        plan={key: plan[key] for key in plan_fields if key in plan} if plan else None,
        load_acknowledgements=state.get("load_acknowledgements", {}),
        applied_arrivals={key: {"managed_ids": value.get("managed_ids", [])}
                          for key, value in state.get("applied_arrivals", {}).items()},
        transport_request=state.get("transport_request"),
    ).model_dump(mode="json")


async def search_places(query, city, mode, near=None, radius=1500):
    return await invoke("lookup_places", query=query, city=city, mode=mode,
                        near=list(near) if near is not None else None, radius=radius)


async def query_arrival(state):
    return await invoke("compare_intercity", trip=_trip_payload(state, plan_fields=("stops",)))


async def compare_leg(state, origin_id, destination_id):
    trip = _trip_payload(state, place_ids=(origin_id, destination_id), plan_fields=("stops",))
    return await invoke("compare_leg", trip=trip, origin_id=origin_id, destination_id=destination_id)


async def calculate_plan(state, stop_ids=None, *, reuse_routes=False):
    ids = state["stop_ids"] if stop_ids is None else stop_ids
    trip = _trip_payload(state, stop_ids=ids, plan_fields=("legs",) if reuse_routes else ())
    return await invoke("calculate_itinerary", trip=trip, reuse_routes=reuse_routes)


async def trip_weather(state):
    return await invoke("lookup_weather", trip=_trip_payload(state))


async def search_web(request):
    return await invoke("lookup_web", query=request["query"], time_range=request["time_range"])
