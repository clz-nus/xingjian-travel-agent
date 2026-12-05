import {chromium,expect} from '@playwright/test';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
const out=resolve(import.meta.dirname,'../../data/qa11fix'),seed=JSON.parse(readFileSync(resolve(out,'seed.json'),'utf8')),base='http://127.0.0.1:8012';
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true}),page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
page.on('pageerror',e=>errors.push(e.message));
await page.addInitScript(seed=>localStorage.setItem('xingjian:ui3:'+seed.storage_id+':active-session',seed.active_id),seed);
try{
 await page.goto(base);await page.getByRole('button',{name:'行程详情',exact:true}).first().click();
 await page.getByRole('button',{name:'调整位置 '+seed.name,exact:true}).first().click();
 const dialog=page.getByRole('dialog',{name:'调整节点位置'});
 await dialog.getByLabel('目标日期').selectOption('2');await dialog.getByLabel('放置方式').selectOption('end');
 await page.route('**/move-stop',route=>route.fulfill({status:500,contentType:'text/plain',body:'Internal Server Error'}));
 await dialog.getByRole('button',{name:'保存位置',exact:true}).click();
 await expect(dialog.getByRole('alert')).toContainText('服务暂时未能完成操作');
 if((await dialog.innerText()).includes('Unexpected token'))throw Error('Raw JSON parser error leaked');
 await page.unroute('**/move-stop');
 await dialog.getByRole('button',{name:'保存位置',exact:true}).click();await expect(dialog).toBeHidden();
 await expect(page.locator('.day-bar button.active')).toContainText('第 2 天');
 const s=await (await page.request.get(base+'/api/v1/conversations/'+seed.active_id)).json();
 if(s.revision!==seed.revision+1||seed.managed_ids.some(id=>s.stop_settings[id].day!==2))throw Error('Legacy chain not saved completely');
 await page.screenshot({path:resolve(out,'legacy-position-saved.png'),fullPage:true});
 if(errors.length)throw Error(errors.join('\n'));
 writeFileSync(resolve(out,'browser-report.json'),JSON.stringify({errors,checks:['legacy-user-snapshot','non-json-500-message','retry-position-save','whole-chain-day-two','persisted-revision']},null,2));
 console.log('LEGACY POSITION SAVE / FRIENDLY ERROR / RETRY: PASS');
}finally{await browser.close()}
