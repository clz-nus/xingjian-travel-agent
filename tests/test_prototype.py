import asyncio
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from backend.app import main
from backend.app.storage import Store
from backend.app.providers import demo_places
from backend.app.planning import build_plan
from backend.app.agent import rule_decision

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main,"store",Store(tmp_path/"test.db"))
    monkeypatch.setattr(main,"locks",{})
    monkeypatch.setattr(main,"turns",{})
    with TestClient(main.app) as c:
        yield c

def test_version_conflict_and_undo(client):
    state=client.post("/api/v1/conversations",json={"mode":"demo"}).json()
    sid=state["id"]
    result=client.get(f"/api/v1/conversations/{sid}/places",params={"q":"景点","city":"杭州"}).json()
    state=result["state"]
    body={"expected_revision":state["revision"],"profile":state["profile"],"stop_ids":[p["id"] for p in state["places"][:2]]}
    response=client.post(f"/api/v1/conversations/{sid}/revisions",json=body)
    assert response.status_code==200
    revised=response.json()
    assert len(revised["plan"]["stops"])==2
    assert client.post(f"/api/v1/conversations/{sid}/revisions",json=body).status_code==409
    restored=client.post(f"/api/v1/conversations/{sid}/undo",json={"expected_revision":revised["revision"]}).json()
    assert restored["revision"]>revised["revision"]
    assert restored["stop_ids"]==[]

def test_plan_limits_and_no_mutation():
    state={"places":demo_places(),"stop_ids":[],"mode":"demo","profile":{"start_time":"09:00","end_time":"10:00","transport":"walking"}}
    plan=asyncio.run(build_plan(state,[p["id"] for p in state["places"][:3]]))
    assert any("超过期望结束" in warning for warning in plan["warnings"])
    assert state["stop_ids"]==[]
    with pytest.raises(ValueError,match="未知或重复"):
        asyncio.run(build_plan(state,["missing"]))

def test_unknown_cost_and_route_geometry():
    state={"places":demo_places(),"stop_ids":[],"mode":"demo","profile":{"start_time":"09:00","end_time":"18:00","transport":"walking"}}
    plan=asyncio.run(build_plan(state,["demo:westlake","demo:museum"]))
    assert plan["known_cost_fen"] is None
    assert plan["legs"][0]["duration_s"]>0
    assert "示意" in plan["legs"][0]["source"]
    assert plan["warnings"]

def test_stream_and_invalid_reference(client, monkeypatch):
    monkeypatch.setattr("backend.app.agent.model_key",lambda:"")
    s=client.post("/api/v1/conversations",json={"mode":"demo"}).json()
    body={"text":"杭州的公园","references":[],"expected_revision":0,"client_request_id":"request1"}
    task=client.post(f"/api/v1/conversations/{s['id']}/turns",json=body).json()
    events=client.get("/api/v1/turns/"+task["turn_id"]+"/events")
    text=events.text
    assert "itinerary.committed" in text
    assert "turn.completed" in text
    state=client.get("/api/v1/conversations/"+s["id"]).json()
    assert len(state["messages"])==2
    assert state["messages"][0]["turn_id"]==task["turn_id"]
    first_event_id=text.splitlines()[0].removeprefix("id: ")
    resumed=client.get("/api/v1/turns/"+task["turn_id"]+"/events",headers={"Last-Event-ID":first_event_id}).text
    assert "id: "+first_event_id+"\n" not in resumed
    assert "itinerary.committed" in resumed and "turn.completed" in resumed
    assert len(state["places"])>0
    assert client.post(f"/api/v1/conversations/{s['id']}/turns",json=body).json()["turn_id"]==task["turn_id"]
    changed={**body,"text":"different"}
    assert client.post(f"/api/v1/conversations/{s['id']}/turns",json=changed).status_code==409

def test_profile_and_unknown_place_rejected(client):
    state=client.post("/api/v1/conversations",json={"mode":"demo"}).json()
    response=client.post(f"/api/v1/conversations/{state['id']}/revisions",json={
        "expected_revision":0,"profile":state["profile"],"stop_ids":["fake"]})
    assert response.status_code==422
    assert client.get("/api/v1/conversations/"+state["id"]).json()["revision"]==0

def test_public_config_hides_secrets(client):
    data=client.get("/api/v1/capabilities").json()
    assert all(isinstance(value,bool) for k,value in data.items() if k.endswith("_configured"))
    assert "OPENAI_API_KEY" not in json.dumps(data)
    assert "AMAP_WEB_SERVICE_KEY" not in json.dumps(data)

def test_reference_drives_rule_plan():
    s={"text":"请安排行程","refs":["demo:museum"],"session":{"profile":{"city":"杭州"},"places":demo_places()}}
    d=rule_decision(s)
    assert d.intent=="plan"
    assert d.selected_place_ids==["demo:museum"]


def test_cancel_does_not_commit(client, monkeypatch):
    class PausedGraph:
        async def ainvoke(self, state):
            await asyncio.Event().wait()
    monkeypatch.setattr(main,"graph",PausedGraph())
    s=client.post("/api/v1/conversations",json={"mode":"demo"}).json()
    task=client.post(f"/api/v1/conversations/{s['id']}/turns",json={
        "text":"create plan","references":[],"expected_revision":0,"client_request_id":"cancel-case"}).json()
    assert client.post("/api/v1/turns/"+task["turn_id"]+"/cancel").status_code==200
    events=client.get("/api/v1/turns/"+task["turn_id"]+"/events").text
    assert "turn.failed" in events
    saved=client.get("/api/v1/conversations/"+s["id"]).json()
    assert saved["revision"]==0
    assert saved["messages"]==[]

def test_invalid_reference_never_commits(client, monkeypatch):
    monkeypatch.setattr("backend.app.agent.model_key",lambda:"")
    s=client.post("/api/v1/conversations",json={"mode":"demo"}).json()
    task=client.post(f"/api/v1/conversations/{s['id']}/turns",json={
        "text":"find nearby","references":[{"kind":"place","ref_id":"fake"}],
        "expected_revision":0,"client_request_id":"bad-ref"}).json()
    events=client.get("/api/v1/turns/"+task["turn_id"]+"/events").text
    assert "turn.failed" in events
    assert client.get("/api/v1/conversations/"+s["id"]).json()["revision"]==0


def test_history_identity_and_protocol_are_server_owned(client):
    c=client.get("/api/v1/capabilities").json()
    assert c["app"]=="travel-agent" and c["ui_protocol"]==11 and c["storage_id"]
    first=client.post("/api/v1/conversations",json={"mode":"demo"}).json()
    second=client.post("/api/v1/conversations",json={"mode":"demo"}).json()
    listing=client.get("/api/v1/conversations")
    assert listing.status_code==200
    body=listing.json()
    assert body["storage_id"]==c["storage_id"]
    assert {x["id"] for x in body["sessions"]}=={first["id"],second["id"]}
    assert all("messages" not in x and "place_archive" not in x for x in body["sessions"])
    assert client.get("/api/v1/capabilities").json()["storage_id"]==c["storage_id"]
    assert "no-store" in listing.headers["cache-control"]

def test_local_ui_diagnostics_redact_credentials(client):
    r=client.post("/api/v1/ui-errors",json={"id":"fixture-map-error","message":"SDK failed key=secret123&jscode=hidden456","stack":"token=hidden789","area":"map"})
    assert r.status_code==200
    errors=client.get("/api/v1/ui-errors").json()
    text=json.dumps(errors)
    assert "secret123" not in text and "hidden456" not in text and "hidden789" not in text
    assert errors[0]["area"]=="map"
