import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {JSDOM,VirtualConsole} from 'jsdom';
const root=resolve(import.meta.dirname,'..'),html=readFileSync(resolve(root,'dist/index.html'),'utf8');
const asset=html.match(/src="(\/assets\/[^"]+\.js)"/)[1],code=readFileSync(resolve(root,'dist'+asset),'utf8');
const basic={id:'fixture',revision:0,mode:'demo',profile:{city:'杭州',date:'',start_time:'09:00',end_time:'18:00',transport:'walking'},places:[],stop_ids:[],messages:[],plan:null};
const modern={...basic,place_archive:{},candidate_ids:[],selected_ids:[],confirmed:false,pending_change:null,last_search:null};
const tick=()=>new Promise(r=>setTimeout(r,100));let failures=0;
for(const scenario of ['normal','loading-navigation','legacy-session','blocked-storage','live-map-error','bad-layout','old-pointer','wrong-server','scroll-promise']){
 const errors=[],reports=[],requested=[],vc=new VirtualConsole();vc.on('jsdomError',e=>errors.push(e.detail?.message||e.message));
 const w=new JSDOM(html.replace(/<script\b[^>]*>[\s\S]*?<\/script>/g,''),{url:'http://127.0.0.1:8000/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:vc}).window;
 w.ResizeObserver=class{observe(){} disconnect(){}};w.HTMLElement.prototype.scrollIntoView=function(){};
 w.addEventListener('error',e=>errors.push(e.error?.message||e.message));
 if(scenario==='scroll-promise')w.HTMLElement.prototype.scrollIntoView=function(){return Promise.resolve()};
 if(scenario==='blocked-storage')w.Storage.prototype.setItem=function(){throw new w.DOMException('Blocked','SecurityError')};
 if(scenario==='old-pointer')w.localStorage.setItem('travel-session','obsolete-session-id');
 if(scenario==='bad-layout')w.localStorage.setItem('xingjian:ui3:layout:candidates',JSON.stringify({pos:{x:{invalid:true},y:null},size:[]}));
 if(scenario==='live-map-error')w.AMap={Map:class{on(){} remove(){throw new Error('SDK overlay failure')} destroy(){}},Marker:class{on(){}},Polyline:class{}};
 let sessionLoaded=false;
 w.fetch=async(url,options)=>{
  requested.push(String(url));
  if(scenario==='loading-navigation')return new Promise(()=>{});
  let data;
  if(String(url).includes('capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'fixture-db',model_configured:false,map_configured:true,search_configured:true,default_mode:scenario==='live-map-error'?'live':'demo'};
  else if(String(url).includes('ui-errors')){reports.push(JSON.parse(options.body));data={ok:true}}
  else if(String(url).includes('map-config'))data={key:'test',configured:true};
  else if(String(url).endsWith('/conversations')&&!options?.method)data={sessions:[]};
  else {data=scenario==='legacy-session'?basic:{...modern,mode:scenario==='live-map-error'?'live':'demo'};sessionLoaded=true}
  if(scenario==='wrong-server'&&String(url).includes('capabilities'))data={app:'different-project',ui_protocol:1};
  return {ok:true,status:200,headers:{get:()=> 'application/json'},json:async()=>structuredClone(data),text:async()=>JSON.stringify(data)};
 };
 w.eval(code);await tick();
 if(scenario==='loading-navigation'){w.document.querySelectorAll('.rail>button')[3]?.click();await tick()}
 const rendered=w.document.querySelectorAll('.rail>button').length===4;
 const pass=rendered&&(scenario==='loading-navigation'||scenario==='wrong-server'||sessionLoaded)&&(scenario==='live-map-error'?reports.some(x=>x.area==='map')&&!w.document.querySelector('.startup-error'):!errors.length&&!reports.length);
 const pointerSafe=scenario!=='old-pointer'||!requested.some(u=>u.includes('obsolete-session-id'));
 const protocolSafe=scenario!=='wrong-server'||!!w.document.querySelector('.error-banner');
 console.log(scenario,(pass&&pointerSafe&&protocolSafe)?'PASS':'FAIL',[...errors,...reports.map(x=>x.message)].slice(0,2).join(' | '));if(!pass||!pointerSafe||!protocolSafe)failures++;
 w.close();
}
process.exitCode=failures?1:0;
