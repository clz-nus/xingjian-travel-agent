import {chromium,expect} from '@playwright/test';
import {readFileSync,mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'../..'),out=resolve(root,'data/qa13');mkdirSync(out,{recursive:true});
const state=JSON.parse(readFileSync(resolve(root,'data/qa07/state.json'),'utf8'));
let account={profile:{name:'测试',home_city:'',bio:'',interests:'',dietary:''},settings:{remember_chat:true,chat_retention_days:0,trip_retention_days:0},configuration:{model:'gpt-4.1-mini',configured:{},flyai:{enabled:false,configured:false,installed:true},rail:{enabled:true,installed:true,node_available:true}},footprints:[]};
const calls=[],errors=[];const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true}),page=await browser.newPage({viewport:{width:1440,height:1000}});page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/v1/**',async route=>{const req=route.request(),path=new URL(req.url()).pathname,body=req.postDataJSON();let data={};
 if(path.endsWith('/capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'flyai-settings-qa',default_mode:'demo',map_configured:false};
 else if(path.endsWith('/account')){
  if(req.method()==='POST'){calls.push({kind:'save',enabled:body.flyai?.enabled,keyProvided:body.keys?.FLYAI_API_KEY==='test-flyai-key'});account.configuration.flyai.enabled=body.flyai.enabled;account.configuration.flyai.configured=true;account.configuration.configured.FLYAI_API_KEY=true}
  data=account;
 }
 else if(path.endsWith('/flight-provider/test')){calls.push({kind:'test',...body});data={ok:true,count:2,message:'飞猪查询成功，返回 2 个匹配航班'}}
 else if(path.endsWith('/conversations')&&req.method()==='GET')data={sessions:[]};
 else if(path.endsWith('/archives'))data={archives:[]};
 else data=state;
 await route.fulfill({json:data});});
try{
 await page.goto('http://127.0.0.1:8000/');await page.getByRole('button',{name:'我的',exact:true}).click();await page.getByRole('button',{name:'记忆与设置',exact:true}).click();
 await page.getByLabel('飞猪 FlyAI API Key',{exact:true}).fill('test-flyai-key');await page.getByLabel('启用飞猪航班查询',{exact:true}).check();await page.getByRole('button',{name:'保存设置',exact:true}).click();
 await expect(page.getByLabel('飞猪 FlyAI API Key',{exact:true})).toHaveValue('');
 if(!calls.some(c=>c.kind==='save'&&c.enabled&&c.keyProvided))throw Error('FlyAI settings not submitted');
 await page.getByText('测试飞猪查询',{exact:true}).click();await page.getByRole('button',{name:'测试航班查询',exact:true}).click();await expect(page.locator('.flyai-settings [role=status]')).toContainText('2 个匹配航班');
 if((await page.locator('body').innerText()).includes('test-flyai-key'))throw Error('Key echoed in page');
 await page.screenshot({path:resolve(out,'flyai-settings.png'),fullPage:true});
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:resolve(out,'flyai-settings-mobile.png'),fullPage:true});
 const width=await page.evaluate(()=>({body:document.body.scrollWidth,viewport:innerWidth}));if(width.body>width.viewport+2)throw Error('Mobile overflow');
 if(errors.length)throw Error(errors.join('\n'));
 writeFileSync(resolve(out,'browser-report.json'),JSON.stringify({errors,width,checks:['save-local-key-and-enable','clear-secret-input','query-test-button','no-key-echo','mobile']},null,2));console.log('FLYAI SETTINGS / TEST QUERY / NO KEY ECHO: PASS');
}finally{await browser.close()}
