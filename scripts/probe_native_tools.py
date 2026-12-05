"""Native tool calling capability probe using synthetic facts only."""
import asyncio,json
from backend.app import agent
from backend.app.config import model_base,setting,ROOT
from scripts.probe_conversation_experience import fixture
TIME={'type':'object','properties':{'reference':{'type':'string','enum':['trip_start','trip_ordinal','today_offset','calendar_date','previous_leg','arrival_offset','last_day']},'value':{'type':'integer'},'date':{'type':'string'},'period':{'type':'string','enum':['unspecified','morning','noon','afternoon','evening']},'earliest_time':{'type':'string'}},'required':['reference','period']}
def tool(name,description,properties,required):return {'type':'function','function':{'name':name,'description':description,'parameters':{'type':'object','properties':properties,'required':required}}}
TOOLS=[tool('compare_transport','查询并比较一段实际出行方案；只比较，不应用。',{'origin_city':{'type':'string'},'destination_city':{'type':'string'},'purpose':{'type':'string','enum':['outbound','return','transfer']},'timing':TIME,'modes':{'type':'array','items':{'type':'string','enum':['rail','flight','driving']}},'preferences_to_consider':{'type':'string'}},['origin_city','destination_city','purpose','timing']),tool('plan_visits','在指定行程天根据用户要求补排真实游玩地点，保留已有安排。',{'city':{'type':'string'},'days':{'type':'array','items':{'type':'integer'}},'goal':{'type':'string'},'timing':TIME},['city','days','goal'])]
async def main():
 out=[]
 for text in ['帮我查询一下莆田到深圳比较好的出行方式','第二天我想下午回莆田，早上在深圳再玩会，你先帮我推荐一下合适的返回莆田的交通方式']:
  s=fixture();payload={'profile':{k:v for k,v in s['profile'].items() if k!='transport'},'preferences':s['trip_brief'],'user':text,'today':'2026-12-02'}
  async with agent.httpx.AsyncClient(timeout=25) as client:
   r=await client.post(model_base().rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+agent.model_key()},json={'model':setting('LLM_MODEL','gpt-4.1-mini'),'temperature':0,'max_tokens':1000,'tools':TOOLS,'tool_choice':'auto','messages':[{'role':'system','content':'你是旅行助手，理解当前请求后选择并编排工具调用。沿用已填日期和偏好，只问确实缺失的信息。行程序数相对旅行首日，相对今天用today_offset；去程未另定时间时可用trip_start。日期和时段约束写入工具参数。只查询交通时不额外排景点；要求安排游玩和返程时覆盖两者。不得编造车次或假称已查询。'},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}]})
   r.raise_for_status();data=r.json();out.append({'text':text,'model':data.get('model'),'message':data['choices'][0]['message']})
 (ROOT/'data/qa18/native-tools.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(out,ensure_ascii=True))
if __name__=='__main__':asyncio.run(main())
