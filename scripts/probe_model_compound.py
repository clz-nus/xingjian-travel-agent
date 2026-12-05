import asyncio,json
from pathlib import Path
from backend.app.agent import understand
from backend.app.state import normalize
from backend.app.trip_brief import current_memory
r=Path(__file__).resolve().parents[1];s=normalize(json.loads((r/'data/qa07/state.json').read_text(encoding='utf-8')));s['current_memory']=current_memory(s)
import backend.app.agent as agent
original=agent.parse_decision
def inspect_parse(content):
 (r/'data/qa07/model-response.json').write_text(content,encoding='utf-8')
 return original(content)
agent.parse_decision=inspect_parse
async def run():
 text='在西湖湖滨之后加入一个自由节点，内容是给老人休息，安排35分钟；出行是两位成人加一位老人，饮食清淡，偏好经济舒适。'
 result=await understand({'session':s,'text':text,'refs':['demo:westlake']});d=result['decision'];
 from backend.app.agent import execute
 executed=await execute({'session':s,'decision':d,'text':text,'refs':['demo:westlake']})
 assert any(pid.startswith('custom:') and s['stop_settings'][pid]['minutes']==35 for pid in s['stop_ids'])
 assert s['trip_brief']['adults']==2 and s['trip_brief']['seniors']==1
 print(json.dumps({'engine':result['engine'],'free_nodes':[x.model_dump() for x in d.free_nodes],'brief_patch':d.brief_patch,'warning':result.get('warning',''),'diagnostic':result.get('model_diagnostic','')},ensure_ascii=True))
asyncio.run(run())
