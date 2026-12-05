from pathlib import Path
import asyncio,json
import pymupdf as fitz
from backend.app.state import normalize,replace_candidates,revise_trip
from backend.app.providers import demo_places
from backend.app.workspace import add_free_node
from backend.app.rich_exports import pdf_document
r=Path(__file__).resolve().parents[1];out=r/'data/qa07';out.mkdir(parents=True,exist_ok=True)
s=normalize({'id':'browser-qa','revision':3,'mode':'demo','profile':{'city':'杭州','date':'2026-12-05','start_time':'09:00','end_time':'22:00','transport':'driving'},'places':[],'stop_ids':[],'messages':[],'plan':None})
replace_candidates(s,demo_places(),'景点','杭州')
asyncio.run(revise_trip(s,s['profile'],['demo:westlake','demo:museum','demo:food'],{'demo:food':{'kind':'lunch','minutes':60}}))
s['messages']=[{'role':'user','text':'两位大人带一位老人，喜欢自然和人文，行程轻松一些，中午想吃清淡的。'},{'role':'assistant','text':'先安排西湖和博物馆，午餐在附近挑选清淡菜品。老人同行，建议减少连续步行并留一段休息；具体无障碍通行还需向场所确认。'}]
s['trip_brief'].update(adults=2,seniors=1,pace='休闲',dietary='清淡',interests=['自然','博物馆']);s['onboarding_completed']=True
(out/'state.json').write_text(json.dumps(s,ensure_ascii=False),encoding='utf-8')
asyncio.run(add_free_node(s,{'content':'在湖边休息','minutes':30,'day':1,'position':'after','after_id':'demo:westlake'}))
pdf=pdf_document(s);(out/'trip.pdf').write_bytes(pdf);doc=fitz.open(stream=pdf,filetype='pdf')
for i,page in enumerate(doc):page.get_pixmap(matrix=fitz.Matrix(1.3,1.3)).save(out/f'pdf-{i+1}.png')
print('PDF pages:',len(doc))
