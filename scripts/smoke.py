"""Local HTTP smoke test; explicit live queries, no secrets in output."""
import json
import httpx
BASE="http://127.0.0.1:8000"
with httpx.Client(base_url=BASE,timeout=60) as c:
    r=c.get("/")
    print("PAGE:",r.status_code,"HTML=",r.text.startswith("<!doctype html>"))
    caps=c.get("/api/v1/capabilities").json()
    print("CAPABILITIES:",all(caps.get(k) for k in ("map_configured","search_configured","model_configured")))
    s=c.post("/api/v1/conversations",json={"mode":"live"}).json()
    r=c.get("/api/v1/conversations/"+s["id"]+"/places",params={"q":"公园","city":"杭州"})
    result=r.json()
    print("LIVE_SEARCH:",r.status_code,"count=",len(result.get("results",[])))
    if r.status_code==200:
        s=result["state"]
        body={"text":"你好，请简短说明你能提供的规划帮助。暂时不要查询地点。","references":[],
              "expected_revision":s["revision"],"client_request_id":"smoke1"}
        r=c.post("/api/v1/conversations/"+s["id"]+"/turns",json=body)
        if r.status_code==200:
            events=c.get("/api/v1/turns/"+r.json()["turn_id"]+"/events").text
            print("CHAT_STREAM:","turn.completed" in events,"FAILED=","turn.failed" in events)
            saved=c.get("/api/v1/conversations/"+s["id"]).json()
            print("PERSISTED:",len(saved["messages"])==2,"ENGINE=",saved["messages"][-1].get("engine") if saved["messages"] else "none")
        else:
            print("CHAT_STREAM: FAIL; http=",r.status_code)
