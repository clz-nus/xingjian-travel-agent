import {chromium,expect} from '@playwright/test';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {resolve} from 'node:path';
const out=resolve(import.meta.dirname,'../../data/qa22');mkdirSync(out,{recursive:true});
let state=JSON.parse(readFileSync(resolve(import.meta.dirname,'fixtures/comparison.json'),'utf8'));state.mode='demo';state.onboarding_completed=true;state.messages[0].references=['park'];state.messages[0].reference_places=[state.place_archive.park];
// Populate nine equally relevant restaurants per center to detect UI truncation.
for(const group of state.meal_suggestions.filter(g=>g.comparison)){
 const first=state.place_archive[group.place_ids[0]],prefix=first.id.startsWith('park')?'park-food-':'fishing-food-',label=prefix.startsWith('park')?'公园餐厅':'海边餐厅';
 for(let i=group.place_ids.length;i<9;i++){
  const p={...first,id:prefix+i,name:label+i};state.place_archive[p.id]=p;state.places.push(p);state.candidate_ids.push(p.id);group.place_ids.push(p.id);group.distances[p.id]=i*100;
 }
}
const errors=[],requests=[];
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROME_PATH,headless:true});
const page=await browser.newPage({viewport:{width:1512,height:1050}});page.on('pageerror',e=>errors.push(e.message));
await page.addInitScript(()=>{window.EventSource=class{constructor(){this.handlers={};window.editStream=this}addEventListener(n,fn){this.handlers[n]=fn}close(){}emit(type,payload){this.handlers.update?.({data:JSON.stringify({event_id:crypto.randomUUID(),type,payload})})}}});
await page.route('**/api/v1/**',async route=>{
 const req=route.request(),path=new URL(req.url()).pathname;let data=state;
 if(req.method()==='POST')requests.push({path,body:req.postDataJSON()});
 if(path.endsWith('/capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'comparison-edit22',default_mode:'demo',map_configured:false,model_configured:true};
 else if(path.endsWith('/conversations')&&req.method()==='GET')data={sessions:[]};
 else if(path.endsWith('/archives'))data={archives:[]};
 else if(path.endsWith('/turns'))data={turn_id:'edited-turn'};
 else if(path.endsWith('/compare-places')){
  const b=req.postDataJSON();state=structuredClone(state);state.revision++;
  state.meal_result_ids=[];state.meal_suggestions=[];state.visit_recommendations=[];state.candidate_ids=[];
  state.place_comparison={day:2,topic:b.topic,place_ids:b.place_ids,places:b.place_ids.map(id=>state.place_archive[id]),group_ids:[]};data=state;
 }
 await route.fulfill({json:data});
});
try{
 await page.goto('http://127.0.0.1:8000/');await page.getByRole('button',{name:'周边推荐',exact:true}).click();
 await expect(page.locator('.place-comparison-grid article')).toHaveCount(2);
 await expect(page.locator('.meal-group')).toHaveCount(2);
 const groups=page.locator('.meal-group');
 await expect(groups.nth(0)).toContainText('市民中心公园');await expect(groups.nth(1)).toContainText('海边钓点');
 await expect(groups.nth(0).locator('.meal-option')).toHaveCount(9);await expect(groups.nth(1).locator('.meal-option')).toHaveCount(9);
 await expect(groups.nth(0)).toContainText('公园餐厅0');await expect(groups.nth(1)).toContainText('海边餐厅0');
 if(await groups.nth(0).textContent().then(v=>v.includes('海边餐厅')))throw Error('The first center contains the other center restaurants');
 await expect(page.locator('.recommendation-grid')).toHaveCount(0);
 await page.screenshot({path:resolve(out,'comparison-desktop.png'),fullPage:true});
 // Cancel editing preserves the existing branch.
 await page.getByRole('button',{name:'编辑消息 1',exact:true}).click();
 await page.getByRole('textbox',{name:'编辑消息内容'}).fill('取消的修改');await page.getByRole('button',{name:'取消编辑'}).click();
 if(requests.some(r=>r.path.endsWith('/turns')))throw Error('Cancelling submitted an edit');
 // Compare two cards through the visible picker.
 await page.getByRole('button',{name:'地图规划',exact:true}).click();
 await page.getByRole('button',{name:'对比 公园餐厅0',exact:true}).click();
 await page.getByRole('button',{name:'对比 公园餐厅1',exact:true}).click();
 await page.getByRole('button',{name:'地点信息',exact:true}).click();
 await expect(page.locator('.place-comparison-grid article')).toHaveCount(2);
 const comparison=requests.find(r=>r.path.endsWith('/compare-places'));
 if(comparison?.body.place_ids.join('|')!=='park-food-0|park-food-1')throw Error('Picker compared incorrect places');
 // Edit an earlier message and replace everything after it.
 await page.getByRole('button',{name:'编辑消息 1',exact:true}).click();
 await page.getByRole('button',{name:'移除引用 市民中心公园',exact:true}).click();
 const replacement='第二天改为只去博物馆，先不要安排海钓';
 await page.getByRole('textbox',{name:'编辑消息内容'}).fill(replacement);
 await page.getByRole('button',{name:'保存并重新生成'}).click();
 await expect(page.getByRole('button',{name:'停止生成'})).toBeVisible();
 const edit=requests.find(r=>r.path.endsWith('/turns'));
 if(edit?.body.edit_message_id!=='u-park'||edit.body.text!==replacement||edit.body.context_token!==''||edit.body.references.length!==0)throw Error('Edit was submitted as a new chat or reused future context');
 await expect(page.locator('.place-comparison')).toHaveCount(0);
 const next=structuredClone(state),base=state.place_archive.park;
 const museum={...base,id:'museum',name:'新分支博物馆',category:'博物馆'};
 next.revision++;next.branch_id='edited-branch';next.messages=[{id:'u-new',role:'user',text:replacement},{id:'a-new',role:'assistant',text:'已改为博物馆，海钓仍未安排。'}];
 next.stop_ids=next.stop_ids.filter(id=>id.startsWith('out-'));next.stop_ids.push('museum');
 next.place_archive=Object.fromEntries(next.stop_ids.map(id=>[id,id==='museum'?museum:state.place_archive[id]]));next.places=Object.values(next.place_archive);
 next.stop_settings=Object.fromEntries(next.stop_ids.filter(id=>id!=='museum').map(id=>[id,state.stop_settings[id]]));next.stop_settings.museum={day:2,kind:'visit',minutes:90};
 next.place_comparison=null;next.meal_suggestions=[];next.meal_result_ids=[];next.visit_recommendations=[];next.candidate_ids=[];next.selected_ids=[];
 next.plan.stops=next.plan.stops.filter(p=>p.day!==2);const stop={place_id:'museum',day:2,arrival:'10:00',departure:'11:30',minutes:90,kind:'visit'};next.plan.stops.push(stop);
 next.plan.days=next.plan.days.map(d=>d.day===2?{...d,stops:[stop],legs:[],finish_time:'11:30',assessment:{...d.assessment,summary:'第 2 天较从容：1 个游览点，游览 90 分钟。'}}:d);next.plan.legs=next.plan.legs.filter(l=>next.stop_ids.includes(l.from_id)&&next.stop_ids.includes(l.to_id));state=next;
 await page.evaluate(s=>{window.editStream.emit('conversation.rewound',{message_id:'u-park'});window.editStream.emit('itinerary.committed',{state:s});window.editStream.emit('turn.completed',{revision:s.revision})},next);
 await expect(page.locator('.message.user')).toHaveCount(1);await expect(page.locator('.message.user')).toContainText(replacement);
 await expect(page.locator('.message-edit')).toHaveCount(0);await expect(page.locator('.place-comparison')).toHaveCount(0);await expect(page.locator('.meal-option')).toHaveCount(0);
 await page.getByRole('button',{name:'行程详情',exact:true}).first().click();
 await expect(page.locator('.itinerary-stop')).toHaveCount(1);await expect(page.locator('.itinerary-stop')).toContainText('新分支博物馆');
 await page.screenshot({path:resolve(out,'edited-branch-desktop.png'),fullPage:true});
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:resolve(out,'edited-branch-mobile.png'),fullPage:true});
 const width=await page.evaluate(()=>({document:document.body.scrollWidth,viewport:innerWidth}));if(width.document>width.viewport+2)errors.push('Horizontal overflow');
 if(errors.length)throw Error(errors.join('\n'));
 writeFileSync(resolve(out,'browser-report.json'),JSON.stringify({passed:true,errors,width,checks:['independent-meal-centers','nine-candidates-per-center','canonical-results','card-comparison-picker','cancel-edit','remove-old-reference','edit-rather-than-append','discard-old-branch','clear-recommendations-and-focus','new-itinerary-only','mobile']},null,2));
 console.log('MULTI-CENTER COMPARISON / MESSAGE EDIT BROWSER: PASS');
}finally{await browser.close()}
