"""Low-volume live checks. Never displays credentials or provider response bodies."""
import asyncio
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from backend.app.config import setting,present,model_base,model_key
from backend.app.providers import amap,ProviderError

async def main():
    for name in ("AMAP_JS_API_KEY","AMAP_JS_SECURITY_CODE","AMAP_WEB_SERVICE_KEY"):
        print(name+": "+("configured" if present(name) else "missing"))
    print("OPENAI_API_KEY: "+("configured" if model_key() else "missing"))
    try:
        found=await amap.search("公园","杭州")
        print("AMAP_SEARCH: "+("PASS" if found else "EMPTY")+"; count="+str(len(found)))
        if len(found)>=2:
            route=await amap.route(found[0]["location"],found[1]["location"],"walking")
            print("AMAP_ROUTE: PASS; geometry="+str(bool(route["points"])))
    except ProviderError as e:
        print("AMAP_QUERY: FAIL; code="+e.code)
    if present("AMAP_JS_API_KEY"):
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r=await c.get("https://webapi.amap.com/maps",params={"v":"2.0","key":setting("AMAP_JS_API_KEY")})
                good=r.status_code==200 and len(r.content)>1000 and "INVALID_USER_KEY" not in r.text
                print("AMAP_JS_SDK_DOWNLOAD: "+("PASS" if good else "FAIL"))
                print("AMAP_JS_BROWSER_AUTH: NOT_VERIFIED; requires real browser rendering")
        except Exception:
            print("AMAP_JS_SDK_DOWNLOAD: NETWORK_FAILURE")
    if model_key():
        try:
            async with httpx.AsyncClient(timeout=35) as c:
                r=await c.post(model_base().rstrip("/")+"/chat/completions",
                    headers={"Authorization":"Bearer "+model_key()},
                    json={"model":setting("LLM_MODEL","gpt-4.1-mini"),"messages":[{"role":"user","content":"Reply OK only."}],"max_tokens":16})
                d=r.json()
                valid=r.status_code==200 and bool(d.get("choices"))
                print("OPENAI_MODEL: "+("PASS" if valid else "FAIL")+"; http="+str(r.status_code))
        except Exception:
            print("OPENAI_MODEL: NETWORK_FAILURE")
if __name__=="__main__":
    asyncio.run(main())
