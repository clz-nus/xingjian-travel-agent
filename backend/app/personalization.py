"""Preference-aware retrieval and transparent candidate ranking."""
import re

def queries(brief):
 dietary=brief.get('dietary','');interests=' '.join(brief.get('interests',[])+brief.get('purposes',[]))
 food='素食餐厅' if re.search(r'素食|吃素|纯素',dietary) else '清真餐厅' if '清真' in dietary else '餐厅'
 if any(w in interests for w in ('博物','历史','文化','看展')):sights='博物馆'
 elif any(w in interests for w in ('自然','山水','摄影')) and not brief.get('accessibility'):sights='自然景点'
 elif brief.get('pets') or brief.get('children') or brief.get('seniors') or '舒适' in brief.get('styles',[]) or brief.get('pace')=='休闲':sights='公园'
 else:sights='景点'
 return food,sights

def constraints(brief):
 raw=brief.get('avoid','');words=[re.sub(r'^(?:不想|不要|不喜欢|避开|避免|不去|不)','',w.strip()) for w in re.split(r'[、,，;；]',raw) if w.strip()]
 return [w for w in words if len(w)>=2]

def collapse_places(places):
 result=[]
 for p in places:
  duplicate=next((q for q in result if q['id']==p['id']),None)
  if duplicate:continue
  # Generic attraction discovery should not fill every slot with one park's internal squares.
  parent=next((q for q in places if q['id']!=p['id'] and len(q['name'])>=4 and len(q['name'])<len(p['name']) and q['name'] in p['name'] and q.get('city')==p.get('city') and any(w in q['name'] for w in ('公园','博物馆','风景区'))),None)
  if parent:continue
  result.append(p)
 return result

def personalize(places,brief):
 avoid=constraints(brief);interests=brief.get('interests',[]);ranked=[]
 sensitive=brief.get('seniors') or brief.get('children') or brief.get('accessibility')
 styles=brief.get('styles',[]);daily_budget=(brief.get('budget_per_person') or 0)/max(brief.get('days',1),1)
 meal_budget=daily_budget*(.25 if '经济' in styles else .3)
 for p in places:
  text=p.get('name','')+' '+p.get('category','')+' '+p.get('description','');score=0;reasons=[]
  if any(w in text for w in avoid):continue
  if any(w in brief.get('avoid','') for w in ('爬山','登山')) and re.search(r'山顶|登山|攀岩|索道',text):continue
  if brief.get('accessibility') and re.search(r'攀岩|登山步道|山顶',text):continue
  for interest in interests:
   if interest and interest in text:score+=5;reasons.append('符合你的'+interest+'兴趣')
  if sensitive and re.search(r'公园|博物馆|美术馆|文化馆',text):score+=3;reasons.append('结合老人 / 儿童同行，优先便于分段参观与休息的地点；实际通行条件待核实')
  if '舒适' in styles or brief.get('pace')=='休闲':
   if re.search(r'公园|博物馆|街区',text):score+=2;reasons.append('结合舒适、休闲偏好，建议慢逛并留出休息，不把一天排满')
   if re.search(r'山顶|登山|徒步穿越',text):score-=5;reasons.append('该类活动可能强度较高，不优先推荐；需核实路线难度')
  if brief.get('pets'):reasons.append('携宠出游：准入规则待场所确认')
  if brief.get('accessibility'):reasons.append('无障碍要求：坡道、电梯与卫生间设施待核实')
  if brief.get('dietary') and re.search(r'餐|咖啡|饮品',text):reasons.append('你的饮食要求是「'+brief['dietary']+'」；目前仅确认地点与消费资料，菜单与过敏原需向商家核实')
  if meal_budget and p.get('cost') and re.search(r'餐|咖啡|饮品',text):
   try:
    if float(p['cost'])>meal_budget:score-=5;reasons.append(f'参考人均超过按本次总预算 / {brief.get("days",1)} 天拆分的单餐参考 ¥{meal_budget:.0f}')
    else:score+=2;reasons.append(f'已知人均消费符合本次单餐参考预算约 ¥{meal_budget:.0f}')
   except (ValueError,TypeError):pass
  ranked.append((score,{**p,'recommendation_score':score,'recommendation_reasons':list(dict.fromkeys(reasons))}))
 return [p for _,p in sorted(ranked,key=lambda pair:pair[0],reverse=True)]

def advice(brief):
 lines=[]
 if brief.get('seniors') or brief.get('children'):lines.append('老人 / 儿童同行：减少连续步行与多次换乘，每两个游玩点之间可留休息。')
 if '舒适' in brief.get('styles',[]):lines.append('舒适偏好：比较车站 / 机场接驳与等候的总耗时，不能只看干线最快。')
 if '经济' in brief.get('styles',[]):lines.append('经济偏好：比较全程费用；机票另需核实接驳、行李和税费，不能拿未知票价判定最便宜。')
 if brief.get('dietary'):lines.append('用餐沿用「'+brief['dietary']+'」，未知菜品条件会标为待核实。')
 if brief.get('avoid'):lines.append('已考虑避开：'+brief['avoid']+'。')
 return lines


def retrieval_query(query,brief,city=''):
 """Translate broad preference prose into a searchable category, keeping actual POI names."""
 text=query.strip();residue=text
 terms=[city,city.removesuffix('市'),*brief.get('styles',[]),*brief.get('interests',[]),*brief.get('purposes',[]),brief.get('dietary','')]
 for term in sorted(set(terms),key=len,reverse=True):
  if term:residue=residue.replace(term,'')
 residue=re.sub(r'热门|旅游|游玩|推荐|适合|我们|家庭|老人|老年人|儿童|孩子|小孩|成人|亲子|休闲|舒适|轻松|经济|附近|周边|清淡|饮食|目的地|一些|几个|哪些|好玩|的|地点|景点|景区|地方|公园|博物馆|美术馆|餐厅|美食|[\d\s,，、;；]+','',residue)
 if not residue:
  if re.search(r'餐厅|美食',text):return queries(brief)[0]
  if '博物馆' in text:return '博物馆'
  if '美术馆' in text:return '美术馆'
  if '公园' in text:return '公园'
  if re.search(r'景点|景区|好玩|游玩',text):return '景点'
  return queries(brief)[1]
 return text


MAX_RECOMMENDATIONS=12


def relevant_candidates(ranked,score_key='recommendation_score'):
 """Keep a comparable relevance band, with no minimum count or fixed four-item cut."""
 unique=[];seen=set()
 for p in ranked:
  if p['id'] not in seen:unique.append(p);seen.add(p['id'])
 if not unique:return []
 def score(p):return p.get(score_key,0) or 0
 best=max(score(p) for p in unique)
 # Five points equals one matching interest or one material budget mismatch.
 # Unknown details are not invented as positive evidence.
 return [p for p in unique if score(p)>=best-5][:MAX_RECOMMENDATIONS]


def quality_score(place):
 """Provider rating is evidence of quality, never a fabricated popularity measure."""
 import math
 try:value=float(place.get('rating'))
 except (ValueError,TypeError):return 0
 return value if math.isfinite(value) and 0<=value<=5 else 0


def rank_visits(places):
 # Exact needs/preferences first, known quality second, distance only a tie-break.
 return sorted(places,key=lambda p:(-(p.get('recommendation_score') or 0),-quality_score(p),p.get('provider_search_rank',100) if p.get('provider_search_scope')=='city' else 100,p.get('nearby_distance_m',float('inf'))))


def rank_meals(places,anchor=None):
 from .providers import distance_m
 for p in places:
  meters=distance_m(anchor['location'],p['location']) if anchor else None
  # Up to four points: enough to prefer a convenient meal, less than one interest match.
  p['meal_rank_score']=(p.get('recommendation_score') or 0)-min((meters or 0)/400,4)
  if meters is not None:p.update(nearby_distance_m=meters,nearby_anchor_id=anchor['id'])
 return sorted(places,key=lambda p:(-p['meal_rank_score'],-quality_score(p),p.get('nearby_distance_m',float('inf'))))
