import asyncio
from pathlib import Path
import sys

import pytest

pytest.importorskip("mcp")

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from backend.app import discovery_capability, journeys, planning, transport_choices
from backend.app.mcp_server import PlaceInput, PreviewStop, preview_state
from backend.app.state import Profile


def test_mcp_round_trip_matches_app_capabilities(monkeypatch):
    monkeypatch.setenv("XINGJIAN_MCP_MODE", "demo")

    async def exercise():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "backend.app.mcp_server"],
            cwd=Path.cwd(), env={"XINGJIAN_MCP_MODE": "demo", "PYTHONUTF8": "1"},
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert {tool.name for tool in tools} == {"search_places", "compare_transport", "preview_itinerary"}
                assert all(tool.annotations.readOnlyHint and tool.outputSchema for tool in tools)

                async def call(name, **arguments):
                    response = await session.call_tool(name, arguments)
                    assert not response.isError, response.content
                    return response.structuredContent

                discovered = await call("search_places", city="杭州", query="景点")
                state = preview_state(Profile(city="杭州"))
                expected = await discovery_capability.discover_places(state, query="景点")
                assert discovered["mode"] == "demo"
                def without_timestamp(places):
                    return [{k: v for k, v in place.items() if k != "fetched_at"} for place in places]

                assert without_timestamp(discovered["places"]) == without_timestamp(expected.places[:12])

                origin, destination = [PlaceInput.model_validate(p) for p in discovered["places"][:2]]
                args = [p.model_dump(mode="json") for p in (origin, destination)]
                compared = await call("compare_transport", origin=args[0], destination=args[1], modes=["walking"])
                assert compared["scope"] == "city" and len(compared["options"]) == 1
                assert "option_id" not in compared["options"][0]
                state = preview_state(Profile(city="杭州"), (origin, destination))
                state["transport_request"] = {"modes": ["walking"]}
                normal = await journeys.compare(state, origin.id, destination.id)
                assert compared["options"][0]["route"] == normal["options"][0]["route"]

                stops = [PreviewStop(place=origin, minutes=35), PreviewStop(place=destination, minutes=55)]
                preview = await call("preview_itinerary", stops=[p.model_dump(mode="json") for p in stops])
                settings = {stop.place.id: stop.model_dump(exclude={"place"}, exclude_none=True) for stop in stops}
                state = preview_state(Profile(city="杭州"), (origin, destination), settings)
                direct = await planning.build_plan(state)
                assert preview["days"][0]["finish_time"] == direct["days"][0]["finish_time"]
                assert preview["days"][0]["stops"] == direct["days"][0]["stops"]

                invalid = await session.call_tool("preview_itinerary", {"stops": [
                    {"place": args[0]}, {"place": args[0]},
                ]})
                assert invalid.isError

    asyncio.run(exercise())


def test_read_only_comparison_does_not_create_selectable_choices(monkeypatch):
    monkeypatch.setenv("XINGJIAN_MCP_MODE", "demo")
    places = (
        PlaceInput(id="first", name="出发", city="杭州", location=(120.11, 30.25)),
        PlaceInput(id="last", name="抵达", city="杭州", location=(120.12, 30.25)),
    )
    state = preview_state(Profile(city="杭州"), places)
    previous_options = set(journeys.options_cache)
    previous_catalogs = set(transport_choices.latest)
    result = asyncio.run(journeys.compare(state, "first", "last", selectable=False))
    assert result["options"] and all("option_id" not in option for option in result["options"])
    assert set(journeys.options_cache) == previous_options
    assert set(transport_choices.latest) == previous_catalogs


def test_internal_mcp_reports_provider_errors_and_reuses_connection(monkeypatch):
    from backend.app import capability_client, providers

    original_search = providers.search_places

    async def search(query, *args):
        if query == "超时":
            raise providers.ProviderError("地图查询暂不可用", "FIXTURE_UNAVAILABLE")
        return await original_search(query, *args)

    monkeypatch.setattr(providers, "search_places", search)

    async def exercise():
        async with capability_client.capability_session() as session:
            tools = (await session.list_tools()).tools
            assert all(tool.annotations.readOnlyHint for tool in tools)
            failure, places = await asyncio.gather(
                capability_client.search_places("超时", "杭州", "demo"),
                capability_client.search_places("西湖", "杭州", "demo"),
                return_exceptions=True,
            )
            assert isinstance(failure, providers.ProviderError) and failure.code == "FIXTURE_UNAVAILABLE"
            assert places and all(place["city"] == "杭州" for place in places)
        with pytest.raises(providers.ProviderError, match="地图查询暂不可用"):
            await capability_client.search_places("超时", "杭州", "demo")

    asyncio.run(exercise())
