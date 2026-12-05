import {chromium,expect} from '@playwright/test';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {resolve} from 'node:path';
const out=resolve(import.meta.dirname,'../../data/qa27');mkdirSync(out,{recursive:true});
const state=JSON.parse(readFileSync(resolve(import.meta.dirname,'fixtures/comparison.json'),'utf8'));
state.mode='demo';state.onboarding_completed=true;state.active_day=3;state.trip_brief.days=3;state.profile.city='深圳';state.visit_recommendations=[];state.meal_suggestions=[];state.place_comparison=null;state.messages=[];state.knowledge_recommendations=null;
const base=Object.values(state.place_archive)[0];
const places=[{...base,id:'gz-museum',name:'广州城市博物馆',city:'广州',category:'博物馆',rating:'4.8',location:[113.32,23.12],photos:[]},{...base,id:'gz-park',name:'广州公园备选',city:'广州',category:'公园',rating:'4.1',location:[113.31,23.13],photos:[]},{...base,id:'gz-food',name:'广州粤菜馆',city:'广州',category:'餐饮服务',rating:'4.5',location:[113.33,23.12],photos:[]}];
for(const p of places)state.place_archive[p.id]=p;
state.candidate_ids=places.map(p=>p.id);state.places=places;state.last_search={city:'广州',query:'景点',near:''};
state.visit_recommendations=[{id:'visits-3',day:3,city:'广州',goal:'广州特色游玩',status:'suggested',place_ids:['gz-museum','gz-park'],choices:[{place_id:'gz-museum',day:3,minutes:90,reason:'符合博物馆兴趣，参考评分4.8；并非按离出发站最近排序。'},{place_id:'gz-park',day:3,minutes:60,reason:'可作为轻松散步的另一种选择。'}]}];
state.meal_result_ids=['day3-lunch'];state.meal_suggestions=[{id:'day3-lunch',day:3,kind:'lunch',label:'午餐',time:'12:00',city:'广州',search_scope:'city',requested_scope:'city',anchor_id:'',anchor_name:'',place_ids:['gz-food'],distances:{},radius_m:1500,status:'suggested'}];
const errors=[];const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROME_PATH,headless:true});const page=await browser.newPage({viewport:{width:1512,height:1050}});page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/v1/**',async route=>{const path=new URL(route.request().url()).pathname;let data=state;if(path.endsWith('/capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'destination27',default_mode:'demo',map_configured:false,model_configured:true};else if(path.endsWith('/conversations')&&route.request().method()==='GET')data={sessions:[]};else if(path.endsWith('/archives'))data={archives:[]};await route.fulfill({json:data})});
try{
 await page.goto('http://127.0.0.1:8000/');await page.getByRole('button',{name:'周边推荐',exact:true}).first().click();
 const visits=page.getByRole('region',{name:'待选游玩推荐'});const cards=page.locator('.visit-suggestion-card');
 await expect(page.locator('.visit-suggestions h3')).toContainText('广州');await expect(cards).toHaveCount(2);await expect(cards.first()).toContainText('广州城市博物馆');await expect(cards.first()).toContainText('参考评分 4.8');
 await expect(page.locator('.meal-group')).toContainText('广州市内备选');await expect(page.locator('.meal-group')).not.toContainText('深圳市内备选');await expect(page.locator('.visit-suggestions')).not.toContainText('离已选的深圳北站');
 await page.screenshot({path:resolve(out,'destination-desktop.png'),fullPage:true});await page.setViewportSize({width:390,height:844});
 const disclosure=page.locator('.responsive-disclosure').filter({has:page.locator('.visit-suggestions')});await expect(disclosure).not.toHaveAttribute('open','');await disclosure.locator(':scope > summary').click();await expect(cards.first()).toBeVisible();await cards.first().scrollIntoViewIfNeeded();await page.screenshot({path:resolve(out,'destination-mobile.png'),fullPage:true});
 if(await page.evaluate(()=>document.body.scrollWidth>innerWidth+2))throw Error('Mobile horizontal overflow');if(errors.length)throw Error(errors.join('\n'));
 writeFileSync(resolve(out,'destination-browser.json'),JSON.stringify({passed:true,errors,checks:['destination-city-label','source-city-does-not-label-dining','quality-visible','semantic-order-preserved','mobile-disclosure','no-overflow']},null,2));console.log('DESTINATION CITY / SEPARATE RANKING UI: PASS');
}finally{await browser.close()}
