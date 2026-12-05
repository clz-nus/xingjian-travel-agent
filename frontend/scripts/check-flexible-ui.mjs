import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {JSDOM,VirtualConsole} from 'jsdom';
const root=resolve(import.meta.dirname,'..');
const html=readFileSync(resolve(root,'dist/index.html'),'utf8'),asset=html.match(/src="(\/assets\/[^\"]+\.js)"/)[1],code=readFileSync(resolve(root,'dist'+asset),'utf8');
const poi=(id,name,x)=>({id,name,location:[120.15+x,30.25],city:'杭州',category:'公园',address:'测试地址',source:'测试数据',cost:'25',rating:'4.5',opening:'08:00-22:00',suggested_minutes:90,description:'可沿步道散步并在附近休息。',photos:[{url:'https://example.com/test.jpg',title:name,source:'测试图片'}],ticket_price:null});
const places=[poi('a','测试公园',0),poi('b','测试展馆',.01),{...poi('food','测试午餐',.001),category:'餐饮'}];
let state=process.argv[2]?JSON.parse(readFileSync(resolve(process.argv[2]),'utf8')):{id:'ui-flex',revision:1,mode:'demo',profile:{city:'杭州',date:'',start_time:'09:00',end_time:'18:00',transport:'walking'},places,place_archive:Object.fromEntries(places.map(p=>[p.id,p])),candidate_ids:['food'],selected_ids:[],stop_ids:['a','b'],messages:[],confirmed:false,pending_change:null,last_search:{near:'a',query:'餐厅',city:'杭州'},stop_settings:{},planning_notes:[],meal_suggestions:[{id:'lunch',label:'午餐',time:'12:00',anchor_id:'a',place_ids:['food'],radius_m:1500,status:'suggested'}],plan:{stops:[{place_id:'a',arrival:'09:00',departure:'10:30',minutes:90,duration_source:'类别估算',duration_reason:'可编辑'},{place_id:'b',arrival:'14:00',departure:'16:00',minutes:120}],legs:[{from_id:'a',to_id:'b',duration_s:1200,duration_minutes:20,buffer_minutes:10,distance_m:1000,points:[[120.15,30.25],[120.16,30.25]],mode:'walking',source:'地图测试估算'}],walking_m:1000,warnings:[],finish_time:'16:00',status:'draft',transport:'walking'}};
state.mode='demo';
const errors=[],reports=[],sent=[],vc=new VirtualConsole();vc.on('jsdomError',e=>errors.push(e.detail?.message||e.message));
const w=new JSDOM(html.replace(/<script\b[^>]*>[\s\S]*?<\/script>/g,''),{url:'http://127.0.0.1:8000/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:vc}).window;
w.ResizeObserver=class{observe(){} disconnect(){}};w.HTMLElement.prototype.scrollIntoView=function(){return Promise.resolve()};
w.localStorage.setItem('xingjian:ui3:flex-db:active-session',state.id);
w.addEventListener('error',e=>errors.push(e.error?.message||e.message));
let releasePreview;const previewGate=new Promise(resolve=>{releasePreview=resolve});let firstPreview=true;
w.fetch=async(url,options)=>{
 const path=String(url),body=options?.body?JSON.parse(options.body):null;let data;
 if(path.includes('capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'flex-db',default_mode:'demo',map_configured:true,search_configured:true};
 else if(path.includes('ui-errors')){reports.push(body);data={ok:true}}
 else if(path.endsWith('/conversations')&&!body)data={sessions:[{id:state.id,recoverable:true}]};
 else if(path.endsWith('/legs/compare')){data={base_revision:state.revision,options:[{mode:'walking',available:true,route:{duration_minutes:20,distance_m:1000,source:'测试路线'}},{mode:'driving',available:true,route:{duration_minutes:6,distance_m:1400,source:'测试路线'}}]}}
 else if(path.endsWith('/insert-stop')){
  sent.push({path,body});state=structuredClone(state);state.revision++;
  let ids=state.stop_ids.filter(id=>id!==body.place_id),i=body.position==='start'?0:ids.indexOf(body.after_id)+1;ids.splice(i,0,body.place_id);state.stop_ids=ids;
  state.stop_settings[body.place_id]={day:body.day,kind:body.meal_group_id?'lunch':body.kind,minutes:60};
  if(body.meal_group_id)state.meal_suggestions=state.meal_suggestions.map(g=>g.id===body.meal_group_id?{...g,selected_id:body.place_id,status:'chosen'}:g);
  const old=state.plan.stops;state.plan.stops=ids.map(id=>old.find(stop=>stop.place_id===id)||{place_id:id,day:body.day,arrival:'12:00',departure:'13:00',minutes:60});data=state;
 }
 else if(path.endsWith('/revisions')){
  sent.push({path,body});state=structuredClone(state);state.revision++;
  state.stop_settings={...state.stop_settings,...body.stop_settings};
  state.plan.stops=state.plan.stops.map(stop=>({...stop,...(body.stop_settings?.[stop.place_id]||{})}));data=state;
 }else if(path.includes('/meals/')&&path.endsWith('/choose')){
  sent.push({path,body});state=structuredClone(state);state.revision++;
  state.meal_suggestions=state.meal_suggestions.map(g=>g.place_ids.includes(body.place_id)?{...g,selected_id:body.place_id,status:'chosen'}:g);
  if(!state.stop_ids.includes(body.place_id))state.stop_ids.push(body.place_id);
  data=state;
 }else if(path.includes('/browse/')){
  if(firstPreview){firstPreview=false;await previewGate}
  const pid=decodeURIComponent(path.split('/browse/')[1].split('?')[0]),place={...state.place_archive[pid],details_loaded:true,reading_links:[{url:'https://example.com/guide',title:'查找游玩攻略与官方票价',kind:'search'}]};
  data={context_token:'fixture-context',session_id:state.id,day:state.active_day||1,anchor_id:pid,place,places:[place],groups:{},notes:[]};
 }else if(path.includes('/place-details/')){
  const pid=decodeURIComponent(path.split('/place-details/')[1]),place={...state.place_archive[pid],details_loaded:true,reading_links:[{url:'https://example.com/guide',title:'查找游玩攻略与官方票价',kind:'search'}]};
  state=structuredClone(state);state.revision++;state.place_archive[pid]=place;state.places=state.places.map(p=>p.id===pid?place:p);data={state,place};
 }else data=state;
 return {ok:true,status:200,json:async()=>structuredClone(data)};
};
const wait=()=>new Promise(r=>setTimeout(r,100));
const assert=(value,message)=>{if(!value)throw new Error(message)};
w.eval(code);await wait();
w.document.querySelectorAll('.rail>button')[1].click();await wait();
assert(w.document.querySelectorAll('.stop-editor').length===state.stop_ids.length,'Each stop needs its own editor');
assert(w.document.querySelector('.meal-groups'),'Meal groups must appear without confirmation');w.document.querySelector('.dining-disclosure>summary')?.click();await wait();
const first=w.document.querySelector('.stop-editor input[type=number]');
Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype,'value').set.call(first,'135');first.dispatchEvent(new w.Event('input',{bubbles:true}));await wait();
w.document.querySelector('.stop-editor').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await wait();
assert(Object.values(sent.at(-1).body.stop_settings)[0].minutes===135,'Time edit was not sent to shared state');
w.document.querySelector('.meal-option>.primary')?.click();await wait();
assert(w.document.querySelector('.add-place-dialog'),'New meal must offer insertion positions');
const position=w.document.querySelector('[aria-label="新地点加入位置"]');assert(position.value==='','Insertion cannot default to the end');
assert(w.document.querySelector('.add-place-dialog .primary').disabled,'Must select a position before joining');
const beforeIds=[...state.stop_ids];position.value='after:'+beforeIds[0];position.dispatchEvent(new w.Event('change',{bubbles:true}));await wait();
w.document.querySelector('.add-place-dialog').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await wait();
const insertion=sent.find(s=>s.path.endsWith('/insert-stop'));assert(insertion?.body.meal_group_id&&state.stop_ids[1]===insertion.body.place_id,'Meal was not inserted at the chosen middle position');
w.document.querySelectorAll('.rail>button')[2].click();await wait();assert(!w.document.querySelector('.stage-gate')&&w.document.querySelector('.nearby-search'),'Nearby must be freely accessible');
w.document.querySelectorAll('.rail>button')[3].click();await wait();assert(w.document.querySelectorAll('.route-chain-node').length===state.stop_ids.length,'Transport chain must show each stop');
const firstEdge=w.document.querySelector('.route-chain-edge');assert(firstEdge,'Missing per-segment flow');firstEdge.querySelector('.segment-actions .outline').click();await wait();assert(w.document.querySelectorAll('.segment-options>article').length===2,'Missing per-segment comparisons');w.document.querySelector('.segment-options>article:nth-child(2) .primary').click();await wait();const applied=sent.at(-1).body;assert(Object.keys(applied.stop_settings).length===1&&Object.values(applied.stop_settings)[0].transport==='driving'&&applied.profile.transport==='walking','Segment change affected the whole trip');
w.document.querySelectorAll('.rail>button')[1].click();await wait();
const placeButton=w.document.querySelector('.stop-intro .text-link');assert(placeButton,'Missing place detail action');const previousRevision=state.revision;placeButton.click();await wait();const newPlanButton=[...w.document.querySelectorAll('.top-actions button')].find(b=>b.textContent.includes('新计划'));assert(newPlanButton&&!newPlanButton.disabled,'Read-only preview locked the workspace');assert(state.revision===previousRevision,'Read-only preview changed canonical state');releasePreview();await wait();
assert(w.document.querySelectorAll('[data-panel]').length===1,'Map content must share one panel');assert(w.document.querySelector('.poi-info'),'Missing place details');assert(w.document.querySelector('.poi-info img'),'Missing sourced place photo');
assert(w.document.querySelector('.poi-reading a'),'Missing guide link');const inspector=w.document.querySelector('[data-panel=map-inspector-v5]');inspector.querySelector('.inspector-back').click();await wait();assert(w.document.querySelector('.itinerary-page'),'Detail opened from itinerary must return to itinerary');w.document.querySelector('.stop-intro .text-link').click();await wait();assert(w.document.querySelector('.poi-info').textContent.includes('待核实'),'Unknown ticket must remain explicit');
assert(!errors.length&&!reports.length,'Unexpected UI errors: '+JSON.stringify([...errors,...reports]));
console.log('EDIT_TIME_CHOOSE_MEAL_FREE_NAVIGATION_PLACE_DETAILS: PASS');w.close();