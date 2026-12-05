"""Semantic consent check for selecting concrete options; no phrase-matching policy."""
import json
from .config import model_base,setting

async def review_selection(calls,s,text,dialogue):
 from . import agent
 targets=[c for c in calls if c['function']['name'] in ('schedule_place','choose_place','apply_transport') or c['function']['name']=='food' and json.loads(c['function']['arguments']).get('action')=='choose']
 if not targets:return
 schema={'type':'object','properties':{'decisions':{'type':'array','items':{'type':'object','properties':{'call_id':{'type':'string'},'approved':{'type':'boolean'},'reason':{'type':'string'}},'required':['call_id','approved','reason'],'additionalProperties':False}}},'required':['decisions'],'additionalProperties':False}
 payload={'current_request':text,'dialogue':dialogue,'profile':s['profile'],'proposed_selections':targets}
 async with agent.httpx.AsyncClient(timeout=15) as client:
  r=await client.post(model_base().rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+agent.model_key()},json={'model':setting('LLM_MODEL','gpt-4.1-mini'),'response_format':{'type':'json_schema','json_schema':{'name':'selection_consent','strict':True,'schema':schema}},'temperature':0,'max_tokens':650,'messages':[{'role':'system','content':'审核每个具体选项是否获得本轮用户明确采用/加入/安排的授权。不要执行或回答用户。提出意见、询问比较、指出地点不对、请求更多推荐、引用卡片或提及名称都不是选择。历史选择不能授权本轮新增其他点/车次，也不能把第三天返程意向当成选好某班次。用户明确指定要去的具名地点可以加入；模糊活动只能推荐。短确认结合dialogue.pending的pending_request原文及pending_question审核；提问的简写不取消原文已经明确点名和安排的事项，但不得超出其范围。为每个proposed_selections给一条decision；不明确授权的approved=false并简述原因。'},{'role':'developer','content':json.dumps(payload,ensure_ascii=False)},{'role':'user','content':text}]})
  r.raise_for_status();rows=json.loads(r.json()['choices'][0]['message']['content'])['decisions']
 expected={c['id'] for c in targets}
 if {x['call_id'] for x in rows}!=expected:raise ValueError('具体选项的采用依据尚不完整，请保留推荐，不执行加入。')
 rejected=[x['reason'] for x in rows if not x['approved']]
 if rejected:raise ValueError('本轮尚未授权采用这些具体内容：'+'；'.join(rejected)+'。应继续理解意见并检索/比较推荐，不写入节点或时间占用。')
