import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {JSDOM,VirtualConsole} from 'jsdom';
let input='';for await(const part of process.stdin)input+=part;
const cases=JSON.parse(input.replace(/^\uFEFF/,'')),root=resolve(import.meta.dirname,'..');
const html=readFileSync(resolve(root,'dist/index.html'),'utf8'),asset=html.match(/src="(\/assets\/[^"]+\.js)"/)[1],code=readFileSync(resolve(root,'dist'+asset),'utf8');
let failures=0,storedFailures=0;
for(const [index,s] of cases.entries()){
 if(s.fixture_error){storedFailures++;continue}
 const errors=[],vc=new VirtualConsole();vc.on('jsdomError',e=>errors.push(e.detail?.message||e.message));
 const dom=new JSDOM(html.replace(/<script\b[^>]*>[\s\S]*?<\/script>/g,''),{url:'http://127.0.0.1:8000/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:vc}),w=dom.window;
 w.ResizeObserver=class{observe(){} disconnect(){}};
 w.HTMLElement.prototype.scrollIntoView=function(){};
 w.localStorage.setItem('xingjian:ui3:fixture-db:active-session',s.id);
 w.AMap={Map:class{on(){} add(){} remove(){} setFitView(){} setZoomAndCenter(){} resize(){} destroy(){}},Marker:class{on(){}},Polyline:class{}};
 w.addEventListener('error',e=>errors.push(e.error?.message||e.message));
 w.fetch=async(url,options)=>{
  const path=String(url);
  const data=path.includes('capabilities')?{app:'travel-agent',ui_protocol:11,storage_id:'fixture-db',default_mode:s.mode,model_configured:false,map_configured:true,search_configured:true}:
   path.includes('map-config')?{key:'test',configured:true}:
   path.endsWith('/conversations')&&!options?.method?{sessions:[{id:s.id,recoverable:true}]}:structuredClone(s);
  return {ok:true,status:200,json:async()=>data};
 };
 w.eval(code);await new Promise(r=>setTimeout(r,60));
 for(const i of [1,2,3,0]){w.document.querySelectorAll('.rail>button')[i]?.click();await new Promise(r=>setTimeout(r,20))}
 if(errors.length||w.document.querySelectorAll('.rail>button').length!==4){failures++;console.log('CASE',index,'FAILED',errors.slice(0,2).join(' | '))}
 dom.window.close();
}
console.log('SAVED_TRIP_CASES',cases.length,'UI_FAILURES',failures,'DATA_FAILURES',storedFailures);
process.exitCode=failures||storedFailures?1:0;
