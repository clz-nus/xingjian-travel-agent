"""Execute compiled tasks and isolate failed steps in the working session."""
import copy

from .agent_models import Decision
from .providers import ProviderError
from .state import prune
from .transport_capability import compare_arrival, describe_arrival


async def execute_operations(state, execute_step):
    d=state['decision']
    if d.transport_request and (not d.tasks or not state.get('agent_owned')):
        state['session']['transport_request']=d.transport_request
        state['session'].pop('arrival_options',None)
        state['session'].pop('journey_options',None)
    if not getattr(d,'tasks',None):return await execute_step(state)
    s=state['session']
    from .recommendations import begin_turn
    begin_turn(s,d.tasks)
    answers=[];found=[];actions=[];report=[];focus='';outcomes={};outputs={};research_records=[];related_groups=[]
    if d.profile_patch.model_fields_set or d.brief_patch or d.stop_updates or d.free_nodes or d.active_day or d.selection_changes or d.selected_place_ids is not None:
        base=Decision(intent='plan' if d.selected_place_ids is not None else 'update',profile_patch=d.profile_patch,brief_patch=d.brief_patch,stop_updates=d.stop_updates,free_nodes=d.free_nodes,active_day=d.active_day,selected_place_ids=d.selected_place_ids,selection_changes=d.selection_changes,order_authorized=d.order_authorized,placements=d.placements)
        edited=await execute_step({**state,'decision':base,'warning':''})
        answers.append(edited['answer']);report.append({'task':'更新本次信息','status':'done'})
    # Filters for this turn reference the destination, not stale candidate lists or old search messages.
    tasks_by_id={task.task_id:task for task in d.tasks}
    for index,task in enumerate(d.tasks):
        label='网页资料查询' if task.web_research else '地点对比' if task.place_comparison else '应用交通方案' if task.journey_action.get('action') in ('select','apply') else '交通方案比较' if task.journey_action else '城际交通比较' if task.arrival_advice else '天气' if task.refresh_weather else '午晚餐推荐' if task.meal_requests else '地点检索 · '+(task.query or '景点') if task.intent in ('search','nearby') else '行程导出' if task.intent=='export' else '收藏行程' if task.intent=='archive' else '规划游玩行程' if task.intent=='plan' and task.use_search_results else '调整行程'
        if state.get('progress'):state['progress']('正在完成 '+str(index+1)+'/'+str(len(d.tasks))+'：'+label)
        failed_dependencies=[dep for dep in task.depends_on if outcomes.get(dep)!='done']
        if task.arrival_advice:
            # An optional venue shortlist is not a prerequisite for querying a known leg.
            failed_dependencies=[dep for dep in failed_dependencies if not (
                dep in tasks_by_id and tasks_by_id[dep].use_search_results
            )]
        if failed_dependencies:
            report.append({'task':label,'status':'blocked','reason':'前置任务尚未完成，未使用旧候选继续执行。'});outcomes[task.task_id]='blocked';continue
        before=copy.deepcopy(s)
        try:
            if len(task.target_days)==1:s['active_day']=task.target_days[0]
            if task.arrival_advice:
                result=await compare_arrival(s,task.transport_request)
                answers.append(describe_arrival(result,s['active_day']))
            else:
                refs=[pid for pid in state.get('refs',[]) if pid in s['place_archive']]
                if not refs and not state.get('agent_owned'):refs=[p['id'] for p in found if not any(w in p.get('category','') for w in ('餐','饮品'))][:3]
                step=Decision.model_validate(task.model_dump(exclude_unset=True))
                if task.intent=='plan' and (task.use_search_results or task.selected_place_ids is None and not s['stop_ids']):
                    source_places=[p for dep in task.depends_on for p in outputs.get(dep,[])] or ([] if state.get('agent_owned') else found)
                    from .recommendations import stage
                    groups=stage(s,source_places,task.target_days or d.target_days or list(range(1,s['trip_brief']['days']+1)),task.planning_goal,task.planning_start,city=task.city or next((t.city for t in d.tasks if t.task_id in task.depends_on and t.city),'') or (s.get('last_search') or {}).get('city',''))
                    step=Decision(intent='chat',reply='这些是待选地点，选好后再加入行程。')
                result=await execute_step({**state,'session':s,'decision':step,'refs':refs,'warning':''})
                if result.get('ui_action'):actions.append(result['ui_action'])
                else:
                    from .preference_policy import grounded_reply
                    answer=grounded_reply(result['answer'],s)
                    if answer:answers.append(answer)
                outputs[task.task_id]=result.get('new_places',[])
                found.extend(result.get('new_places',[]));focus=result.get('focus_place_id') or focus
            status='done'
            if task.arrival_advice and not result.get('available'):status='needs_input'
            if task.intent=='plan' and task.use_search_results and not any(g.get('choices') for g in s.get('visit_recommendations',[]) if not task.target_days or g['day'] in task.target_days):status='needs_input'
            if task.intent in ('search','nearby') and not s['profile'].get('city') and not task.city:status='needs_input'
            if task.refresh_weather and (not s['profile'].get('date') or not s['profile'].get('city')):status='needs_input'
            if task.meal_requests:
                relevant=[g for g in s['meal_suggestions'] if any(g.get('kind')==m.kind and g.get('day',1)==(m.day or s['active_day']) for m in task.meal_requests)]
                if not relevant:status='needs_input'
                elif any(g.get('status')=='unavailable' for g in relevant):status='needs_retry'
            if state.get('publish') and (task.use_search_results or task.meal_requests or task.place_comparison or task.web_research):state['publish'](s)
            if task.web_research:
                research_records.append(copy.deepcopy(s.get('web_research') or {}))
                if s.get('knowledge_recommendations'):related_groups.append(copy.deepcopy(s['knowledge_recommendations']))
            outcomes[task.task_id]=status
            report.append({'task':label,'status':status})
        except (ValueError,ProviderError) as exc:
            s.clear();s.update(before)
            error=getattr(exc,'message',str(exc))
            answers.append(label+'暂未完成：'+error+'。其他已完成的修改已保留。')
            outcomes[task.task_id]='needs_retry'
            report.append({'task':label,'status':'needs_retry','reason':error})
    if related_groups:
        merged=copy.deepcopy(related_groups[-1]);seen=set();merged['choices']=[]
        for g in related_groups:
            if g['day']!=merged['day']:continue
            for c in g['choices']:
                if c['place_id'] not in seen:merged['choices'].append(c);seen.add(c['place_id'])
        merged['choices']=merged['choices'][:12];merged['topic']='；'.join(dict.fromkeys(g['topic'] for g in related_groups if g['day']==merged['day']))
        for field in ('source_ids','anchor_ids','notes'):merged[field]=list(dict.fromkeys(v for g in related_groups if g['day']==merged['day'] for v in g.get(field,[])))
        s['knowledge_recommendations']=merged
        s['candidate_ids']=[c['place_id'] for c in merged['choices']]
    if found:
        # Each search owns its candidate replacement; never accumulate old task results.
        prune(s)
    s.pop('_collect_meals',None)
    s['task_report']=report
    if not state.get('agent_owned') and any(t.intent=='plan' and t.use_search_results for t in d.tasks):
        from .visit_draft import overview
        answers.insert(0,'当前游玩安排：\n'+overview(s))
    routes=[t.transport_request for t in d.tasks if t.arrival_advice and t.transport_request]
    if not routes and d.transport_request:routes=[d.transport_request]
    for r in routes:
        answers.insert(0,'本轮按'+('返程' if r['purpose']=='return' else '后续交通')+'处理：第 '+str(r['day'])+' 天'+('（'+r['date']+'）' if r.get('date') else '')+' '+r['origin_city']+' → '+r['destination_city']+('，不早于 '+r['not_before'] if r.get('not_before') else '')+'；保留已确定的去程，返程待你选择方案后应用。')
    from .preference_policy import trip_summary
    from .personalization import advice
    answers.append(trip_summary(s)+'\n'+'\n'.join(advice(s['trip_brief'])))
    completion='本轮任务：'+'；'.join(('✓ ' if item['status']=='done' else '待补充 · ' if item['status']=='needs_input' else '待重试 · ')+item['task'] for item in report)
    warning=state.get('warning')
    return {'session':s,'answer':completion+'\n\n'+'\n\n'.join(dict.fromkeys(answers))+(('\n\n'+warning) if warning else ''),'new_places':found,'ui_actions':actions,'ui_action':None,'focus_place_id':focus,'research_results':research_records,'executed_tasks':[t.model_dump(exclude_defaults=True) for t in d.tasks if outcomes.get(t.task_id)=='done']}
