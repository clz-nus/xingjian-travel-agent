"""Compatibility for keyless demo fixtures only; never called by the online agent."""
import re
import json
from datetime import datetime,timezone,timedelta
from .agent import Decision,DecisionStep,StopUpdate,MealRequest,MealChoice,FreeNode,ProfilePatch,SelectionChange
from .transport_geography import city_name
from .providers import distance_m
from .insertions import requested_placement,authorized_order,ordered_insertion

def interpret(state):
 from .agent import Decision,rule_decision,orchestrate_decision
 from .stop_placement import requested_move
 from .transport_choices import requested_choice
 move=requested_move(state['session'],state['text'],state.get('refs',[]))
 if move and not re.search(r'然后|同时|并且|返程|返回|回[\u4e00-\u9fff]{2,8}',state['text']):return Decision(intent='update',move_request=move)
 d=rule_decision(state);choice=requested_choice(state['session'],state['text'])
 if choice is not None:
  d.journey_action=choice;d.intent='transport';d=orchestrate_decision(d,state['session'],state['text'])
 return d


CITIES=('杭州','上海','北京','南京','苏州','成都','广州','深圳','西安','武汉','重庆','长沙','厦门','青岛','珠海','佛山','东莞','惠州')
PERIODS={'早上':'09:00','上午':'09:00','中午':'12:00','下午':'14:00','晚上':'18:00','傍晚':'17:00'}


def _rule_decision(state):
    text=state['text'].strip()
    s=state['session']
    chinese={'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10}
    def number(value):return int(value) if value.isdigit() else chinese.get(value,1)
    day_match=re.search(r'第\s*(\d+|[一二三四五六七八九十两])\s*天',text)
    day_number=number(day_match[1]) if day_match else s.get('active_day',1)
    if re.search(r'休息|自由节点|自由时间|自定义节点',text) and re.search(r'加|插入|安排|之后|后面|之前|前面|开始|最后',text) and not re.search(r'修改|改成|删除|移到',text):
        duration=re.search(r'(\d+)\s*(分钟|小时)',text)
        minutes=int(duration[1])*(60 if duration[2]=='小时' else 1) if duration else 30
        placement=requested_placement(s,text,day_number,'')
        if placement or not s['stop_ids']:
            quoted=re.search(r'[“「"](.+?)[”」"]',text) or re.search(r'内容(?:是|为|：|:)([^，,；;。]+)',text)
            remaining='；'.join(segment for segment in re.split('[，,；;。]',text) if not re.search(r'休息|自由节点|自由时间|自定义节点',segment))
            combined=rule_decision({**state,'text':remaining}) if remaining.strip() else Decision(intent='update')
            combined.free_nodes=[FreeNode(content=quoted[1] if quoted else '',minutes=minutes,day=day_number,position=(placement or {}).get('position','start'),after_id=(placement or {}).get('after_id',''))]
            if combined.intent=='chat':combined.intent='update'
            return combined
    pending_day=next((day for day in (s.get('plan') or {}).get('days',[]) if day['day']==day_number and day['assessment'].get('needs_confirmation')),None)
    if pending_day and not s.get('pending_change') and text in ('确认','保留','可以','就这样'):
        return Decision(intent='update',load_action='accept',load_day=day_number)
    if pending_day and any(word in text for word in ('保留当天','负荷可以','接受负荷','就这么多','确认负荷','保留高负荷')):
        return Decision(intent='update',load_action='accept',load_day=day_number)
    if any(word in text for word in ('接受换天','按换天','移到下一天','同意换天')):
        return Decision(intent='update',load_action='move',load_day=day_number)
    if any(word in text for word in ('刷新天气','查天气','看天气','天气怎么样','天气如何')):
        return Decision(intent='chat',refresh_weather=True)
    if any(word in text for word in ('当天排好了','这天排好了','第一天排好了','评价这一天','评价当天')):
        return Decision(intent='chat',complete_day=True,load_day=day_number)
    if ('归档' in text or '收藏' in text and '行程' in text) and not any(word in text for word in ('引用','参考','新建')):
        title=re.search(r'(?:归档|收藏).*?(?:命名为|名为|叫)[“\"「]?(.+)',text)
        return Decision(intent='archive',archive_title=title[1].strip('”\"」 ') if title else '')
    if '导出' in text:
        return Decision(intent='export',export_format='pdf' if 'pdf' in text.lower() else 'text' if any(w in text.lower() for w in ('text','txt','文本')) else 'json' if 'json' in text.lower() else 'markdown')
    if any(word in text for word in ('引用归档','参考归档','基于归档')):
        aid=next((a['id'] for a in state.get('available_archives',[]) if a['id'] in text or a['title'] in text),'')
        return Decision(intent='reference',archive_id=aid)
    brief={}
    days=re.search(r'(\d+|[一二三四五六七八九十两])\s*(?:天|日)(?:游|行程|旅行|时间|假期)?',text)
    if days and not (day_match and days.start()==day_match.start()+1):brief['days']=number(days[1])
    for key,words in [('adults','成人|成年人|大人'),('seniors','老人|老年人|长辈'),('children','小孩|儿童|孩子'),('pets','宠物|狗|猫')]:
        match=re.search(r'(\d+|[一二三四五六七八九十两])\s*(?:个|位|名|只)?(?:'+words+')',text)
        if match:brief[key]=number(match[1])
        elif re.search(r'(?:没有|不带|无)(?:'+words+')',text):brief[key]=0
    budget=re.search(r'(?:人均|每人|预算)[^\d]{0,5}(\d+(?:\.\d+)?)',text)
    if '预算' in text and any(word in text for word in ('清空','待定','不限')):brief['budget_per_person']=None
    if budget:
        target=re.search(r'(?:人均|每人|预算)[^，。；,]{0,25}?(?:改为|改成|调整为|设为|改到)[^\d]{0,4}(\d+(?:\.\d+)?)',text)
        brief['budget_per_person']=float(target[1] if target else budget[1])
    mentioned=[word for word in ('休闲','轻奢','舒适','经济','深度','摄影','亲子') if word in text]
    removed=[word for word in mentioned if re.search(r'(?:不要|不想|不选|不考虑|取消|不喜欢)[^，,。；]{0,3}'+word,text)]
    styles=[word for word in mentioned if word not in removed]
    if styles:brief['styles']=styles
    elif removed:brief['styles']=[word for word in s.get('trip_brief',{}).get('styles',[]) if word not in removed]
    limit=re.search(r'每天.{0,8}?(?:上限|最多|不超过|控制在)[^\d]{0,3}(\d+(?:\.\d+)?)\s*小时',text)
    if limit:brief['max_daily_hours']=float(limit[1])
    walking=re.search(r'步行.{0,8}?(?:上限|最多|不超过|控制在)[^\d]{0,3}(\d+)\s*分钟',text)
    if walking:brief['walking_limit_minutes']=int(walking[1])
    if any(word in text for word in ('关闭自动推荐','不要自动推荐')):brief['auto_recommendations']=False
    if any(word in text for word in ('开启自动推荐','打开自动推荐')):brief['auto_recommendations']=True
    if '慢节奏' in text or '休闲一点' in text:brief['pace']='休闲'
    if '紧凑' in text:brief['pace']='紧凑'
    for segment in re.split('[，,；;。]',text):
        if segment.startswith(('饮食','口味','忌口')):
            value=re.sub(r'^(?:饮食|口味|忌口)(?:偏好)?(?:改为|改成|调整为|是|为|：|:)?','',segment).strip()
            brief['dietary']='' if value in ('无','没有','清空','不限') else value[:300]
        elif not s.get('trip_brief',{}).get('dietary') and any(word in segment for word in ('不吃','吃素','素食','过敏')):
            brief['dietary']=segment[:300]
    if '轮椅' in text or '无障碍' in text:brief['accessibility']=not any(word in text for word in ('不需要','不用'))
    if s.get('pending_insertions') and any(word in text for word in ('取消加入','不加了','不加入','算了不加')):
        return Decision(intent='cancel')
    if text in ('确认','好的','好','可以','就这样','没问题','同意','按这个来','确认修改','确认行程','就按这个行程','行程确定了','确定行程'):
        return Decision(intent='confirm')
    if s.get('pending_change') and any(w in text for w in ('取消','不用改','不改了')):
        return Decision(intent='cancel')
    patch={}
    from .cities import city_roles
    roles=city_roles(text)
    city=roles.get('city') or s['profile']['city'] or next((c for c in CITIES if c in text),'')
    patch.update(roles)
    day=re.search(r'\d{4}-\d{2}-\d{2}',text)
    if day:
        patch['date']=day.group()
    elif '明天' in text or '后天' in text or '今天' in text:
        offset=2 if '后天' in text else 1 if '明天' in text else 0
        patch['date']=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=offset)).date().isoformat()
    if any(w in text for w in ('开车','自驾','驾车','打车','出租车')):
        patch['transport']='driving'
    elif '步行' in text:
        patch['transport']='walking'
    stops=s.get('stop_ids',[])
    archive=s.get('place_archive') or {p['id']:p for p in s.get('places',[])}
    updates=[]
    for pid in list(dict.fromkeys(stops+state.get('refs',[]))):
        p=archive.get(pid,{})
        name=p.get('name','')
        alias=name.removeprefix(p.get('city','').removesuffix('市'))
        matched=next((n for n in (name,alias) if n and n in text),None)
        if not matched:
            continue
        segment=text.split(matched,1)[1].split('，')[0].split('；')[0].split('。')[0]
        data={'place_id':pid,'source':'用户设置'}
        requested_day=re.search(r'第\s*(\d+|[一二三四五六七八九十两])\s*天',segment)
        if requested_day:data['day']=number(requested_day[1])
        time=re.search(r'(?<!\d)([01]?\d|2[0-3])[:：]([0-5]\d)',segment)
        period=next((value for key,value in PERIODS.items() if key in segment),None)
        if time:
            data['not_before']=f'{int(time[1]):02d}:{time[2]}'
        elif period:
            data['not_before']=period
        duration=re.search(r'(\d+(?:\.\d+)?)\s*(分钟|小时)',segment)
        if duration:
            data['minutes']=round(float(duration[1])*(60 if duration[2]=='小时' else 1))
        else:
            chinese_duration=re.search(r'(半|一|两|二|三|四|五|六)(?:个)?(半)?(?:小时|钟头)',segment)
            if chinese_duration:
                hours=.5 if chinese_duration[1]=='半' else number(chinese_duration[1])+(.5 if chinese_duration[2] else 0)
                data['minutes']=round(hours*60)
        if len(data)>2:
            updates.append(StopUpdate(**data))
    if '其他' in text or '其余' in text:
        tail=re.split('其他|其余',text,maxsplit=1)[-1]
        periods=[v for k,v in PERIODS.items() if k in tail]
        remaining=[pid for pid in stops if pid not in {u.place_id for u in updates}]
        for pid,value in zip(remaining,periods):
            updates.append(StopUpdate(place_id=pid,not_before=value,source='用户设置'))
    all_minutes=re.search(r'(?:每个|各个|每一[个站]).{0,10}?(\d+(?:\.\d+)?)\s*(分钟|小时)',text)
    if all_minutes:
        count=round(float(all_minutes[1])*(60 if all_minutes[2]=='小时' else 1))
        by_id={u.place_id:u.model_dump(exclude_unset=True) for u in updates}
        updates=[StopUpdate(**{**by_id.get(pid,{}),'place_id':pid,'minutes':count,'source':'用户设置'}) for pid in stops]
    has_meal_time=any(word in text for word in ('午饭','午餐','中饭','晚饭','晚餐'))
    if not updates and not has_meal_time:
        times=re.findall(r'(?<!\d)([01]?\d|2[0-3])[:：]([0-5]\d)',text)
        if len(times)>=2:
            patch.update(start_time=f'{int(times[0][0]):02d}:{times[0][1]}',end_time=f'{int(times[1][0]):02d}:{times[1][1]}')
        elif times:
            key='end_time' if any(w in text for w in ('结束','返程','回来')) else 'start_time'
            patch[key]=f'{int(times[0][0]):02d}:{times[0][1]}'
    for segment in re.split('[，,；;。]',text):
        times=re.findall(r'(?<!\d)([01]?\d|2[0-3])[:：]([0-5]\d)',segment)
        if not times:
            continue
        if any(word in segment for word in ('开始','出发','出门')):
            patch['start_time']=f'{int(times[0][0]):02d}:{times[0][1]}'
        if any(word in segment for word in ('结束','返程','回来')):
            patch['end_time']=f'{int(times[-1][0]):02d}:{times[-1][1]}'
    meals=[]
    for kind,words in [('lunch',('午饭','午餐','中饭')),('dinner',('晚饭','晚餐'))]:
        if any(word in text for word in words):
            meal=MealRequest(kind=kind)
            for segment in re.split('[，,；;。]',text):
                if not any(word in segment for word in words):
                    continue
                times=list(re.finditer(r'(?<!\d)([01]?\d|2[0-3])[:：]([0-5]\d)',segment))
                requested_day=re.search(r'第\s*(\d+|[一二三四五六七八九十两])\s*天',segment)
                if requested_day:meal.day=number(requested_day[1])
                if len(times)==1:
                    time=times[0]
                    meal.time=f'{int(time[1]):02d}:{time[2]}'
            meals.append(meal)
    refs=state.get('refs',[])
    if meals and refs and any(word in text for word in ('这家','选','加入','定这','用这')):
        restaurant=next((pid for pid in refs if any(word in archive.get(pid,{}).get('category','') for word in ('餐','美食'))),None)
        if restaurant:
            return Decision(intent='update',meal_choices=[MealChoice(kind=meal.kind,day=meal.day or day_number,place_id=restaurant) for meal in meals],profile_patch=patch)
    if any(w in text for w in ('移除','删掉','不去')):
        removed=refs or [pid for pid,p in archive.items() if p['name'] in text]
        if removed:
            return Decision(intent='plan',selected_place_ids=[pid for pid in stops if pid not in removed],stop_updates=updates,meal_requests=meals)
    if refs and any(word in text for word in ('加入','加上','添加')):
        ids=list(stops)
        for pid in refs:
            if pid in ids:continue
            placement=requested_placement(s,text,day_number,pid)
            if placement:
                ids=ordered_insertion({**s,'stop_ids':ids},pid,day_number,placement['position'],placement.get('after_id',''))
            else:ids.append(pid)
        return Decision(intent='plan',selected_place_ids=ids,stop_updates=updates,profile_patch=patch,brief_patch=brief)
    if day_match and not any('day' in u.model_fields_set for u in updates) and any(word in text for word in ('移到','放到','改到')):
        targets=state.get('refs',[]) or [pid for pid,p in archive.items() if p['name'] in text or p['name'].removeprefix(p.get('city','').removesuffix('市')) in text]
        by_id={u.place_id:u.model_dump(exclude_unset=True) for u in updates}
        updates=[StopUpdate(**{**by_id.get(pid,{}),'place_id':pid,'day':day_number}) for pid in targets]
    for meal in meals:
        if meal.day is None:meal.day=day_number
    if any(word in text for word in ('每天','每一天','这几天')) and meals:
        meals=[MealRequest(**{**meal.model_dump(),'day':day}) for day in range(1,s.get('trip_brief',{}).get('days',1)+1) for meal in meals]
    if updates or patch or brief or day_match or (meals and stops):
        return Decision(intent='update',profile_patch=patch,stop_updates=updates,meal_requests=meals,city=city,brief_patch=brief,active_day=day_number if day_match and not updates else None)
    if any(w in text for w in ('规划','安排行程','加入行程','生成行程','这几个地方','这些地方')):
        selected=refs or stops or s.get('selected_ids',[]) or s.get('candidate_ids',[])[:3]
        return Decision(intent='plan',selected_place_ids=selected,city=city,meal_requests=meals)
    if any(w in text for w in ('附近','周边')):
        return Decision(intent='nearby' if stops or refs else 'search',city=city,query='餐厅' if any(w in text for w in ('餐','吃','美食')) else '咖啡' if '咖啡' in text else '景点',meal_requests=meals)
    if any(w in text for w in ('出行方式','交通','怎么去')):
        return Decision(intent='transport')
    if any(w in text for w in ('你好','谢谢')) and len(text)<15:
        return Decision(reply='可以随时找地点、安排时间、加餐厅或换交通，不必按固定顺序。')
    return Decision(intent='search',city=city,query='餐厅' if any(w in text for w in ('餐','吃','美食')) else '公园' if '公园' in text else '博物馆' if any(w in text for w in ('博物馆','展')) else '景点',meal_requests=meals)


def rule_decision(state):
    d=_rule_decision(state)
    if d.intent in ('archive','export') or d.refresh_weather:
        remaining=re.sub(r'(?:并|再|然后|顺便)?(?:导出(?:为|成)?\s*(?:pdf|PDF|txt|TXT|text|JSON|json|纯文本|文本|Markdown)?(?:格式|文件|行程)?|(?:刷新|查看|查询|查|看)?天气(?:预报)?|(?:归档|收藏)(?:当前|这份|本次)?行程)','',state['text']).strip('，,；;。 ')
        if remaining and remaining!=state['text']:
            extra=_rule_decision({**state,'text':remaining})
            d.profile_patch=ProfilePatch(**{**extra.profile_patch.model_dump(exclude_none=True),**d.profile_patch.model_dump(exclude_none=True)})
            d.brief_patch={**extra.brief_patch,**d.brief_patch};d.meal_requests+=extra.meal_requests;d.stop_updates+=extra.stop_updates;d.free_nodes+=extra.free_nodes
    return orchestrate_decision(d,state['session'],state['text'])


def orchestrate_decision(d,s,text,fallback=None):
    from .cities import city_roles
    roles=city_roles(text)
    from .offline_interpreter import stay_request
    goal=stay_request(s,text)
    from .transport_context import requested_transport
    route_request=requested_transport(s,text)
    if route_request:
        d.transport_request=route_request
        if not re.search(r'应用|采用|选用|就用',text):
            d.journey_action={}
            for task in d.tasks:task.journey_action={}
        protected={pid for record in s.get('applied_arrivals',{}).values() for pid in record.get('managed_ids',[])}
        for item in [d,*d.tasks]:
            item.stop_updates=[u for u in item.stop_updates if u.place_id not in protected or s['place_archive'][u.place_id]['name'] in text]
        roles={}
        for item in [d,*d.tasks]:
            item.profile_patch=ProfilePatch(**{k:v for k,v in item.profile_patch.model_dump(exclude_none=True).items() if k not in ('city','origin_city','date','start_time','end_time')})
            item.city=s['profile']['city'];item.active_day=None
            if not goal.get('days') and not re.search('天数|总共|延长|缩短',text):item.brief_patch.pop('days',None)
        if not goal['plan_visits'] and not re.search(r'推荐|搜索|找.*景|景点推荐',text):
            d.tasks=[t for t in d.tasks if t.intent not in ('search','nearby','plan')]
            d.intent='transport';d.selected_place_ids=None
    if goal.get('days'):d.brief_patch['days']=goal['days']
    patch=d.profile_patch.model_dump(exclude_none=True)
    if route_request:
        from .transport_context import regular_ids,area
        cities=[s['place_archive'][pid].get('city','') for pid in regular_ids(s)]
        if cities and area(max(set(cities),key=cities.count))==area(route_request['origin_city']):patch['city']=max(set(cities),key=cities.count)
    patch.update(roles)
    saved_city=s['profile'].get('city','')
    if not roles.get('city'):
        proposed=patch.get('city') or d.city
        if proposed and proposed!=saved_city and proposed not in text:
            patch.pop('city',None);d.city=saved_city
            for task in d.tasks:
                if task.city==proposed:task.city=saved_city
    d.profile_patch=ProfilePatch(**patch)
    if roles.get('city'):d.city=roles['city']
    target=roles.get('city') or patch.get('city') or d.city or s['profile'].get('city','')
    if d.journey_action and not any(t.journey_action for t in d.tasks):d.tasks.append(DecisionStep(intent='transport',journey_action=d.journey_action))
    original_updates=list(d.stop_updates)
    original_free=list(d.free_nodes)
    if d.query.strip().removesuffix('市')==target.removesuffix('市') and target:d.query='景点'
    steps=list(d.tasks)
    for task in steps:
        if task.intent in ('search','nearby') and task.query.strip().removesuffix('市')==target.removesuffix('市') and target:task.query='景点'
    for t in steps:
        child=t.profile_patch.model_dump(exclude_none=True)
        if roles.get('city') and child.get('city')==roles.get('origin_city'):child['city']=roles['city']
        patch={**child,**patch}
        d.brief_patch={**t.brief_patch,**d.brief_patch}
        d.stop_updates+=t.stop_updates
        d.free_nodes+=t.free_nodes
        t.profile_patch=ProfilePatch();t.brief_patch={};t.stop_updates=[];t.free_nodes=[]
    d.profile_patch=ProfilePatch(**patch)
    from .preference_policy import protect_changes
    protect_changes(d,s,text,fallback)
    patch=d.profile_patch.model_dump(exclude_none=True)
    updates={u.place_id:u.model_dump(exclude_unset=True) for u in d.stop_updates}
    for u in original_updates:updates[u.place_id]={**updates.get(u.place_id,{}),**u.model_dump(exclude_unset=True)}
    d.stop_updates=[StopUpdate.model_validate(u) for u in updates.values()]
    if original_free:
        explicit={(n.day,n.position,n.after_id) for n in original_free}
        d.free_nodes=original_free+[n for n in d.free_nodes if (n.day,n.position,n.after_id) not in explicit]
    unique={}
    for node in d.free_nodes:unique[(node.day,node.position,node.after_id,node.content,node.minutes)]=node
    d.free_nodes=list(unique.values())
    def has_search(food=False):
        return any(t.intent in ('search','nearby') and (any(w in t.query for w in ('餐','美食','吃'))==food) for t in steps)
    if roles.get('city'):
        for t in steps:
            if t.intent in ('search','nearby') and (not t.city or t.city==roles.get('origin_city')):t.city=target
    if d.intent in ('search','nearby') and not any(t.intent==d.intent and t.query==(d.query or '景点') for t in steps):
        steps.insert(0,DecisionStep(intent=d.intent,query=d.query or '景点',city=target))
    scene=bool(re.search(r'景点|景区|好玩|博物馆|公园|游玩|旅游|在.{2,8}玩|去.{2,8}玩',text))
    scene=scene and (not s.get('stop_ids',[]) or bool(roles.get('city')) or bool(re.search(r'(?:找|推荐|搜索|看看)[^，,；;。]{0,10}(?:景点|景区|公园|博物馆|游玩|好玩)|(?:景点|公园|博物馆)[^，,；;。]{0,6}(?:推荐|有哪些)',text)))
    if scene and not has_search():steps.insert(0,DecisionStep(intent='search',query='博物馆' if '博物馆' in text else '公园' if '公园' in text else '景点',city=target))
    meals={((m.day or s.get('active_day',1)),m.kind):m for t in steps for m in t.meal_requests}
    for m in [*d.meal_requests,*((fallback.meal_requests) if fallback else [])]:meals.setdefault((m.day or s.get('active_day',1),m.kind),m)
    for kind,words in [('lunch',('午饭','午餐','中饭')),('dinner',('晚饭','晚餐'))]:
        if any(w in text for w in words):meals.setdefault((s.get('active_day',1),kind),MealRequest(kind=kind,day=s.get('active_day',1)))
    for t in steps:t.meal_requests=[]
    if meals:
        steps=[t for t in steps if not(t.intent in ('search','nearby') and re.fullmatch(r'(?:午餐|晚餐|午饭|晚饭)(?:清淡|餐厅|推荐)?',t.query))]
        steps.append(DecisionStep(intent='update',meal_requests=list(meals.values())))
    if not meals and re.search(r'美食|餐厅|吃饭',text) and not has_search(True):steps.append(DecisionStep(intent='search',query='餐厅',city=target))
    origin=roles.get('origin_city') or patch.get('origin_city') or s['profile'].get('origin_city','')
    intercity=bool(origin and target and origin.removesuffix('市')!=target.removesuffix('市'))
    arrival=not(d.journey_action.get('action') in ('select','apply')) and (bool(route_request) or intercity and (bool(roles) or bool(re.search(r'动车|高铁|飞机|航班|往返|跨市|跨省|交通|怎么去',text))))
    if arrival and not any(t.arrival_advice for t in steps):steps.append(DecisionStep(intent='transport',arrival_advice=True))
    if (d.refresh_weather or re.search(r'天气|预报',text)) and not any(t.refresh_weather for t in steps):steps.append(DecisionStep(refresh_weather=True))
    if re.search(r'导出',text) and not any(t.intent=='export' for t in steps):
        fmt='pdf' if 'pdf' in text.lower() else 'text' if re.search(r'txt|text|文本',text.lower()) else 'json' if 'json' in text.lower() else 'markdown'
        steps.append(DecisionStep(intent='export',export_format=fmt))
    if d.intent in ('archive','reference') and steps and not any(t.intent==d.intent for t in steps):steps.append(DecisionStep.model_validate(d.model_dump(exclude={'tasks','meal_requests','refresh_weather','profile_patch','brief_patch','stop_updates','free_nodes'})))
    full_plan=goal['plan_visits'] or bool(re.search(r'(?:规划|安排|生成|制定|做)[^，,；;。]{0,12}(?:行程|路线|日游|旅行计划)',text))
    full_plan=full_plan and (not d.selected_place_ids or goal.get('days') is not None)
    if full_plan and not any(t.intent=='plan' for t in steps):
        if not has_search():steps.insert(0,DecisionStep(intent='search',query='景点',city=target))
        steps.append(DecisionStep(intent='plan',use_search_results=True))
    if full_plan:
        for task in steps:
            if task.intent=='plan':task.use_search_results=True
        if not has_search():steps.insert(0,DecisionStep(intent='search',query='景点',city=target))
        d.selected_place_ids=None
    explicit_edit=full_plan or bool(re.search(r'规划|安排行程|制定|生成|加入|删除|移除|调整|修改|改为|排序|这几个地方|这些地方',text))
    if not explicit_edit:
        steps=[t for t in steps if t.intent!='plan']
        if d.intent=='plan':d.intent='chat';d.selected_place_ids=None
    if arrival:steps=[t for t in steps if not(t.intent=='transport' and not t.arrival_advice and not t.journey_action)]
    steps=[t for t in steps if t.intent!='update' or t.meal_requests or t.meal_choices or t.profile_patch.model_fields_set or t.brief_patch or t.stop_updates or t.free_nodes or t.journey_action or t.selection_changes or t.active_day]
    def order(t):
        if t.intent in ('search','nearby'):return 0 if not any(w in t.query for w in ('餐','美食','吃')) else 2
        if t.intent=='plan':return 1
        if t.meal_requests or t.meal_choices:return 2
        if t.arrival_advice:return 3
        if t.refresh_weather:return 4
        if t.intent in ('export','archive'):return 6
        return 1
    steps.sort(key=order)
    # A single legacy operation keeps its existing interaction; composites execute via the task runner.
    if len(steps)>1 or d.tasks or any(t.arrival_advice for t in steps) or steps and bool(patch or d.brief_patch or d.free_nodes):
        if len(steps)>20:raise ValueError('本轮任务超过 20 项，请拆成两次请求；当前安排尚未改动。')
        d.tasks=steps
        d.meal_requests=list(meals.values());d.refresh_weather=False
    return d



def stay_request(s,text):
 from .transport_context import number
 match=re.search(r'(?:游玩|玩|游览|旅游|停留|待|住)(?:上|个|共|总共)?\s*([一二三四五六七八九十两\d]+)\s*(?:天|日)',text)
 if not match:match=re.search(r'(?<![第一二三四五六七八九十两\d])([一二三四五六七八九十两\d]+)\s*(?:天|日)(?:的)?(?:游|行程|旅行|旅游|安排)',text)
 days=number(match[1]) if match else None
 if days is not None and not 1<=days<=14:days=None
 from .cities import CITY
 city_match=re.search(r'(?:在|去|到)\s*('+CITY+r')\s*(?:游玩|玩|游览|旅游|停留|待|住)',text)
 city=city_name(city_match[1]) if city_match else s['profile'].get('city','')
 delegated=bool(re.search(r'帮我.{0,6}(?:安排|规划|设计|制定|做|排)|安排一下|安排下|安排行程|规划|制定.{0,6}行程|生成.{0,6}行程',text))
 visits=bool(match or city_match or re.search(r'景点|游玩|日游|游览|旅游|旅行|行程',text))
 only_transport=bool(re.search(r'只(?:查|看|比较|安排).{0,6}(?:交通|车次|航班|返程)|(?:不用|不要|暂不|别)(?:再)?(?:规划|安排|推荐).{0,4}(?:景点|游玩|行程)',text))
 return {'city':city,'days':days,'plan_visits':delegated and visits and not only_transport}


def turn_contract(s,text):
 from .transport_context import requested_transport
 stay=stay_request(s,text);route=requested_transport(s,text)
 goals=[]
 if stay['plan_visits']:goals+=['检索本次目的地的真实游玩地点','保留已确定交通和用户节点，按实际可用时间补排游玩']
 if route:goals+=['比较第 '+str(route['day'])+' 天 '+route['origin_city']+' → '+route['destination_city']+' 的'+('返程' if route['purpose']=='return' else '后续交通')]
 return {**stay,'transport_request':route or {},'required_goals':goals,'preserve_committed_transport':True,'browsing_day_is_not_travel_day':True}
