"""Regression coverage for the redesigned state and staged workflow."""
import asyncio
import copy
import uuid
import pytest
from backend.app import main
from backend.app.providers import demo_places
from backend.app.state import normalize, replace_candidates, propose_change, accept_change, revise_trip
from backend.app.agent import execute, Decision

def new_state():
    return normalize({"id":"test","revision":0,"mode":"demo","profile":{"city":"杭州","date":"2026-12-05","start_time":"09:00","end_time":"18:00","transport":"walking"},
                      "places":[],"stop_ids":[],"messages":[],"plan":None})

def test_candidates_replace_but_preserve_saved_and_itinerary():
    s=new_state()
    places=demo_places()
    replace_candidates(s,places[:3],"景点","杭州")
    s["selected_ids"]=[places[0]["id"]]
    s["stop_ids"]=[places[1]["id"]]
    replace_candidates(s,places[3:5],"餐厅","杭州")
    assert s["candidate_ids"]==[p["id"] for p in places[3:5]]
    assert {p["id"] for p in s["places"]}=={places[0]["id"],places[1]["id"],places[3]["id"],places[4]["id"]}
    assert places[2]["id"] not in {p["id"] for p in s["places"]}
    replace_candidates(s,[],"无结果","杭州")
    assert {p["id"] for p in s["places"]}=={places[0]["id"],places[1]["id"]}

def test_latest_data_replaces_older_snapshot():
    s=new_state()
    p=demo_places()[0]
    replace_candidates(s,[p],"old","杭州")
    replace_candidates(s,[{**p,"rating":"4.8"}],"new","杭州")
    assert s["places"][0]["rating"]=="4.8"

def test_chat_search_uses_same_replacement_rule(monkeypatch):
    old,new=demo_places()[:2],demo_places()[3:5]
    s=new_state()
    replace_candidates(s,old,"old","杭州")
    s["selected_ids"]=[old[0]["id"]]
    async def search(*args):
        return new
    monkeypatch.setattr("backend.app.agent.search_places",search)
    result=asyncio.run(execute({"session":s,"decision":Decision(intent="search",query="餐厅"),"refs":[]}))
    assert result["session"]["candidate_ids"]==[p["id"] for p in new]
    assert old[1]["id"] not in {p["id"] for p in result["session"]["places"]}

def test_chat_profile_change_applies_directly_and_recomputes():
    s=new_state()
    p=demo_places()[0]
    replace_candidates(s,[p],'景点','杭州')
    asyncio.run(revise_trip(s,s['profile'],[p['id']]))
    asyncio.run(accept_confirm(s))
    asyncio.run(execute({'session':s,'decision':Decision(intent='update',profile_patch={'start_time':'10:00'}),'refs':[]}))
    assert s['profile']['start_time']=='10:00'
    assert s['plan']['stops'][0]['arrival']=='10:00'
    assert not s['confirmed'] and s['pending_change'] is None


async def accept_confirm(s):
    propose_change(s,confirm=True)
    await accept_change(s,s["pending_change"]["id"])

def test_transport_change_preserves_stops_and_invalidates_old_mark():
    s=new_state()
    p=demo_places()[:2]
    replace_candidates(s,p,"景点","杭州")
    asyncio.run(revise_trip(s,s["profile"],[x["id"] for x in p]))
    asyncio.run(accept_confirm(s))
    ids=list(s["stop_ids"])
    propose_change(s,profile={**s["profile"],"transport":"driving"})
    asyncio.run(accept_change(s,s["pending_change"]["id"]))
    assert not s["confirmed"] and s["stop_ids"]==ids
    assert s["profile"]["transport"]=="driving"
    assert s["plan"]["transport"]=="driving"
    assert all(leg["mode"]=="driving" for leg in s["plan"]["legs"])

def test_nearby_available_before_confirmation(monkeypatch):
    s=new_state()
    async def search(*args):
        return demo_places()[3:5]
    monkeypatch.setattr('backend.app.agent.search_places',search)
    result=asyncio.run(execute({'session':s,'decision':Decision(intent='nearby',query='餐厅'),'refs':[]}))
    assert result['new_places'] and not s['confirmed']


def test_marking_plan_does_not_require_date():
    s=new_state()
    p=demo_places()[0]
    replace_candidates(s,[p],"景点","杭州")
    s["stop_ids"]=[p["id"]]
    s["profile"]["date"]=""
    propose_change(s,confirm=True)
    before=copy.deepcopy(s["profile"])
    asyncio.run(accept_change(s,s["pending_change"]["id"]))
    assert s["confirmed"] and s["profile"]==before

def test_failed_proposal_keeps_plan_and_confirmation():
    s=new_state()
    p=demo_places()[0]
    replace_candidates(s,[p],"景点","杭州")
    asyncio.run(revise_trip(s,s["profile"],[p["id"]]))
    asyncio.run(accept_confirm(s))
    before=copy.deepcopy(s)
    propose_change(s,profile={**s["profile"],"end_time":"08:10"})
    with pytest.raises(ValueError):
        asyncio.run(accept_change(s,s["pending_change"]["id"]))
    assert s["profile"]==before["profile"] and s["plan"]==before["plan"] and s["confirmed"]

def test_old_session_migration_is_bounded():
    s=new_state()
    del s["candidate_ids"]
    del s["selected_ids"]
    s["places"]=[{**demo_places()[0],"id":str(i)} for i in range(30)]
    normalize(s)
    assert len(s["candidate_ids"])==8
    assert len(s["places"])==8

def test_http_selection_and_confirm_flow(client):
    s=client.post("/api/v1/conversations",json={"mode":"demo"}).json()
    path="/api/v1/conversations/"+s["id"]
    s=client.get(path+"/places",params={"q":"景点","city":"杭州"}).json()["state"]
    pid=s["candidate_ids"][0]
    r=client.post(path+"/selection",json={"expected_revision":s["revision"],"place_id":pid,"selected":True})
    assert r.status_code==200
    s=r.json()
    profile={**s["profile"],"date":"2026-12-05"}
    s=client.post(path+"/revisions",json={"expected_revision":s["revision"],"stop_ids":[pid],"profile":profile}).json()
    r=client.post(path+"/confirmation",json={"expected_revision":s["revision"],"accept":True})
    assert r.status_code==200
    s=r.json()
    assert s["confirmed"] and s["plan"]["status"]=="confirmed"
    s=client.get(path+"/places",params={"q":"餐厅","city":"杭州","near":pid}).json()["state"]
    assert s["confirmed"] and pid in {p["id"] for p in s["places"]}
    assert len(s["candidate_ids"])==2
    result=client.post(path+"/transport-preview",json={"expected_revision":s["revision"],"mode":"driving"})
    assert result.status_code==200
    unchanged=client.get(path).json()
    assert unchanged["revision"]==s["revision"] and unchanged["profile"]["transport"]=="walking"
    stale=client.post(path+"/confirmation",json={"expected_revision":0,"accept":True})
    assert stale.status_code==409

def test_manual_search_and_chat_confirm_share_one_state(client, monkeypatch):
    monkeypatch.setattr("backend.app.agent.model_key",lambda:"")
    s=client.post("/api/v1/conversations",json={"mode":"demo"}).json()
    sid=s["id"]
    s=client.get(f"/api/v1/conversations/{sid}/places",params={"q":"景点","city":"杭州"}).json()["state"]
    keep=s["candidate_ids"][0]
    s=client.post(f"/api/v1/conversations/{sid}/selection",json={"expected_revision":s["revision"],"place_id":keep}).json()
    # Replace the batch through HTTP; this used to accumulate all previous results.
    s=client.get(f"/api/v1/conversations/{sid}/places",params={"q":"餐厅","city":"杭州"}).json()["state"]
    assert keep in {p["id"] for p in s["places"]}
    assert len(s["candidate_ids"])==2
    assert len(s["places"])<=3
    s=client.post(f"/api/v1/conversations/{sid}/revisions",json={
        "expected_revision":s["revision"],"profile":{**s["profile"],"date":"2026-12-05"},"stop_ids":[keep]}).json()
    s=client.post(f"/api/v1/conversations/{sid}/confirmation",json={"expected_revision":s["revision"]}).json()
    assert s["confirmed"] and s["plan"]["status"]=="confirmed"
    task=client.post(f"/api/v1/conversations/{sid}/turns",json={
        "text":"开始时间改成 10:00","references":[],"expected_revision":s["revision"],"client_request_id":"update-start"}).json()
    events=client.get("/api/v1/turns/"+task["turn_id"]+"/events").text
    assert "turn.completed" in events
    pending=client.get(f"/api/v1/conversations/{sid}").json()
    assert pending["profile"]["start_time"]=="10:00"
    assert pending["pending_change"] is None
    task=client.post(f"/api/v1/conversations/{sid}/turns",json={
        "text":"确认","references":[],"expected_revision":pending["revision"],"client_request_id":"confirm-update"}).json()
    assert "turn.completed" in client.get("/api/v1/turns/"+task["turn_id"]+"/events").text
    updated=client.get(f"/api/v1/conversations/{sid}").json()
    assert updated["profile"]["start_time"]=="10:00"
    assert updated["plan"]["stops"][0]["arrival"]=="10:00"
    assert updated["plan"]["start_time"]=="10:00"
    assert updated["confirmed"]
    blocked=client.post(f"/api/v1/conversations/{sid}/transport-preview",json={"expected_revision":updated["revision"],"mode":"driving"})
    assert blocked.status_code==200
    assert client.get(f"/api/v1/conversations/{sid}/places",params={"q":"餐厅","near":keep}).status_code==200
