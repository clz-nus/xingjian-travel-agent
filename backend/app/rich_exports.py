"""UTF-8 text and Chinese PDF exports generated from the same current trip snapshot."""
import io,re
from html import escape
from pathlib import Path
from fastapi.responses import Response
from .trip_exports import markdown,attachment_name

def text_document(state):
 text=markdown(state)
 return re.sub(r'^#{1,6}\s*','',text,flags=re.M).replace('**','')

def pdf_document(state):
 from reportlab.pdfbase import pdfmetrics
 from reportlab.pdfbase.ttfonts import TTFont
 from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,KeepTogether
 from reportlab.lib.styles import ParagraphStyle
 from reportlab.lib.colors import HexColor
 font=Path('C:/Windows/Fonts/msyh.ttc')
 if not font.exists():font=Path('C:/Windows/Fonts/simsun.ttc')
 if font.exists():
  if 'TripChinese' not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont('TripChinese',str(font),subfontIndex=0))
  name='TripChinese'
 else:
  from reportlab.pdfbase.cidfonts import UnicodeCIDFont
  name='STSong-Light'
  if name not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(UnicodeCIDFont(name))
 base=ParagraphStyle('body',fontName=name,fontSize=10,leading=18,textColor=HexColor('#284c45'),wordWrap='CJK',spaceAfter=8)
 title=ParagraphStyle('title',parent=base,fontSize=21,leading=30,spaceAfter=18)
 heading=ParagraphStyle('heading',parent=base,fontSize=14,leading=23,spaceBefore=12,spaceAfter=10,keepWithNext=True)
 buf=io.BytesIO();doc=SimpleDocTemplate(buf,title=state['profile']['city']+'旅行计划',author='行间',leftMargin=44,rightMargin=44,topMargin=48,bottomMargin=45)
 flow=[];block=[]
 def flush():
  if block:flow.append(KeepTogether(list(block)));block.clear()
 for line in markdown(state).splitlines():
  if line.startswith('#'):flush()
  if not line:
   (block if block else flow).append(Spacer(1,5));continue
  style=title if line.startswith('# ') else heading if line.startswith('##') else base
  content=re.sub(r'^#{1,6}\s*','',line).replace('**','')
  if line.startswith('### '):block.append(Paragraph(escape(content),style))
  elif block:block.append(Paragraph(escape(content),style))
  else:flow.append(Paragraph(escape(content),style))
 flush()
 def page(canvas,doc):
  canvas.setFont(name,8);canvas.setFillColor(HexColor('#7e928b'));canvas.drawString(44,25,'行间 · 旅行安排 / 导出时的当前快照');canvas.drawRightString(550,25,str(doc.page))
 doc.build(flow,onFirstPage=page,onLaterPages=page)
 return buf.getvalue()

def export_document(state,format):
 content=pdf_document(state) if format=='pdf' else text_document(state)
 return Response(content,media_type='application/pdf' if format=='pdf' else 'text/plain; charset=utf-8',headers={'Content-Disposition':attachment_name(state['profile']['city'],'pdf' if format=='pdf' else 'txt'),'Cache-Control':'no-store'})
