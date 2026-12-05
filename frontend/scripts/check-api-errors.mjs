import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const source=readFileSync(new URL('../src/types.ts',import.meta.url),'utf8');
const code=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText;
const {request}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
for(const body of ['Internal Server Error','<html>Bad Gateway</html>','']){
 globalThis.fetch=async()=>new Response(body,{status:500});
 await assert.rejects(request('/test',{}),e=>e.message.includes('服务暂时未能完成操作')&&!e.message.includes('Unexpected token'));
}
globalThis.fetch=async()=>new Response('{"detail":{"message":"计划已更新，请刷新后重试。"}}',{status:409});
await assert.rejects(request('/test',{}),{message:'计划已更新，请刷新后重试。'});
globalThis.fetch=async()=>new Response('{"revision":4}',{status:200});
assert.equal((await request('/test',{})).revision,4);
globalThis.fetch=async()=>new Response('bad response',{status:200});
await assert.rejects(request('/test'),e=>e.message.includes('服务返回的数据无法读取'));
console.log('NON_JSON_ERRORS_AND_JSON_CONFLICTS: PASS');
