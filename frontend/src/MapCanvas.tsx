import {useEffect,useRef,useState} from 'react';
import {Compass,MapPin} from 'lucide-react';
import {Place,Plan,request} from './types';
declare global {interface Window{AMap:any;_AMapSecurityConfig:any}}
let sdk:Promise<void>|null=null;
function loadMap(key:string){
 if(window.AMap)return Promise.resolve();
 if(sdk)return sdk;
 sdk=new Promise<void>((resolve,reject)=>{
  window._AMapSecurityConfig={serviceHost:location.origin+'/_AMapService'};
  const script=document.createElement('script');
  script.src='https://webapi.amap.com/maps?v=2.0&key='+encodeURIComponent(key);
  const timer=setTimeout(()=>reject(new Error('地图加载超时，请检查网络。')),20000);
  script.onload=()=>{clearTimeout(timer);window.AMap?resolve():reject(new Error('地图初始化失败，请检查网页 Key。'))};
  script.onerror=()=>{clearTimeout(timer);reject(new Error('无法连接高德地图。'))};
  document.head.appendChild(script);
 }).catch(e=>{sdk=null;throw e});
 return sdk;
}
export function MapCanvas({mode,places,plan,stopIds,onSelect,focus,fitVersion=0,city='',sessionId=''}:{city?:string;sessionId?:string;mode:string;places:Place[];plan:Plan|null;stopIds:string[];onSelect:(p:Place)=>void;focus:Place|null;fitVersion?:number}){
 const container=useRef<HTMLDivElement>(null),map=useRef<any>(null),overlays=useRef<any[]>([]),select=useRef(onSelect);
 const [error,setError]=useState(''),[ready,setReady]=useState(false),[retry,setRetry]=useState(0);
 const latest=useRef({focus,places,stopIds,city,sessionId,fitVersion});latest.current={focus,places,stopIds,city,sessionId,fitVersion};
 const cityCenter=useRef<{city:string;point:number[]}|null>(null),lastViewport=useRef(''),overview=useRef(''),lastFit=useRef(fitVersion);
 function viewport(){
  const v=latest.current;
  const valid=(p:Place|undefined|null)=>!!p&&Array.isArray(p.location)&&p.location.length===2&&p.location.every(Number.isFinite);
  const selected=valid(v.focus)?v.focus:null;
  const last=[...v.stopIds].reverse().map(id=>v.places.find(p=>p.id===id)).find(p=>valid(p)&&!p?.virtual);
  const point=selected||last;
  return {point,key:JSON.stringify([v.sessionId,v.city,selected?'selected':last?'last':'city',point?.id,point?.location])};
 }
 function centerMap(){
  if(!map.current)return;
  const {point,key}=viewport(),v=latest.current;
  if(key===overview.current||key===lastViewport.current)return;
  if(point)map.current.setZoomAndCenter(15,point.location);
  else if(cityCenter.current?.city===v.city)map.current.setZoomAndCenter(11,cityCenter.current.point);
  else if(!v.city.trim())map.current.setZoomAndCenter(4,[104.1,35.8]);
  else return;
  lastViewport.current=key;
 }
 select.current=onSelect;
 useEffect(()=>{if(!container.current||!ready||typeof ResizeObserver==='undefined')return;const observer=new ResizeObserver(()=>map.current?.resize?.());observer.observe(container.current);return()=>observer.disconnect()},[ready]);
 useEffect(()=>{
  if(mode!=='live')return;
  let active=true;
  (async()=>{try{
   setError('');setReady(false);
   const cfg=await request('/map-config');
   if(!cfg.key||!cfg.configured)throw new Error('网页 Key 或安全密钥未配置。');
   await loadMap(cfg.key);
   if(!active||!container.current)return;
   map.current=new window.AMap.Map(container.current,{zoom:4,center:[104.1,35.8],viewMode:'2D',resizeEnable:true});
   map.current.on('error',()=>active&&setError('地图未完成加载，请核对 Key。'));
   lastViewport.current='';overview.current='';lastFit.current=latest.current.fitVersion;setReady(true);
  }catch(e){if(active)setError((e as Error).message)}})();
  return()=>{active=false;map.current?.destroy();map.current=null;lastViewport.current=''};
 },[mode,retry]);
 useEffect(()=>{
  if(!ready||!map.current||mode!=='live')return;
  const controller=new AbortController();let alive=true;
  cityCenter.current=null;centerMap();
  if(!city.trim())return()=>{alive=false};
  request('/cities/locate?city='+encodeURIComponent(city),undefined,{signal:controller.signal}).then(result=>{if(alive&&map.current&&Array.isArray(result.location)){cityCenter.current={city,point:result.location};centerMap()}}).catch(e=>{if(alive&&e.name!=='AbortError')setError('未能定位到'+city+'，请检查城市名称或重试。')});
  return()=>{alive=false;controller.abort()};
 },[city,sessionId,ready,mode]);
 useEffect(()=>{
  if(!ready||!map.current||mode!=='live')return;
  map.current.remove(overlays.current);overlays.current=[];
  places.filter(p=>!p.virtual).forEach(p=>{
   const number=stopIds.indexOf(p.id);
   const el=document.createElement('button');
   el.className='map-marker '+(number>=0?'route-marker':'candidate-marker')+(focus?.id===p.id?' selected':'');
   el.textContent=number>=0?String(number+1):'•';
   el.title=p.name;el.setAttribute('aria-label',p.name);
   const marker=new window.AMap.Marker({position:p.location,content:el,anchor:'bottom-center'});
   marker.on('click',()=>select.current(p));overlays.current.push(marker);
  });
  plan?.legs.forEach(l=>{if(l.points.length>1)overlays.current.push(new window.AMap.Polyline({path:l.points,strokeColor:'#26786a',strokeWeight:5,strokeOpacity:.85}))});
  map.current.add(overlays.current);
  if(fitVersion!==lastFit.current){
   lastFit.current=fitVersion;
   if(overlays.current.length){overview.current=viewport().key;map.current.setFitView(overlays.current,false,[90,95,110,95],15);return}
  }
  centerMap();
 },[places,plan,stopIds,focus,ready,mode,fitVersion,city,sessionId]);
 if(mode!=='live'){
  if(!city||!city.includes('杭州'))return <div className="neutral-map"><Compass size={42}/><h3>{city?city+' · 地图待连接':'从想去的地方开始'}</h3><p>{city?'演示地图只覆盖杭州；切换真实地图可查看目的地。':'填写目的地后，地图会自动定位。'}</p></div>;
  const position=(p:Place)=>[12+((p.location[0]-120.12)/.055)*67,15+((30.27-p.location[1])/.055)*60];
  return <div className="demo-map"><svg viewBox="0 0 1000 650" preserveAspectRatio="xMidYMid slice" className="map-art"><defs><pattern id="roads" width="100" height="83" patternUnits="userSpaceOnUse"><rect width="100" height="83" fill="#edf0e9"/><path d="M0 5H100M5 0V83" stroke="#fff" strokeWidth="10"/></pattern></defs><rect width="1000" height="650" fill="url(#roads)"/><path d="M150 -70C530 -40 680 170 490 480S150 720 40 540C-40 400 -30 170 150 -70Z" fill="#c9e0dd"/><path d="M-40 460Q440 280 1040 380M570 -40L470 700" stroke="#fff" strokeWidth="18" fill="none"/><text x="230" y="280" fill="#7da5a0" fontSize="26" letterSpacing="20">西 湖</text></svg>
   <svg className="demo-route" viewBox="0 0 100 100" preserveAspectRatio="none">{plan?.legs.filter(l=>l.points.length>1).map((l,i)=><polyline key={i} points={l.points.map(v=>position({location:v} as Place).join(',')).join(' ')} fill="none" stroke="#26786a" strokeWidth=".5" strokeDasharray="1.4 1"/>)}</svg>
   {places.filter(p=>!p.virtual).map(p=>{const n=stopIds.indexOf(p.id),[x,y]=position(p);return <button key={p.id} style={{left:x+'%',top:y+'%'}} className={'demo-marker '+(n>=0?'in-route':'')} title={p.name} onClick={()=>onSelect(p)}><span>{n>=0?n+1:<MapPin size={15}/>}</span><b>{p.name}</b></button>})}<small className="map-attribution">演示示意图 · 非真实道路导航</small>
  </div>
 }
 return <><div className="live-map" ref={container}/>{(!ready||error)&&<div className="map-loading"><Compass className={error?'':'spin'}/><p>{error||'正在载入高德地图…'}</p>{error&&<button className="primary" onClick={()=>setRetry(retry+1)}>重试</button>}</div>}</>;
}
