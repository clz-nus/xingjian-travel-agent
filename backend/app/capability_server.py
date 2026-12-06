"""Private MCP server for read-only operations used by the web backend."""

from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from .providers import ProviderError


server = FastMCP("Xingjian capabilities")
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True)
Mode = Literal["demo", "live"]


class TripInputs(BaseModel):
    """Inputs shared by itinerary, weather, and transport calculations."""

    mode: Mode
    profile: dict[str, Any]
    trip_brief: dict[str, Any] = Field(default_factory=dict)
    active_day: int = 1
    stop_ids: list[str] = Field(default_factory=list)
    stop_settings: dict[str, dict] = Field(default_factory=dict)
    place_archive: dict[str, dict] = Field(default_factory=dict)
    plan: dict | None = None
    load_acknowledgements: dict[str, str] = Field(default_factory=dict)
    applied_arrivals: dict[str, dict] = Field(default_factory=dict)
    transport_request: dict | None = None

    def planning_state(self):
        return {**self.model_dump(), "places": list(self.place_archive.values())}


class CapabilityError(BaseModel):
    kind: Literal["input", "provider"]
    message: str
    code: str = ""


class CapabilityResult(BaseModel):
    data: dict | list[dict] | None = None
    error: CapabilityError | None = None


async def resolve(calculation) -> CapabilityResult:
    try:
        return CapabilityResult(data=await calculation)
    except ProviderError as exc:
        return CapabilityResult(error=CapabilityError(kind="provider", message=exc.message, code=exc.code))
    except ValueError as exc:
        return CapabilityResult(error=CapabilityError(kind="input", message=str(exc)))


@server.tool(annotations=READ_ONLY)
async def lookup_places(query: str, city: str, mode: Mode, near: tuple[float, float] | None = None,
                        radius: int = 1500) -> CapabilityResult:
    """Look up map POIs by city or around a given point."""
    from .providers import search_places

    return await resolve(search_places(query, city, mode, list(near) if near else None, radius))


@server.tool(annotations=READ_ONLY)
async def compare_intercity(trip: TripInputs) -> CapabilityResult:
    """Compare intercity options for the requested day and cities."""
    from .cities import query_arrival

    return await resolve(query_arrival(trip.model_dump()))


@server.tool(annotations=READ_ONLY)
async def compare_leg(trip: TripInputs, origin_id: str, destination_id: str) -> CapabilityResult:
    """Compare a pair of places without creating a selectable option."""
    from .journeys import compare

    if origin_id not in trip.place_archive or destination_id not in trip.place_archive:
        return CapabilityResult(error=CapabilityError(kind="input", message="请先选择已有地点"))
    return await resolve(compare(trip.model_dump(), origin_id, destination_id, selectable=False))


@server.tool(annotations=READ_ONLY)
async def calculate_itinerary(trip: TripInputs, reuse_routes: bool = False) -> CapabilityResult:
    """Calculate the timeline and load for the supplied stops."""
    from .planning import build_plan

    return await resolve(build_plan(trip.planning_state(), reuse_routes=reuse_routes))


@server.tool(annotations=READ_ONLY)
async def lookup_weather(trip: TripInputs) -> CapabilityResult:
    """Retrieve trip weather for the supplied location and dates."""
    from .weather import trip_weather

    return await resolve(trip_weather(trip.model_dump()))


@server.tool(annotations=READ_ONLY)
async def lookup_web(query: str, time_range: str) -> CapabilityResult:
    """Retrieve web evidence for the supplied query."""
    from .travel_research import search_web

    return await resolve(search_web({"query": query, "time_range": time_range}))


if __name__ == "__main__":
    server.run(transport="stdio")
