import {readFileSync} from 'node:fs';
import {chromium,expect} from '@playwright/test';

let state=JSON.parse(readFileSync(new URL('fixtures/comparison.json',import.meta.url),'utf8'));
state={...state,mode:'demo',onboarding_completed:true,messages:[]};
const submitted=[];
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROME_PATH,headless:true});
const page=await browser.newPage({viewport:{width:1440,height:900}});
const errors=[];
page.on('pageerror',error=>errors.push(error.message));

await page.addInitScript(()=>{
 class ControlledEventSource{
  static CLOSED=2;
  constructor(url){this.url=url;this.readyState=1;window.testStream=this;window.connectCount=(window.connectCount||0)+1}
  addEventListener(name,listener){if(name==='update')this.update=listener}
  close(){this.readyState=2}
  disconnect(terminal=false){this.readyState=terminal?2:0;this.onerror?.()}
  reconnect(){this.readyState=1;this.onopen?.()}
  emit(id,type,payload){this.update({data:JSON.stringify({event_id:id,type,payload})})}
 }
 window.EventSource=ControlledEventSource;
});
await page.route('**/api/v1/**',async route=>{
 const req=route.request(),path=new URL(req.url()).pathname;
 let data=state;
 if(path.endsWith('/capabilities'))data={app:'travel-agent',ui_protocol:11,storage_id:'reconnect-test',default_mode:'demo',map_configured:false};
 else if(path.endsWith('/conversations')&&req.method()==='GET')data={sessions:[]};
 else if(path.endsWith('/archives'))data={archives:[]};
 else if(path.endsWith('/turns')){
  submitted.push(req.postDataJSON());
  data={turn_id:'turn-'+submitted.length};
 }
 await route.fulfill({json:data});
});

async function send(text,id){
 await page.getByRole('textbox',{name:'出行需求'}).fill(text);
 await page.getByRole('button',{name:'发送消息'}).click();
 await expect.poll(()=>page.evaluate(()=>window.testStream?.url)).toContain(id);
}
function completed(id,reply){
 return {...state,revision:state.revision+1,messages:[...state.messages,
  {id:'u-'+id,turn_id:id,role:'user',text:'查返程方案'},
  {id:'a-'+id,role:'assistant',text:reply,views:[{page:'transport',day:state.active_day,label:'查看交通'}]},
 ]};
}

try{
 await page.goto('http://127.0.0.1:8000/');
 await send('查返程方案','turn-1');
 await page.evaluate(()=>window.testStream.disconnect());
 await expect(page.getByRole('status').filter({hasText:'正在恢复本轮回复'})).toBeVisible();
 await expect(page.getByRole('button',{name:'停止生成'})).toBeVisible();
 await page.getByRole('button',{name:'周边推荐',exact:true}).first().click();
 state=completed('turn-1','已有可比较的返程方案');
 await page.evaluate(saved=>{
  const stream=window.testStream;
  stream.reconnect();
  stream.emit('2','itinerary.committed',{state:saved});
  stream.emit('2','itinerary.committed',{state:saved});
  stream.emit('3','workspace.navigate',{page:'transport',phase:'committed'});
  stream.emit('4','turn.completed',{revision:saved.revision});
 },state);
 await expect(page.locator('.message.assistant').getByText('已有可比较的返程方案',{exact:true})).toHaveCount(1);
 await expect(page.locator('.work-head h1')).toHaveText('周边推荐');
 if(submitted.length!==1||await page.evaluate(()=>window.connectCount)!==1)throw Error('Retry created a second conversation turn or stream');

 await send('再查一段返程','turn-2');
 state=completed('turn-2','已从会话恢复的结果');
 await page.evaluate(()=>window.testStream.disconnect(true));
 await expect(page.locator('.message.assistant').getByText('已从会话恢复的结果',{exact:true})).toBeVisible();
 await expect(page.getByRole('button',{name:'停止生成'})).toHaveCount(0);
 if(submitted.length!==2)throw Error('Snapshot recovery sent another turn');
 if(errors.length)throw Error(errors.join('\\n'));
 console.log('TURN RECONNECT / DUPLICATE EVENTS / MANUAL NAVIGATION / SNAPSHOT RECOVERY: PASS');
}finally{
 await browser.close();
}
