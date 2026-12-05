import {useEffect,useState} from 'react';
import {X,Archive,Download,CloudSun,Calendar,ArrowRight} from 'lucide-react';
import {request,Session} from './types';
export function ArchiveLibrary({onClose,onReference}:{onClose:()=>void;onReference:(id:string)=>Promise<void>}){
 const [items,setItems]=useState<any[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState('');
 useEffect(()=>{let active=true;request('/archives').then(r=>{if(active)setItems(r.archives||[])}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[]);
 return <div className="modal-backdrop"><section className="settings-dialog archive-dialog" role="dialog" aria-label="归档资料库"><header><h2><Archive size={20}/>归档资料库</h2><button aria-label="关闭归档库" onClick={onClose}><X size={20}/></button></header><p>快照独立保留。引用后新建行程，重新选择日期，修改不会影响原归档。</p>{error&&<p role="alert">{error}</p>}{!items.length&&<p>还没有归档，可先将当前行程归档。</p>}{items.map(a=><article className="archive-item" key={a.id}><b>{a.title}</b><small>{a.city} · {a.days} 天 · {a.stop_count} 站</small><div><a href={'/api/v1/archives/'+a.id+'/export?format=markdown'}><Download size={13}/>导出</a><button className="primary" disabled={!!busy} onClick={async()=>{setBusy(a.id);try{await onReference(a.id);onClose()}catch(e){setError((e as Error).message)}finally{setBusy('')}}}>引用新建<ArrowRight size={13}/></button></div></article>)}</section></div>
}
export function WeatherCard({session,busy,onRefresh}:{session:Session;busy:boolean;onRefresh:()=>void}){
 const w=session.weather,day=w?.days?.find(d=>d.day===session.active_day);
 return <section className="weather-card" aria-label="当天预期天气"><header><CloudSun size={18}/><b>第 {session.active_day} 天天气</b><button disabled={busy} onClick={onRefresh}>刷新</button></header>{day?.available?<><strong>{day.description} · {day.temperature_min}–{day.temperature_max}℃</strong><small>降水概率 {day.precipitation_probability??'待查'}% · 最大风速 {day.wind_max??'待查'} km/h</small>{day.advice?.map((tip,i)=><p key={i}>{tip}</p>)}</>:<p>{day?.message||w?.message||'选择日期后获取天气。'}</p>}<small><a href={w?.source_url||'https://open-meteo.com/'} target="_blank" rel="noreferrer">{w?.source||'Open-Meteo'}</a>{w?.fetched_at?' · '+new Date(w.fetched_at).toLocaleString('zh-CN'):''}</small></section>
}
export function DayLoad({session,busy,onRespond}:{session:Session;busy:boolean;onRespond:(action:'accept'|'move')=>void}){
 const day=session.plan?.days?.find(d=>d.day===session.active_day),a=day?.assessment;
 if(!a||a.status==='empty')return null;
 return <section className={'day-load '+a.status}><header><Calendar size={17}/><b>当天行程评价</b><span>{a.acknowledged?'已确认负荷':a.status==='overloaded'?'需要确认':a.status==='nearly_full'?'接近排满':'较从容'}</span></header><p>{a.summary}</p>{a.reasons.map((r,i)=><small key={i}>{r}</small>)}{a.suggestion&&<p>{a.suggestion.text}</p>}{a.needs_confirmation&&<div><button className="outline" disabled={busy} onClick={()=>onRespond('accept')}>保留当天安排</button>{a.suggestion&&<button className="primary" disabled={busy} onClick={()=>onRespond('move')}>接受换天建议</button>}</div>}</section>
}
export function ScheduleFeedback({day,text,severity,busy,onView}:{day:number;text:string;severity?:string;busy:boolean;onView:()=>void}){
 return <section className={'schedule-feedback '+(severity==='overloaded'?'warning':'notice')} role="note" aria-label={'第 '+day+' 天行程更新提示'}><header><Calendar size={17}/><b>第 {day} 天 · 行程更新提示</b><small>按最新安排评估</small></header><p>{text}</p><button className="text-link" disabled={busy} onClick={onView}>查看第 {day} 天的安排<ArrowRight size={14}/></button></section>;
}
