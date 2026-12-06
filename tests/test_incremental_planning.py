import asyncio

from backend.app import planning
from backend.app.providers import ProviderError
from backend.app.trip_brief import TripBrief


def trip():
    places = [
        {"id": f"{day}-{index}", "name": f"{day}-{index}", "city": "深圳",
         "category": "公园", "opening": "09:00-22:00", "location": [114 + .02 * index, 22.5 + .03 * day]}
        for day in range(1, 4) for index in range(4)
    ]
    return {
        "mode": "demo",
        "profile": {"city": "深圳", "date": "2026-12-20", "start_time": "09:00", "end_time": "22:00"},
        "places": places,
        "stop_ids": [p["id"] for p in places],
        "stop_settings": {p["id"]: {"day": int(p["id"][0]), "minutes": 45} for p in places},
        "trip_brief": TripBrief(days=3).model_dump(),
        "active_day": 2,
    }


def test_timing_edit_reuses_routes_and_a_move_loads_only_changed_edges(monkeypatch):
    calls = []
    async def route(start, end, mode, provider):
        calls.append((start, end))
        return {"duration_s": 600, "distance_m": 400, "points": [start, end], "mode": mode, "source": "fixture"}

    monkeypatch.setattr(planning, "get_route", route)
    state = trip()
    state["plan"] = asyncio.run(planning.build_plan(state))
    assert len(calls) == 9
    calls.clear()

    state["stop_settings"]["2-1"]["minutes"] = 60
    state["plan"] = asyncio.run(planning.build_plan(state, reuse_routes=True))
    assert calls == []
    second_day = state["plan"]["days"][1]
    assert second_day["stops"][2]["arrival"] == "11:25"
    assert state["plan"]["days"][0]["finish_time"] == state["plan"]["days"][2]["finish_time"]

    state["stop_settings"]["2-1"]["day"] = 3
    moved = asyncio.run(planning.build_plan(state, reuse_routes=True))
    assert len(calls) == 2
    assert [stop["place_id"] for stop in moved["days"][2]["stops"]] == ["2-1", "3-0", "3-1", "3-2", "3-3"]


def test_unknown_and_expired_routes_are_retried_on_edit(monkeypatch):
    calls = []
    async def route(start, end, mode, provider):
        calls.append((start, end))
        if len(calls) == 1:
            raise ProviderError("暂不可用")
        return {"duration_s": 600, "distance_m": 400, "points": [], "mode": mode, "source": "fixture"}

    monkeypatch.setattr(planning, "get_route", route)
    state = trip()
    state["plan"] = asyncio.run(planning.build_plan(state))
    assert state["plan"]["legs"][0]["duration_s"] is None
    state["plan"]["legs"][1]["route_checked_at"] = 0
    rebuilt = asyncio.run(planning.build_plan(state, reuse_routes=True))
    assert len(calls) == 11
    assert rebuilt["legs"][0]["duration_s"] == 600
