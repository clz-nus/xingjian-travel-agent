import {chromium,expect} from '@playwright/test';
import {readFileSync,mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'../..'),out=resolve(root,'data/qa11focus');mkdirSync(out,{recursive:true});
const template=JSON.parse(readFileSync(resolve(import.meta.dirname,'fixtures/workspace.json'),'utf8'));
const points=[['a','深圳人才公园',[114.02,22.53],'深圳'],['b','深圳湾公园',[113.98,22.51],'深圳'],['c','福田站',[114.05,22.54],'深圳'],['d','莆田站',[119.07,25.35],'莆田']].map(([id,name,location,city])=>({...template.places[0],id,name,location,city,photos:[],virtual:false,category:'风景名胜;公园',details_loaded:true}));
let state={...template,id:'focus-fixture',revision:1,mode:'live',profile:{city:'莆田',origin_city:'深圳',date:'',start_time:'09:00',end_time:'22:00',transport:'driving'},places:points,place_archive:Object.fromEntries(points.map(p=>[p.id,p])),stop_ids:points.map(p=>p.id),selected_ids:[],candidate_ids:[],messages:[],meal_suggestions:[],applied_arrivals:{},onboarding_completed:true,active_day:1,trip_brief:{...template.trip_brief,days:2,auto_recommendations:false},stop_settings:Object.fromEntries(points.map((p,i)=>[p.id,{day:i===3?2:1,kind:'visit',minutes:60,source:'用户设置'}]))};
const rebuild=()=>{const stops=state.stop_ids.map(id=>({place_id:id,day:state.stop_settings[id].day,arrival:'09:00',departure:'10:00',minutes:60}));state.plan={stops,legs:[],walking_m:0,finish_time:'18:00',warnings:[],days:[1,2].map(day=>({day,date:'',stops:stops.filter(s=>s.day===day),legs:[],warnings:[],finish_time:'18:00'}))}};rebuild();
let cityBlocked=true;const cityWaiters=[],errors=[];
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROME_PATH,headless:true}),page=await browser.newPage({viewport:{width:1440,height:1000}});page.on('pageerror',e=>errors.push(e.message));
await page.addInitScript(()=>{window.mapEvents=[];window.AMap={Map:class{constructor(){window.mapEvents.push({type:'init'})}on(){}add(){}remove(){}resize(){}destroy(){}setFitView(){window.mapEvents.push({type:'fit'})}setZoomAndCenter(zoom,point){window.mapEvents.push({type:'center',zoom,point})}},Marker:class{on(){}},Polyline:class{}}});
await page.route('**/api/v1/**',async route=>{const req=route.request(),path=new URL(req.url()).pathname,body=req.postDataJSON();let data={};
 if(path.endsWith('/capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'focus-qa',default_mode:'live',map_configured:true,search_configured:true};
 else if(path.endsWith('/map-config'))data={key:'fixture',configured:true};
 else if(path.endsWith('/cities/locate')){if(cityBlocked)await new Promise(r=>cityWaiters.push(r));data={city:'莆田',location:[119.01,25.45]}}
 else if(path.endsWith('/conversations')&&req.method()==='GET')data={sessions:[]};
 else if(path.endsWith('/conversations'))data=state;
 else if(path.includes('/browse/')){const id=decodeURIComponent(path.split('/browse/')[1]);data={context_token:'focus-'+id,place:state.place_archive[id],places:points,groups:{},notes:[],anchor_id:id}}
 else if(path.endsWith('/revisions')){state={...state,stop_ids:body.stop_ids,revision:state.revision+1};rebuild();data=state}
 else if(path.endsWith('/active-day')){state={...state,active_day:body.day,revision:state.revision+1};data=state}
 else data=state;
 await route.fulfill({json:data});});
const lastCenter=()=>page.evaluate(()=>window.mapEvents.filter(e=>e.type==='center').at(-1)?.point);
const expectCenter=async point=>await expect.poll(lastCenter).toEqual(point);
try{
 await page.goto('http://127.0.0.1:8000/');await expectCenter(points[2].location);
 await page.getByRole('button',{name:'行程详情',exact:true}).first().click();await page.locator('.itinerary-stop h3').filter({hasText:'深圳人才公园'}).click();await expectCenter(points[0].location);
 cityBlocked=false;cityWaiters.splice(0).forEach(r=>r());await page.waitForTimeout(200);await expectCenter(points[0].location);
 await page.screenshot({path:resolve(out,'selected-cross-city.png'),fullPage:true});
 await page.getByRole('button',{name:'行程详情',exact:true}).first().click();await page.getByRole('button',{name:'下移 深圳人才公园',exact:true}).click();await expect(page.locator('.itinerary-stop h3').nth(1)).toHaveText('深圳人才公园');
 await page.getByRole('button',{name:'地图规划',exact:true}).click();await expectCenter(points[0].location);await expect(page.locator('.inspector-detail h2')).toContainText('深圳人才公园');
 await page.locator('.day-bar').getByRole('button',{name:/第 2 天/}).click();await expectCenter(points[3].location);
 await page.locator('.day-bar').getByRole('button',{name:/第 1 天/}).click();await expectCenter(points[2].location);
 await page.getByRole('button',{name:'查看全部地点',exact:true}).click();await expect.poll(()=>page.evaluate(()=>window.mapEvents.at(-1)?.type)).toBe('fit');
 await page.waitForTimeout(100);if(await page.evaluate(()=>window.mapEvents.at(-1)?.type)!=='fit')throw Error('Overview overridden');
 if(errors.length)throw Error(errors.join('\n'));
 writeFileSync(resolve(out,'browser-report.json'),JSON.stringify({errors,checks:['last-active-day-fallback','selected-before-last-node','late-city-response-preserves-cross-city-selection','selection-survives-reorder-and-navigation','day-change-fallback','explicit-overview'],events:await page.evaluate(()=>window.mapEvents)},null,2));
 console.log('MAP SELECTED FIRST / DAY FALLBACK / LATE CITY RESPONSE: PASS');
}catch(e){await page.screenshot({path:resolve(out,'failure.png'),fullPage:true});throw e}finally{await browser.close()}
