import {Plan,Session,Place} from './types';
export const isAdministrative=(p:Place|undefined)=>!!p&&!!((p as any).administrative_anchor||/城市中心|行政区划|行政地名|区县级地名|市级地名|省级地名/.test(p.category)||(p as any).type_code?.startsWith('1901'));
export const timeLabel=(clock:string,offset=0)=>(offset===1?'次日 ':offset>1?'第 '+(offset+1)+' 日 ':'')+clock;
export function visiblePlan(s:Session,p:Plan|null):Plan|null{
 if(!p)return null;
 const stops=p.stops.filter(stop=>!isAdministrative(s.place_archive[stop.place_id]));const legs:Plan['legs']=[];
 for(let i=1;i<stops.length;i++){
  const from=stops[i-1].place_id,to=stops[i].place_id,a=p.stops.findIndex(st=>st.place_id===from),b=p.stops.findIndex(st=>st.place_id===to),parts=p.legs.slice(a,b);
  if(parts.length===1){legs.push(parts[0]);continue}if(!parts.length)continue;
  const unknown=parts.some(l=>l.duration_s==null),seconds=unknown?null:parts.reduce((n,l)=>n+(l.duration_s||0),0),modes=new Set(parts.map(l=>l.mode));
  legs.push({from_id:from,to_id:to,duration_s:seconds,duration_minutes:seconds==null?undefined:Math.ceil(seconds/60),distance_m:parts.reduce((n,l)=>n+(l.distance_m||0),0),points:parts.flatMap(l=>l.points||[]),buffer_minutes:parts.reduce((n,l)=>n+(l.buffer_minutes||0),0),source:Array.from(new Set(parts.map(l=>l.source))).join(' · '),mode:modes.size===1?parts[0].mode:'mixed'})
 }
 return {...p,stops,legs,raw_legs:p.legs,boundary_legs:p.legs.filter(l=>(isAdministrative(s.place_archive[l.from_id])||isAdministrative(s.place_archive[l.to_id]))&&l.duration_s!==0)};
}
export function JourneyBoundaries({session,plan,onMove}:{session:Session;plan:Plan|null;onMove?:(id:string)=>void}){
 const records=Object.values((session as any).applied_arrivals||{}).filter((r:any)=>r.day===session.active_day) as any[];
 if(!records.length)return null;
 return <div className="journey-boundaries" aria-label="城市间交通衔接">{records.map((r,i)=>{const ids:string[]=r.managed_ids||[],points=ids.map(id=>session.place_archive[id]).filter(isAdministrative),leg=(plan?.raw_legs||[]).filter(l=>ids.includes(l.from_id)||ids.includes(l.to_id)),clock=leg.some(l=>l.duration_s==null)?'部分耗时待核实':('交通约 '+leg.reduce((n,l)=>n+Math.ceil((l.duration_s||0)/60)+(l.buffer_minutes||0),0)+' 分钟'),name=points.map(p=>p?.city).filter(Boolean).join(' → ');return <div className="journey-boundary" key={r.segment_key||i}><div><b>{r.placement?.purpose==='return'?'返程':'交通衔接'}{name?' · '+name:''}</b><span>{r.label} · {clock}</span></div>{onMove&&ids[0]&&<button className="text-link" onClick={()=>onMove(ids.find(id=>!isAdministrative(session.place_archive[id]))||ids[0])}>调整这段位置</button>}</div>})}</div>
}
