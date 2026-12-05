"""Keep this trip's explicit settings authoritative across model-generated tasks."""
import re

BRIEF_SIGNALS={
 'days':r'天数|几天|多少天|[一二三四五六七八九十两\d]+\s*(?:天|日)|延长|缩短',
 'adults':r'人数|同行|[一二三四五六七八九十两\d]+\s*(?:个|位|名)?\s*(?:成人|大人|成年人|人)|父母|朋友一起',
 'seniors':r'[一二三四五六七八九十两\d]+\s*(?:个|位|名)?\s*(?:老人|老年人|长辈)|(?:不带|没有|取消|增加|减少).*?(?:老人|长辈)|(?:老人|长辈).{0,8}(?:不来|不参加|改为|改成|改到)',
 'children':r'[一二三四五六七八九十两\d]+\s*(?:个|位|名)?\s*(?:小孩|儿童|孩子)|(?:不带|没有|取消|增加|减少).*?(?:儿童|孩子|小孩)|(?:儿童|孩子|小孩).{0,8}(?:不来|不参加|改为|改成)',
 'child_ages':r'年龄|岁|几岁','pets':r'[一二三四五六七八九十两\d]+\s*(?:个|只)?\s*(?:宠物|狗|猫)|(?:不带|没有|取消|增加).*?(?:宠物|狗|猫)',
 'pet_notes':r'宠物|小狗|小猫|携宠','styles':r'休闲|轻奢|舒适|经济|深度|摄影|亲子|轻松|奢华|穷游|省钱|旅行风格',
 'purposes':r'旅行目的|出行目的|旅游目的|为了|主要想|庆祝|纪念|探亲|看展','interests':r'兴趣|喜欢|感兴趣|偏爱|想看|想吃|重点体验',
 'pace':r'节奏|轻松|悠闲|休闲一点|紧凑|慢一点|不要太赶|少安排|排满',
 'budget_per_person':r'预算|人均|每人.*元|花费|消费上限','max_daily_hours':r'每天.*(?:上限|小时|少玩)|活动上限|活动时长|强度',
 'walking_limit_minutes':r'步行.*(?:分钟|小时|上限|最多|少走|不超过)|步行上限|走路.*(?:分钟|上限|少)',
 'accessibility':r'轮椅|无障碍|推车|台阶','dietary':r'饮食|忌口|口味|不吃|过敏|素食|吃素|清真|不辣|清淡|吃辣',
 'avoid':r'避开|避免|不要去|不喜欢|不适合|不爬山|不排队','accommodation':r'住宿|酒店|住在|住处|从.*酒店','notes':r'补充|特别要求|其他要求|记住|备注',
 'auto_recommendations':r'自动推荐|自动搜索附近'
}

def protect_changes(decision,state,text,fallback=None):
 explicit=set((fallback.brief_patch if fallback else {}).keys())
 accepted={};ignored=[]
 for key,value in decision.brief_patch.items():
  if value==state['trip_brief'].get(key):continue
  if key in explicit or re.search(BRIEF_SIGNALS.get(key,r'(?!)'),text):accepted[key]=value
  else:ignored.append(key)
 decision.brief_patch=accepted
 patch=decision.profile_patch.model_dump(exclude_none=True)
 signals={'date':r'\d{4}[-/]\d|\d+[月日号]|明天|后天|今天|周[一二三四五六日天]|日期|出发时间',
          'start_time':r'开始|出发|早上|上午|起床','end_time':r'结束|晚上|晚间|返回|回酒店|回住处',
          'transport':r'改成|改为|采用|选择|全程|就用|以.*为主'}
 explicit_profile=set(fallback.profile_patch.model_dump(exclude_none=True)) if fallback else set()
 for key in tuple(patch):
  if key in ('city','origin_city'):continue
  if patch[key]==state['profile'].get(key):continue
  if key not in explicit_profile and not re.search(signals.get(key,r'(?!)'),text):patch.pop(key);ignored.append(key)
 # Merely comparing modes is not an instruction to switch the entire itinerary.
 if 'transport' in patch and re.search(r'比较|对比|还是|方案|怎么样',text) and not re.search(r'改成|改为|全程|就用|采用',text):patch.pop('transport')
 decision.profile_patch=__import__('backend.app.state',fromlist=['ProfilePatch']).ProfilePatch(**patch)
 return ignored

def trip_summary(state):
 b=state['trip_brief'];parts=[f'{b["days"]} 天',f'{b["adults"]} 位成人']
 for key,label in [('seniors','老人'),('children','儿童'),('pets','宠物')]:
  if b.get(key):parts.append(f'{b[key]} 位{label}' if key!='pets' else f'{b[key]} 只宠物')
 if b.get('styles'):parts.append(' / '.join(b['styles']))
 if b.get('interests'):parts.append('兴趣：'+'、'.join(b['interests']))
 if b.get('dietary'):parts.append('饮食：'+b['dietary'])
 if b.get('budget_per_person') is not None:parts.append(f'人均总预算 ¥{b["budget_per_person"]:g}')
 if b.get('pace'):parts.append('节奏'+b['pace'])
 return '沿用本次已保存设置：'+'；'.join(parts)+'。'

def grounded_reply(reply,state):
 """Discard repeated broad intake questions when this trip already has a brief."""
 if not reply:return ''
 known=state.get('onboarding_completed') or bool(state.get('stop_ids'))
 if not known:return reply
 sentences=re.split(r'(?<=[。！？?!])|\n',reply)
 intake=r'几天|多少天|天数是|天数多|同行人数|年龄情况|人数及|有无.*偏好|有无.*忌|什么偏好|特别偏好|多少人|几个人|几位|旅行目的.*什么'
 return ''.join(s for s in sentences if not(re.search(intake,s) and re.search(r'请问|请提供|请告诉|是否|有无|方便|\?|？',s))).strip()
