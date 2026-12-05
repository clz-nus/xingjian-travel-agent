import {chromium,expect} from '@playwright/test';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'../..'),out=resolve(root,'data/qa17');
let state=JSON.parse(readFileSync(resolve(out,'flow-after-state.json'),'utf8'));state.onboarding_completed=true;
state.arrival_options.selection_created=Date.now()/1000;state.arrival_options.ticket_query.queried_at=new Date().toISOString();
const errors=[];let queries=0;
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}});page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/v1/**',async route=>{const req=route.request(),path=new URL(req.url()).pathname;let data=state;
 if(path.endsWith('/capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'agent-17-qa',default_mode:'demo',map_configured:false,model_configured:true};
 else if(path.endsWith('/conversations')&&req.method()==='GET')data={sessions:[]};
 else if(path.endsWith('/archives'))data={archives:[]};
 else if(path.endsWith('/active-day')){state={...state,active_day:req.postDataJSON().day,revision:state.revision+1};data=state;} else if(path.endsWith('/revisions')){const body=req.postDataJSON();state={...state,active_day:body.active_day||state.active_day,revision:state.revision+1};data=state;}
 else if(path.endsWith('/arrival-options')){queries++;data=state.arrival_options;}
 await route.fulfill({json:data});
});
try{
 await page.goto('http://127.0.0.1:8000/');await page.getByRole('button',{name:'行程详情',exact:true}).first().click();
 await expect(page.locator('.itinerary-title h2')).toContainText('第 2 天');
 await expect(page.locator('.itinerary-stop')).toHaveCount(2);
 await expect(page.locator('.itinerary-stop').first()).toContainText('莲花山公园');
 await page.screenshot({path:resolve(out,'day-two-itinerary.png'),fullPage:true});
 await page.getByRole('button',{name:'交通安排',exact:true}).click();
 await expect(page.locator('.arrival-summary header h3')).toContainText('深圳');
 await expect(page.locator('.arrival-summary header h3')).toContainText('莆田');
 await expect(page.locator('.transport-date-form')).toContainText('2026-12-04');
 await expect(page.locator('.transport-placement')).toContainText('第 2 天');
 await expect(page.locator('.arrival-grid')).toContainText('D2326');
 await page.locator('.day-bar>div').first().getByRole('button').first().click();
 await expect(page.locator('.day-bar button.active')).toContainText('第 1 天');
 await expect(page.locator('.transport-date-form')).toContainText('2026-12-04');
 if(queries)throw Error('Browsing day one needlessly re-queried independent day-two leg: '+queries);
 await page.screenshot({path:resolve(out,'return-day-two.png'),fullPage:true});
 await page.getByRole('button',{name:'行程详情',exact:true}).first().click();
 await expect(page.locator('.itinerary-title h2')).toContainText('第 1 天');
 await expect(page.locator('.itinerary-stop')).toHaveCount(2);
 await expect(page.locator('.itinerary-stop').first()).toContainText('莆田站');
 await page.setViewportSize({width:390,height:844});
 await page.screenshot({path:resolve(out,'day-one-mobile.png'),fullPage:true});
 const width=await page.evaluate(()=>({document:document.body.scrollWidth,viewport:innerWidth}));
 if(width.document>width.viewport+2)errors.push('Horizontal overflow');
 if(errors.length)throw Error(errors.join('\n'));
 writeFileSync(resolve(out,'browser-report.json'),JSON.stringify({passed:true,errors,queries,width,checks:['day-two-visits','day-one-fixed-outbound','return-direction','independent-leg-date','no-view-induced-requery','mobile']},null,2));
 console.log('AGENT DAY / RETURN CONTEXT BROWSER: PASS');
}finally{await browser.close()}
