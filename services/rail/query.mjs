// Fixed read-only MCP bridge. JSON goes to stdout; provider diagnostics stay on stderr.
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';
import {createInterface} from 'node:readline';
import {fileURLToPath} from 'node:url';
const input=createInterface({input:process.stdin,crlfDelay:Infinity});
let payload;for await(const line of input){if(line.trim()){payload=JSON.parse(line);break}}
input.close();
const transport=new StdioClientTransport({command:process.execPath,args:[fileURLToPath(new URL('./node_modules/12306-mcp/build/index.js',import.meta.url))],stderr:'pipe'});
transport.stderr?.resume();
const client=new Client({name:'xingjian-readonly-rail',version:'0.12.0'});
const guard=setTimeout(async()=>{await client.close().catch(()=>{});process.exit(1)},18000);
async function tool(name,args){
 const r=await client.callTool({name,arguments:args},undefined,{timeout:12000});
 if(r.isError)throw Error('铁路 MCP 查询失败');
 if(r.structuredContent)return r.structuredContent;
 const text=(r.content||[]).filter(v=>v.type==='text').map(v=>v.text).join('\n');
 if(text.includes('没有查询到相关车次')||text.includes('未查询到相关车次'))return [];
 try{return JSON.parse(text)}catch{throw Error('铁路 MCP 未返回结构化车次数据')}
}
try{
 await client.connect(transport);
 const catalog=await client.listTools();if(!catalog.tools.some(t=>t.name==='get-tickets'))throw Error('MCP 不支持铁路查询');
 if(payload.probe){console.log(JSON.stringify({ok:true,tools:catalog.tools.map(t=>t.name)}))}
 else{
  const result=await tool('get-tickets',{date:payload.date,fromStation:payload.origin,toStation:payload.destination,trainFilterFlags:'GD',format:'json',sortFlag:'startTime',limitedNum:0});
  if(!Array.isArray(result))throw Error('铁路 MCP 返回结构不完整');
  console.log(JSON.stringify({ok:true,rows:result}));
 }
}catch(e){console.log(JSON.stringify({ok:false,error:e.message}));process.exitCode=1}
finally{clearTimeout(guard);await client.close()}
