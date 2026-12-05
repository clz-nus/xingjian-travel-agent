"""Real mini reply ranks synthetic venue evidence, without actual travel claims."""
import asyncio,json,sys,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from test_chat_context_and_draft import trip
from backend.app import agent
from backend.app.recommendations import stage
from backend.app.conversation_reply import compose,Reply

async def main():
 s=trip();s['mode']='live';s['active_day']=2;s['trip_brief']['interests']=['博物馆'];base=s['place_archive']['out-arr']
 rows=[{**base,'id':'gz-small','name':'广州邻里公园（合成测试）','category':'公园','city':'广州','source':'合成回归数据','rating':'3.8','description':'小型社区散步公园。测试资料。','location':[113.3201,23.12]}, {**base,'id':'gz-museum','name':'广州城市博物馆（合成测试）','category':'博物馆','city':'广州','source':'合成回归数据','rating':'4.8','description':'城市历史展览，测试资料。','location':[113.40,23.12]}]
 stage(s,rows,[2],goal='广州有特色的地方，尤其博物馆',city='广州');before=copy.deepcopy(s)
 state={'text':'在广州更想看博物馆，附近小公园不用优先，给我比较一下','decision':agent.Decision(tasks=[agent.DecisionStep(intent='plan',use_search_results=True,target_days=[2])])}
 result={'session':s,'executed_tasks':[{'use_search_results':True}],'new_places':rows}
 real=agent.httpx.AsyncClient;trace=[]
 class RecordingClient(real):
  async def post(self,*args,**kwargs):
   try:
    response=await super().post(*args,**kwargs);body=response.json();message=(body.get('choices') or [{}])[0].get('message',{})
    trace.append({'status':response.status_code,'error_type':body.get('error',{}).get('type'),'error_code':body.get('error',{}).get('code'),'content':message.get('content'),'finish_reason':(body.get('choices') or [{}])[0].get('finish_reason')});return response
   except Exception as exc:trace.append({'exception':type(exc).__name__});raise
 agent.httpx.AsyncClient=RecordingClient
 try:reply=await compose(state,result,before)
 finally:agent.httpx.AsyncClient=real
 out=Path('data/qa27');out.mkdir(exist_ok=True);(out/'reply-diagnostic.json').write_text(json.dumps(trace,ensure_ascii=False,indent=2),encoding='utf-8')
 if not s.get('reply_context'):print('Reply diagnostic:',[{k:v for k,v in row.items() if k!='content'} for row in trace],flush=True)
 if trace and trace[-1].get('content'):Reply.model_validate_json(trace[-1]['content'])
 assert s['visit_recommendations'][0]['place_ids'][0]=='gz-museum'
 assert s.get('reply_context') is not None,'Reply fell back; no grounded model ranking'
 assert '深圳北站' not in reply
 out=Path('data/qa27');out.mkdir(exist_ok=True);(out/'reply-mini.json').write_text(json.dumps({'passed':True,'reply':reply,'ordered_ids':s['visit_recommendations'][0]['place_ids'],'context':s['reply_context']},ensure_ascii=False,indent=2),encoding='utf-8');print('DESTINATION REPLY REAL MINI: PASS')
if __name__=='__main__':asyncio.run(main())
