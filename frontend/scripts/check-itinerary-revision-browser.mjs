import {chromium,expect} from '@playwright/test';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
const out=resolve(import.meta.dirname,'../../data/qa21');
let state=JSON.parse(readFileSync(resolve(out,'unselected-state.json'),'utf8'));state.mode='demo';state.onboarding_completed=true;
const errors=[];const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}});page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/v1/**',async route=>{const req=route.request(),path=new URL(req.url()).pathname;let data=state;
 if(path.endsWith('/capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'revision20-qa',default_mode:'demo',map_configured:false,model_configured:true};
 else if(path.endsWith('/conversations')&&req.method()==='GET')data={sessions:[]};
 else if(path.endsWith('/archives'))data={archives:[]};
 else if(path.endsWith('/active-day')){state={...state,active_day:req.postDataJSON().day,revision:state.revision+1};data=state}
 await route.fulfill({json:data});
});
try{
 await page.goto('http://127.0.0.1:8000/');await page.getByRole('button',{name:'行程详情',exact:true}).first().click();
 await expect(page.locator('.day-bar>div').first().getByRole('button')).toHaveCount(3);
 await expect(page.locator('.itinerary-title h2')).toContainText('第 2 天');
 await expect(page.locator('.itinerary-stop')).toHaveCount(1);
 await expect(page.locator('.itinerary-stop')).toContainText('市民中心公园');
 await expect(page.locator('.visit-suggestion-card')).toHaveCount(3);
 await page.screenshot({path:resolve(out,'second-day.png'),fullPage:true});
 await page.locator('.day-bar>div').first().getByRole('button').nth(2).click();
 await expect(page.locator('.itinerary-title h2')).toContainText('第 3 天');
 await expect(page.locator('.itinerary-stop')).toHaveCount(0);
 await expect(page.locator('.visit-suggestion-card')).toHaveCount(0);
 await expect(page.locator('.itinerary-page')).not.toContainText('D-OLD');
 await expect(page.locator('.day-bar button.active')).toContainText('12-06');
 await page.screenshot({path:resolve(out,'third-day-return.png'),fullPage:true});
 await page.locator('.day-bar>div').first().getByRole('button').nth(0).click();
 await expect(page.locator('.itinerary-stop')).toHaveCount(2);
 await expect(page.locator('.itinerary-stop').first()).toContainText('莆田站');
 if(errors.length)throw Error(errors.join('\n'));
 writeFileSync(resolve(out,'browser.json'),JSON.stringify({passed:true,errors,checks:['three-day-tabs','second-day-replaced','unselected-activities-remain-recommendations','third-day-unselected-empty','old-service-invalidated','outbound-preserved']},null,2));
 console.log('UNSELECTED THIRD DAY / FEEDBACK BROWSER: PASS');
}finally{await browser.close()}
