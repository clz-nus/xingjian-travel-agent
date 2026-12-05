import {chromium} from '@playwright/test';
import {readFileSync,mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'../..'),out=resolve(root,'data/qa07');mkdirSync(out,{recursive:true});
const source=JSON.parse(readFileSync(resolve(import.meta.dirname,'fixtures/workspace.json'),'utf8'));let state=structuredClone(source);
const account={profile:{name:'一位慢旅行的人',home_city:'杭州',bio:'沿着山水，慢慢出发。',interests:'博物馆,自然',dietary:'清淡'},settings:{remember_chat:true,chat_retention_days:0,trip_retention_days:0},configuration:{model:'gpt-4.1-mini',configured:{OPENAI_API_KEY:true}},footprints:[{id:'f1',province:'浙江',date:'2026-05-01',year:2026,title:'杭州慢旅行',places:['西湖','浙江省博物馆']},{id:'f2',province:'广东',date:'2026-10-01',year:2026,title:'深圳海滨两日',places:['深圳人才公园','深圳湾公园']},{id:'f3',province:'广东',date:'2026-11-01',year:2026,title:'广州周末',places:['沙面']}]};
const archived={id:'favorite-demo',title:'杭州，留一点时间给山水',created_at:'2026-11-30',date:'2026-12-05',city:'杭州',days:1,stop_count:3};
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROME_PATH,headless:true});const page=await browser.newPage({viewport:{width:1440,height:1000},deviceScaleFactor:1});const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/v1/**',async route=>{const req=route.request(),url=new URL(req.url()),path=url.pathname,body=req.postDataJSON();let data={};
 if(path.endsWith('/capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'browser-qa',default_mode:'demo',map_configured:false};
 else if(path.endsWith('/conversations')&&req.method()==='GET')data={sessions:[{id:state.id,city:'杭州',date:state.profile.date,days:1,stop_count:3,updated_at:'2026-12-01',recoverable:true}]};
 else if(path.endsWith('/conversations'))data=state;
 else if(path.endsWith('/account'))data=account;
 else if(path.endsWith('/archives'))data={archives:[archived]};
 else if(path.endsWith('/reference')){state.archive_references=[{id:body.archive_id,title:archived.title}];state.revision++;data=state}
 else if(path.endsWith('/free-node')){const i=body.position==='start'?0:state.stop_ids.indexOf(body.after_id)+1,pid='custom:browser';const p={...state.place_archive[body.after_id||state.stop_ids[0]],id:pid,name:body.content||'休息',category:'自由安排;休息',address:'自由节点，不额外安排交通',virtual:true};state.place_archive[pid]=p;state.stop_ids.splice(i,0,pid);state.stop_settings[pid]={day:1,kind:'rest',minutes:body.minutes};state.plan.days[0].stops.splice(i,0,{place_id:pid,day:1,arrival:'11:00',departure:'11:30',minutes:30,kind:'rest',counts_toward_load:false});state.plan.stops=state.plan.days[0].stops;state.revision++;data=state}
 else if(path.endsWith('/legs/compare'))data={from_id:body.from_id,to_id:body.to_id,base_revision:state.revision,scope:'city',options:[{mode:'walking',available:true,route:{duration_minutes:28,distance_m:2100,source:'界面测试数据'}},{mode:'driving',available:true,route:{duration_minutes:8,distance_m:3000,source:'界面测试数据'}},{mode:'transit',available:true,route:{duration_minutes:19,distance_m:2600,source:'界面测试数据 · 公交接驳'}}]};
 else if(path.endsWith('/weather'))data=state;
 else if(path.includes('/browse/')){const id=decodeURIComponent(path.split('/browse/')[1]);data={context_token:'qa',place:state.place_archive[id],places:[],groups:{},notes:[],anchor_id:id}}
 else data=state;
 await route.fulfill({json:data});});
await page.goto('http://127.0.0.1:8000/');await page.getByRole('button',{name:'行程详情',exact:true}).first().click();await page.locator('.itinerary-stop').first().waitFor();
await page.screenshot({path:resolve(out,'01-itinerary.png'),fullPage:true});
await page.locator('.free-node-insert').nth(1).click();await page.locator('.free-node-dialog').waitFor();await page.screenshot({path:resolve(out,'02-free-node.png')});await page.getByRole('button',{name:'加入时间线',exact:true}).click();await page.locator('.free-node-dialog').waitFor({state:'hidden'});
if(await page.locator('.itinerary-stop').filter({hasText:'休息'}).count()===0)throw Error('Missing free node');
await page.getByRole('button',{name:'我的',exact:true}).click();await page.locator('.account-tabs').waitFor();await page.getByRole('button',{name:'旅行足迹',exact:true}).click();await page.locator('.footprint-map>svg[role=img] path').first().waitFor();await page.screenshot({path:resolve(out,'03-footprints.png')});
await page.getByRole('button',{name:'记忆与设置',exact:true}).click();await page.screenshot({path:resolve(out,'04-settings.png')});await page.getByRole('button',{name:'关闭我的空间',exact:true}).click();
await page.locator('.export-menu summary').click();await page.screenshot({path:resolve(out,'05-export.png')});await page.locator('.export-menu summary').click();
await page.getByRole('button',{name:'收藏',exact:true}).click();await page.locator('.personal-trip-list article').waitFor();await page.screenshot({path:resolve(out,'06-library.png')});await page.getByRole('button',{name:'关闭我的空间',exact:true}).click();
await page.getByRole('button',{name:'交通安排',exact:true}).click();await page.getByRole('button',{name:'比较这段交通',exact:true}).last().click();await page.locator('.segment-options article').first().waitFor();await page.screenshot({path:resolve(out,'07-transport.png')});
await page.setViewportSize({width:390,height:844});await page.locator('.personal-menu>summary').click();await page.getByRole('button',{name:'我的',exact:true}).click();await page.getByRole('button',{name:'旅行足迹',exact:true}).click();await page.locator('.footprint-map>svg[role=img] path').first().waitFor();await page.screenshot({path:resolve(out,'08-mobile.png')});
const layout=await page.evaluate(()=>({width:innerWidth,body:document.body.scrollWidth,panels:[...document.querySelectorAll('.personal-surface')].map(e=>({left:e.getBoundingClientRect().left,right:e.getBoundingClientRect().right,top:e.getBoundingClientRect().top,bottom:e.getBoundingClientRect().bottom}))}));
if(layout.body>layout.width+2)errors.push('Horizontal document overflow: '+JSON.stringify(layout));
writeFileSync(resolve(out,'browser-report.json'),JSON.stringify({errors,layout,checks:['itinerary','custom-node','footprint-map','settings','export-menu','favorites','transport-comparison','mobile']},null,2));await browser.close();if(errors.length)throw Error(errors.join('\n'));console.log('BROWSER WORKSPACE CHECKS: PASS');
