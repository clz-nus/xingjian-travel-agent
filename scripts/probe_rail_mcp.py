"""Read-only live rail probe; never saves a user session or calls paid providers."""
import asyncio,json
from datetime import timedelta
from backend.app.rail_mcp import train_services
from backend.app.ticket_services import now
from backend.app.config import ROOT
async def main():
 day=(now().date()+timedelta(days=1)).isoformat()
 result=await train_services('莆田站','深圳北站',day)
 report={'date':day,'count':len(result),'examples':[{k:p.get(k) for k in ('service_number','from_name','to_name','departure_time','arrival_time','duration_minutes','price','availability','source')} for p in result[:3]]}
 out=ROOT/'data/qa12';out.mkdir(exist_ok=True);(out/'live-rail-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(report,ensure_ascii=False))
asyncio.run(main())
