"""No external API calls: verify the shipped multi-view backend and demo state."""
import json
import re
import sys
import uuid
import httpx

base=sys.argv[1] if len(sys.argv)>1 else "http://127.0.0.1:8000"
with httpx.Client(base_url=base,timeout=20) as c:
    html=c.get("/").text
    assets=re.findall(r'(?:src|href)="(/assets/[^"]+)"',html)
    assert assets and all(c.get(path).status_code==200 for path in assets)
    print("PAGE_AND_ASSETS: PASS")
    s=c.post("/api/v1/conversations",json={"mode":"demo"}).json()
    path="/api/v1/conversations/"+s["id"]
    s=c.get(path+"/places",params={"q":"景点","city":"杭州"}).json()["state"]
    chosen=s["candidate_ids"][0]
    s=c.post(path+"/selection",json={"expected_revision":s["revision"],"place_id":chosen}).json()
    s=c.get(path+"/places",params={"q":"餐厅","city":"杭州"}).json()["state"]
    assert len(s["candidate_ids"])==2 and len(s["places"])==3
    print("LATEST_CANDIDATES_AND_SELECTION: PASS")
    s=c.post(path+"/revisions",json={"expected_revision":s["revision"],"stop_ids":[chosen],"profile":{**s["profile"],"date":"2026-12-05"}}).json()
    s=c.post(path+"/confirmation",json={"expected_revision":s["revision"]}).json()
    assert s["confirmed"]
    preview=c.post(path+"/transport-preview",json={"expected_revision":s["revision"],"mode":"driving"})
    assert preview.status_code==200
    body={"text":"开始时间改成 10:00","references":[],"expected_revision":s["revision"],"client_request_id":str(uuid.uuid4())}
    task=c.post(path+"/turns",json=body).json()
    events=c.get("/api/v1/turns/"+task["turn_id"]+"/events").text
    assert "turn.completed" in events and "turn.failed" not in events
    s=c.get(path).json()
    assert s["profile"]["start_time"]=="09:00" and s["pending_change"]
    task=c.post(path+"/turns",json={**body,"text":"确认","expected_revision":s["revision"],"client_request_id":str(uuid.uuid4())}).json()
    events=c.get("/api/v1/turns/"+task["turn_id"]+"/events").text
    s=c.get(path).json()
    assert s["profile"]["start_time"]==s["plan"]["stops"][0]["arrival"]=="10:00"
    assert not s["confirmed"] and s["pending_change"] is None
    print("CHAT_CONFIRMATION_AND_PLAN_SYNC: PASS")
    print("REFINEMENT_STAGE_GATE: PASS")
