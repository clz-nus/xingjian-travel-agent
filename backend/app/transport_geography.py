"""Small, shared geographic input and candidate checks."""
import re

def city_name(value):
 text=str(value or '').strip().strip('，,。；;：: ')
 text=re.sub(r'(?:的)?(?:出行|交通|旅游|旅行|游玩)(?:方式|方案|安排|规划|计划|路线|攻略|建议|推荐|比较|对比).*$','',text)
 text=re.sub(r'(?:的)?(?:旅行|旅游|游玩|出差)$','',text)
 return text.strip().removesuffix('市')

def near_terminal(point,place,mode):
 from .providers import distance_m
 try:
  if len(place['location'])!=2:return False
  return distance_m(point['location'],place['location'])<=(65000 if mode=='rail' else 160000)
 except (ValueError,TypeError,KeyError):return False
