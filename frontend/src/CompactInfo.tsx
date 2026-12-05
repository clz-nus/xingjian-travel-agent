import {useEffect,useRef,useState} from 'react';
import {CloudSun,Sparkles,ArrowRight} from 'lucide-react';
import {Place,Session} from './types';
import {WeatherCard} from './PlanningTools';
export function WeatherBadge({session,busy,onRefresh}:{session:Session;busy:boolean;onRefresh:()=>void}){
 const [open,setOpen]=useState(false),root=useRef<HTMLDivElement>(null);
 const day=session.weather?.days?.find(day=>day.day===session.active_day);
 useEffect(()=>{const close=(e:PointerEvent)=>{if(!root.current?.contains(e.target as Node))setOpen(false)};document.addEventListener('pointerdown',close);return()=>document.removeEventListener('pointerdown',close)},[]);
 return <div className={'info-badge weather-badge '+(open?'pinned':'')} ref={root} onKeyDown={e=>{if(e.key==='Escape')setOpen(false)}}><button className="badge-button" aria-label="查看当天天气" aria-expanded={open} onClick={()=>setOpen(!open)}><CloudSun size={18}/><span>{day?.available?day.description+' '+day.temperature_min+'–'+day.temperature_max+'℃':'天气'}</span></button><div className="badge-popover" role="region" aria-label="天气详情"><WeatherCard session={session} busy={busy} onRefresh={onRefresh}/></div></div>
}
export function NearbyBadge({anchor,groups,places,onPick,onExpand}:{anchor:Place|null;groups:Record<string,string[]>;places:Record<string,Place>;onPick:(p:Place)=>void;onExpand:()=>void}){
 const ids=Array.from(new Set(Object.values(groups).flat()));
 return <div className="info-badge nearby-badge"><button className="badge-button" aria-label="展开周边推荐" onClick={onExpand}><Sparkles size={16}/><span>周边{ids.length?' '+ids.length:''}</span></button><div className="badge-popover" role="region" aria-label="周边预览"><b>{anchor?'围绕 '+anchor.name:'周边推荐'}</b>{ids.length?ids.slice(0,4).map(id=>places[id]&&<button className="nearby-preview" key={id} onClick={()=>onPick(places[id])}>{places[id].name}<ArrowRight size={13}/></button>):<p className="example-text">选中地点后，会在这里展示附近灵感。</p>}<button className="text-link" onClick={onExpand}>在地点面板展开<ArrowRight size={13}/></button></div></div>
}