"""Synthetic model comparison only. No user sessions, local DB or secrets are output."""
import asyncio,copy,json,time
from backend.app import agent
from backend.app.state import normalize
from backend.app.config import ROOT,model_base,setting

def fixture():
 return normalize({'id':'synthetic-dialogue-test','mode':'live','profile':{'origin_city':'莆田','city':'深圳','date':'2026-12-04','start_time':'09:00','end_time':'22:00','transport':'driving'},'trip_brief':{'days':2,'adults':2,'seniors':1,'styles':['休闲','舒适'],'avoid':'少走路'},'onboarding_completed':True,'places':[],'stop_ids':[],'stop_settings':{},'place_archive':{},'messages':[],'plan':None,'active_day':1})

async def main():
 cases=[('known-settings','帮我查询一下莆田到深圳比较好的出行方式'),('return-morning','第二天我想下午回莆田，早上在深圳再玩会，你先帮我推荐一下合适的返回莆田的交通方式')]
 results=[]
 for name,text in cases:
  s=fixture();trace=[];started=time.monotonic()
  r=await agent.understand({'session':copy.deepcopy(s),'text':text,'refs':[],'diagnostic_sink':trace})
  facts={'profile':s['profile'],'preferences':s['trip_brief'],'request':text,'today':'2026-12-02'}
  async with agent.httpx.AsyncClient(timeout=30) as client:
   response=await client.post(model_base().rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+agent.model_key()},json={'model':setting('LLM_MODEL','gpt-4.1-mini'),'temperature':0,'max_tokens':900,'messages':[{'role':'system','content':'你是帮助用户规划旅行的顾问。结合已填资料理解当前请求，说清要做什么、日期和方向；信息足够就继续，不重复问已填内容。只解释理解和查询计划，不编造车次或声称已查询。简短自然地回答。'},{'role':'user','content':json.dumps(facts,ensure_ascii=False)}]})
   response.raise_for_status();simple=response.json()['choices'][0]['message']['content']
  results.append({'case':name,'text':text,'production':r['decision'].model_dump(exclude_defaults=True),'diagnostic':r.get('model_diagnostic'),'trace':trace,'simple_prompt_same_model':simple,'seconds':round(time.monotonic()-started,1)})
 out=ROOT/'data/qa18';out.mkdir(exist_ok=True)
 (out/'model-comparison-simplified.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
 for r in results:print(json.dumps({k:r[k] for k in ('case','production','diagnostic','simple_prompt_same_model')},ensure_ascii=True))
if __name__=='__main__':asyncio.run(main())
