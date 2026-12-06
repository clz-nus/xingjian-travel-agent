import asyncio
import copy
import json

from backend.app import agent, planning
from backend.app.agent_plan import normalize_plan
from backend.app.native_agent import decode
from backend.app.recommendations import stage, refresh
from backend.app.semantic_agent import compile_meaning
from backend.app.workflow import outcome, result_views
from test_chat_context_and_draft import patch_providers, trip


def compiled(s, text, actions):
    calls = [
        {"id": str(i), "function": {"name": name, "arguments": json.dumps(args)}}
        for i, (name, args) in enumerate(actions)
    ]
    return normalize_plan(compile_meaning(decode(calls, s, text), s, text, [], "2026-12-05"), s, text)


def when(day):
    return {"reference": "trip_ordinal", "value": day, "period": "unspecified"}


def visits(city, day, goal):
    return ("plan_visits", {"city": city, "days": [day], "goal": goal, "timing": when(day)})


def test_plan_edits_then_keeps_two_city_shortlists_and_day_links(monkeypatch):
    s = trip()
    patch_providers(monkeypatch)
    s["trip_brief"]["days"] = 3
    s["plan"] = asyncio.run(planning.build_plan(s))
    before = copy.deepcopy(s)
    original_search = agent.search_places
    async def search(query, city, *args, **kwargs):
        return [{**p,"id":city+p["id"]} for p in await original_search(query,city,*args,**kwargs)]
    monkeypatch.setattr(agent,"search_places",search)
    text = "第2天加30分钟休息，再找深圳公园，第3天比较广州博物馆，地点先不加"
    actions = [
        visits("广州",3,"广州博物馆"),
        visits("深圳",2,"深圳公园"),
        ("add_free_node", {"content":"休息","minutes":30,"position":"start","timing":when(2)}),
    ]
    d = compiled(s,text,actions)
    assert d.tasks[0].free_nodes
    asyncio.run(agent.execute({"session":s,"decision":d,"text":text,"refs":[],"agent_owned":True}))
    assert {(g["day"],g["city"]) for g in s["visit_recommendations"] if g["choices"]} == {(2,"深圳"),(3,"广州")}
    assert len(s["stop_ids"]) == len(before["stop_ids"])+1
    assert outcome(before,s,text) == {}
    assert {(v["page"],v["day"]) for v in result_views(before,s)} == {("itinerary",2),("nearby",2),("nearby",3)}


def test_other_day_edit_keeps_shortlist_and_two_city_groups_do_not_overwrite():
    s = trip()
    base = s["place_archive"]["out-arr"]
    sz = {**base,"id":"sz","name":"深圳公园","category":"公园"}
    gz = {**sz,"id":"gz","city":"广州","name":"广州公园"}
    stage(s,[sz],[2],"深圳备选",city="深圳")
    stage(s,[gz],[2],"广州备选",city="广州")
    s["stop_settings"]["out-arr"]["minutes"] += 20
    refresh(s)
    assert {g["city"] for g in s["visit_recommendations"]} == {"深圳","广州"}


def test_transport_day_and_recommendation_day_remain_distinct():
    before = trip()
    s = copy.deepcopy(before)
    s["active_day"] = 1
    s["conversation_state"] = {"agent_owned":True,"executed_tasks":[
        {"arrival_advice":True,"target_days":[2]},
        {"meal_requests":[{"kind":"lunch","day":1}],"target_days":[1]},
    ]}
    s["transport_request"] = {"day":2}
    s["arrival_options"] = {"available":True,"placement":{"day":2}}
    s["meal_suggestions"] = [{"id":"lunch","day":1,"place_ids":["food"]}]
    assert outcome(before,s,"第二天回程和第一天午餐") == {}
    view = outcome(before,s,"第二天回程和第一天午餐，重点看第二天的高铁")
    assert (view["page"],view["day"]) == ("transport",2)
    assert [(v["page"],v["day"]) for v in result_views(before,s)] == [("transport",2),("nearby",1)]

    s["arrival_options"] = {"available":False,"message":"缺少出发地"}
    assert [v["page"] for v in result_views(before,s)] == ["nearby"]


def test_failed_or_read_only_explanation_stays_on_current_page():
    before = trip()
    s = copy.deepcopy(before)
    s["active_day"] = 2
    s["conversation_state"] = {"agent_owned":True,"executed_tasks":[{"web_research":{"query":"粤剧"}}]}
    assert outcome(before,s,"第二天有什么粤剧历史，先介绍一下")=={}
