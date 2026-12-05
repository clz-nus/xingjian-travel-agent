import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {JSDOM,VirtualConsole} from 'jsdom';
const root=resolve(import.meta.dirname,'..'),html=readFileSync(resolve(root,'dist/index.html'),'utf8');
const asset=html.match(/src="(\/assets\/[^\"]+\.js)"/)[1],code=readFileSync(resolve(root,'dist'+asset),'utf8');
const p=(id,name,x)=>({id,name,location:[120.15+x,30.25],city:'杭州',category:id==='food'?'餐饮':'公园',address:'测试地址',source:'测试资料',cost:null,rating:null,opening:null,description:'地点介绍',ticket_price:null,photos:[]});
const pois=[p('p1','第一公园',0),p('p2','第二公园',.01),p('food','附近餐厅',.001)];
let state={id:'new-trip',revision:0,mode:'live',profile:{city:'杭州',date:'',start_time:'09:00',end_time:'18:00',transport:'walking'},places:pois,place_archive:Object.fromEntries(pois.map(p=>[p.id,p])),candidate_ids:['p1','p2'],selected_ids:[],stop_ids:[],stop_settings:{},messages:[],meal_suggestions:[],planning_notes:[],confirmed:false,plan:null,onboarding_completed:false,active_day:1,trip_brief:null,weather:{},nearby_recommendations:{},archive_references:[]};
const requests=[],errors=[],reports=[],centers=[],archives=[],vc=new VirtualConsole();vc.on('jsdomError',e=>errors.push(e.detail?.message||e.message));
const w=new JSDOM(html.replace(/<script\b[^>]*>[\s\S]*?<\/script>/g,''),{url:'http://127.0.0.1:8000/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:vc}).window;
w.ResizeObserver=class{observe(){} disconnect(){}};w.HTMLElement.prototype.scrollIntoView=function(){return Promise.resolve()};
w.AMap={Map:class{on(){} add(){} remove(){} resize(){} destroy(){} setFitView(){} setZoomAndCenter(zoom,point){centers.push(point)}},Marker:class{on(){}},Polyline:class{}};
w.addEventListener('error',e=>errors.push(e.error?.message||e.message));
function schedule(){
 const days=Array.from({length:state.trip_brief.days},(_,i)=>{
  const stops=state.stop_ids.filter(id=>(state.stop_settings[id]?.day||1)===i+1).map(id=>({place_id:id,day:i+1,arrival:'09:00',departure:'10:30',minutes:state.stop_settings[id]?.minutes||90,duration_source:'类别估算'}));
  return {day:i+1,date:'2026-12-0'+(5+i),stops,legs:[],warnings:[],finish_time:'10:30',assessment:{status:stops.length?'comfortable':'empty',summary:'当日安排较从容',reasons:[],needs_confirmation:false,acknowledged:false,fingerprint:'fixture'}};
 });
 state.plan={days,stops:days.flatMap(d=>d.stops),legs:[],warnings:[],finish_time:'10:30',walking_m:0,status:'draft',transport:'walking'};
}
w.fetch=async(url,options)=>{
 const path=String(url),body=options?.body?JSON.parse(options.body):null;requests.push({path,body});let data;
 if(path.includes('ui-errors')){reports.push(body);data={ok:true}}
 else if(path.endsWith('/capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'survey-db',default_mode:'live',map_configured:true,search_configured:true};
 else if(path.endsWith('/map-config'))data={key:'fixture',configured:true};
 else if(path.endsWith('/conversations')&&!body)data={sessions:[]};
 else if(path.endsWith('/archives'))data={archives};
 else if(path.endsWith('/account'))data={profile:{name:'测试旅行者',home_city:'',bio:'',interests:'',dietary:''},settings:{remember_chat:true,chat_retention_days:0,trip_retention_days:0},configuration:{model:'gpt-4.1-mini',configured:{}},footprints:[]};
 else if(path.endsWith('/reference')){state={...state,revision:state.revision+1,archive_references:[{id:body.archive_id,title:'杭州参考旅行'}]};data=state}
 else if(path.endsWith('/archive')){const a={id:'arch1',title:'杭州参考旅行',city:'杭州',days:state.trip_brief.days,stop_count:state.stop_ids.length};archives.push(a);data=a}
 else if(path.endsWith('/conversations')&&body?.reference_archive_id){state={...structuredClone(state),id:'referenced-trip',revision:0,profile:{...state.profile,date:''},onboarding_completed:false,archive_references:[{id:'arch1',title:'杭州参考旅行'}]};data=state}
 else if(path.endsWith('/insert-stop')){
  state=structuredClone(state);state.revision++;state.stop_settings[body.place_id]={day:body.day,kind:body.kind};
  const ids=state.stop_ids.filter(id=>id!==body.place_id),index=body.position==='start'?0:ids.indexOf(body.after_id)+1;ids.splice(index,0,body.place_id);state.stop_ids=ids;schedule();data=state;
 }
 else if(path.endsWith('/revisions')){
  state=structuredClone(state);state.revision++;state.profile=body.profile;state.stop_ids=body.stop_ids;
  state.trip_brief={...state.trip_brief,...body.brief_patch};state.stop_settings={...state.stop_settings,...body.stop_settings};state.onboarding_completed=true;schedule();data=state;
 }else if(path.endsWith('/active-day')){state={...state,active_day:body.day,revision:state.revision+1};data=state}
 else if(path.endsWith('/weather')){state={...state,revision:state.revision+1,weather:{source:'Open-Meteo',source_url:'https://open-meteo.com/',days:[{day:state.active_day,date:'2026-12-06',available:true,description:'有雨',temperature_min:17,temperature_max:23,precipitation_probability:80,advice:['改为室内活动并带雨具。']}]}};data=state}
 else if(path.includes('/browse/')){const id=decodeURIComponent(path.split('/browse/')[1].split('?')[0]),place={...state.place_archive[id],details_loaded:true};data={context_token:'lifecycle-preview',session_id:state.id,day:state.active_day,anchor_id:id,place,places:[place,...pois.filter(p=>p.id!==id)],groups:{food:['food'],sights:['p2']},notes:[]}}
 else if(path.includes('/place-details/')){const id=decodeURIComponent(path.split('/place-details/')[1]);state=structuredClone(state);state.revision++;state.place_archive[id]={...state.place_archive[id],details_loaded:true};state.places=state.places.map(p=>state.place_archive[p.id]);data={state,place:state.place_archive[id]}}
 else if(path.includes('/recommendations/')){state={...state,revision:state.revision+1,nearby_recommendations:{anchor_id:'p1',groups:{food:['food'],sights:['p2']},notes:[]}};data=state}
 else data=state;
 return {ok:true,status:200,json:async()=>structuredClone(data)};
};
const wait=()=>new Promise(r=>setTimeout(r,100));
const assert=(v,message)=>{if(!v)throw new Error(message)};
const set=(selector,value)=>{const e=w.document.querySelector(selector);assert(e,'Missing input '+selector);Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype,'value').set.call(e,value);e.dispatchEvent(new w.Event('input',{bubbles:true}))};
w.eval(code);
const surveyDeadline=Date.now()+2000;
while(!w.document.querySelector('.survey-dialog')&&Date.now()<surveyDeadline)await wait();
assert(w.document.querySelector('.survey-dialog'),'A new trip must start with a short survey');
set('[aria-label="预期天数"]','2');set('[aria-label="儿童"]','1');set('[aria-label="儿童年龄"]','5');set('[aria-label="旅行目的"]','休闲、家庭');await wait();
w.document.querySelector('.survey-dialog').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await wait();
const survey=requests.find(r=>r.body?.brief_patch);assert(survey?.body.brief_patch.days===2&&survey.body.brief_patch.child_ages[0]===5,'Survey values did not reach shared state');
assert(survey.body.brief_patch.purposes.length===2,'Comma-separated purposes were lost');
assert(w.document.querySelectorAll('.day-bar>div:first-child>button').length===2,'Missing day navigation');
w.document.querySelector('.place-actions button:last-child').click();await wait();assert(w.document.querySelector('.add-place-dialog'),'New place must show a position chooser');w.document.querySelector('.add-place-dialog').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await wait();
w.document.querySelectorAll('.rail>button')[1].click();await wait();
const daySelect=w.document.querySelector('[aria-label="站点所属天"]');daySelect.value='2';daySelect.dispatchEvent(new w.Event('change',{bubbles:true}));await wait();
w.document.querySelector('.stop-editor').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await wait();
assert(state.stop_settings.p1.day===2,'Day movement was not saved');
w.document.querySelectorAll('.day-bar>div:first-child>button')[1].click();await wait();
assert(w.document.querySelectorAll('.stop-editor').length===1,'Day 2 does not show its own stops');
w.document.querySelector('.weather-badge .badge-button').click();await wait();w.document.querySelector('.weather-card header button').click();await wait();
assert(w.document.querySelector('.weather-card').textContent.includes('有雨'),'Weather did not synchronize with selected day');
w.document.querySelectorAll('.rail>button')[0].click();await wait();w.document.querySelector('.place-main').click();await wait();await wait();
const shared=w.document.querySelector('[data-panel=map-inspector-v5]');assert(shared&&w.document.querySelectorAll('[data-panel]').length===1,'Map contents must share one inspector');assert(shared.querySelector('.poi-placeholder'),'Missing icon placeholder for an unavailable image');[...w.document.querySelectorAll('.inspector-tabs>button')].find(b=>b.textContent.startsWith('周边推荐')).click();await wait();assert(w.document.querySelector('.inspector-nearby')?.textContent.includes('附近餐厅'),'Selected POI did not trigger nearby recommendations');assert(shared===w.document.querySelector('[data-panel=map-inspector-v5]'),'Switching tabs replaced the inspector position');
assert(centers.some(point=>point[0]===pois[0].location[0])&&centers.at(-1)[0]===pois[0].location[0],'Map lost focus after recommendation overlays updated');
w.document.querySelectorAll('.rail>button')[2].click();await wait();w.document.querySelectorAll('.rail>button')[3].click();await wait();w.document.querySelector('.module-back').click();await wait();assert(w.document.querySelector('.nearby-search'),'Module back must return to the previous view');
[...w.document.querySelectorAll('.personal-dock button')].find(b=>b.textContent==='收藏').click();await wait();
w.document.querySelector('.collect-current').click();await wait();
assert(w.document.querySelector('.personal-trip-list article'),'Favorite was not listed');
const beforeId=state.id;w.document.querySelector('.personal-trip-list article .outline').click();await wait();
assert(state.id===beforeId&&state.archive_references.length===1,'Favorite reference must preserve current trip');
assert(w.document.querySelector('.export-menu a[href*=pdf]'),'PDF export not available');
assert(w.document.querySelector('.export-menu a[href*=text]'),'Text export not available');
assert(!errors.length&&!reports.length,'UI errors '+JSON.stringify([...errors,...reports]));
console.log('SURVEY_DAY_MOVE_WEATHER_FOCUS_ARCHIVE_REFERENCE: PASS');w.close();