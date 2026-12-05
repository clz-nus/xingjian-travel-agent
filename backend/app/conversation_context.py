"""Current facts and calendar for the semantic agent; no pre-parsed intent."""


def model_context(s,text):
 from datetime import date,timedelta,datetime,timezone
 start=s['profile'].get('date','')
 calendar=[{'day':i,'date':(date.fromisoformat(start)+timedelta(days=i-1)).isoformat() if start else None} for i in range(1,s['trip_brief']['days']+1)]
 return {'temporal_context':{'today':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'trip_start_date':start,'planned_days':s['trip_brief']['days'],'viewing_day':s['active_day'],'day_calendar':calendar},
  'last_semantic_turn':s.get('conversation_state',{}),
  'recommendation_context':{'last_search':s.get('last_search'), 'visit_groups':[{k:g.get(k) for k in ('day','city','goal')} for g in s.get('visit_recommendations',[])]},
  'committed_transport':[{'segment_id':key,**{k:r.get(k) for k in ('origin_city','destination_city','day','placement','label','managed_ids')}} for key,r in s.get('applied_arrivals',{}).items()],
  'current_day_timelines':[{'day':d['day'],'date':d.get('date'),'finish_time':d.get('finish_time'),'stops':[{'id':t['place_id'],'name':s['place_archive'].get(t['place_id'],{}).get('name'),'city':s['place_archive'].get(t['place_id'],{}).get('city'),**{k:t.get(k) for k in ('arrival','departure','arrival_day_offset','departure_day_offset','kind','minutes')}} for t in d.get('stops',[])]} for d in (s.get('plan') or {}).get('days',[])]}


def dialogue_context(s):
 """Small conversational thread beside authoritative facts, never a second settings copy."""
 previous=s.get('conversation_state') or {}
 pending={k:previous.get(k) for k in ('pending_request','pending_question','semantic_frame') if previous.get(k)} if previous.get('pending_question') else {}
 return {'pending':pending,'recent_user_messages':[{'text':m.get('text','')} for m in s.get('messages',[]) if m.get('role')=='user'][-3:] if pending else [],'recent_dialogue':([{'role':m['role'],'text':m.get('text','')[:700]} for m in s.get('messages',[]) if m.get('role') in ('user','assistant') and m.get('kind')!='day_feedback' and m.get('engine')!='日程评价'][-2:] if s.get('visit_recommendations') or s.get('meal_suggestions') or s.get('web_research') else []),'recent_knowledge':{key:(s.get('web_research') or {}).get(key) for key in ('query','summary','day','source_ids')} if s.get('web_research') else {},'last_action':{'understanding':previous.get('understanding',''),'referents':previous.get('referents',[])}}
