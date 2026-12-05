import {chromium,expect} from '@playwright/test';
import {readFileSync,mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'../..'),out=resolve(root,'data/qa131');mkdirSync(out,{recursive:true});
let state=JSON.parse(readFileSync(resolve(import.meta.dirname,'fixtures/workspace.json'),'utf8'));
state={...state,id:'traffic-date-fixture',revision:1,mode:'demo',profile:{...state.profile,origin_city:'深圳',city:'莆田',date:''},active_day:2,onboarding_completed:true,trip_brief:{...state.trip_brief,days:2},transport_request:{id:'return-fixture',origin_city:'深圳',destination_city:'莆田',purpose:'return',day:2,day_explicit:true,position:'start'}};
let queries=0;const errors=[];
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROME_PATH,headless:true}),page=await browser.newPage({viewport:{width:1440,height:1000}});page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/v1/**',async route=>{const req=route.request(),path=new URL(req.url()).pathname,body=req.postDataJSON();let data={};
 if(path.endsWith('/capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'traffic-date-qa',default_mode:'demo',map_configured:false};
 else if(path.endsWith('/conversations')&&req.method()==='GET')data={sessions:[]};
 else if(path.endsWith('/revisions')){state={...state,profile:body.profile,revision:state.revision+1};data=state}
 else if(path.endsWith('/arrival-options')){
  queries++;const day=state.profile.date?'2026-12-04':'';
  const service={id:'flight-fixture',mode:'flight',service_number:'CA1883（界面测试）',from_name:'深圳宝安',to_name:'浦东',date:day,departure_time:'21:00',arrival_time:'23:20',duration_minutes:140,price:400,source:'界面测试数据',queried_at:new Date().toISOString()};
  data={available:true,origin_city:'深圳',destination_city:'莆田',date:day,placement:{day:2,position:'start'},options:[{option_id:'flight-test',mode:'flight',label:'飞机方案（界面测试）',available:true,pending:!day,duration_range:[50,100],route:{duration_minutes:140},...(day?{selected_service:service}:{})}],ticket_query:{status:day?'queried':'needs_date',message:day?'界面测试：查询已完成':'未设置日期，尚未查询真实班次',offers:day?[service]:[]}};
 }
 else data=state;
 await route.fulfill({json:data});});
try{
 await page.goto('http://127.0.0.1:8000/');await page.getByRole('button',{name:'交通安排',exact:true}).click();
 await expect(page.locator('.transport-date-form')).toContainText('尚未设置日期');await expect(page.locator('.ticket-services')).toContainText('尚未查询真实班次');
 await page.getByLabel('交通查询的行程首日日期',{exact:true}).fill('2026-12-03');await page.getByRole('button',{name:'设置日期并查询',exact:true}).click();
 await expect(page.locator('.arrival-grid')).toContainText('CA1883');await expect(page.locator('.work-head h1')).toHaveText('交通安排');await expect(page.locator('.transport-date-form')).toContainText('2026-12-04');
 if(queries!==2)throw Error('Duplicate date queries: '+queries);
 const above=await page.evaluate(()=>!!(document.querySelector('.ticket-services').compareDocumentPosition(document.querySelector('.arrival-grid'))&Node.DOCUMENT_POSITION_FOLLOWING));if(!above)throw Error('Query status hidden below options');
 await page.screenshot({path:resolve(out,'traffic-query-date.png'),fullPage:true});await page.setViewportSize({width:390,height:844});await page.screenshot({path:resolve(out,'traffic-query-date-mobile.png'),fullPage:true});
 const width=await page.evaluate(()=>({body:document.body.scrollWidth,viewport:innerWidth}));if(width.body>width.viewport+2)throw Error('Mobile overflow');if(errors.length)throw Error(errors.join('\n'));
 writeFileSync(resolve(out,'browser-report.json'),JSON.stringify({queries,width,errors,checks:['date-required-prominent','query-state-above-options','first-day-to-second-day-date','date-save-stays-transport','single-refresh','service-details']},null,2));console.log('TRAFFIC DATE AND QUERY VISIBILITY: PASS');
}finally{await browser.close()}
