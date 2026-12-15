// Scripted operator journey with test elements and real WSGI request/response pairs.
import {strict as assert} from "node:assert";
import {readFileSync} from "node:fs";
import {createContext,runInContext} from "node:vm";

const read = name => readFileSync(new URL("../repair_loop/static/"+name,import.meta.url),"utf8");
const elements = new Map([...read("index.html").matchAll(/ id="([\w-]+)"/g)]
  .map(m => [m[1], { addEventListener(event,handler){ this[event]=handler; } }]));
const document = {
  getElementById(id) { assert(elements.has(id)); return elements.get(id); },
  querySelectorAll() { return []; },
  querySelector() { return null; },
  addEventListener(event,handler) { this[event]=handler; },
};
const log = JSON.parse(readFileSync(0,"utf8"));
const fetch = async (url,init) => {
  const step = log.shift();
  assert(step,"Unexpected request");
  assert.equal(url,step.url);
  assert.equal(init.method,step.method);
  assert.deepEqual(JSON.parse(init.body||"null"),step.body);
  assert.equal(init.headers["Content-Type"],"application/json");
  assert.equal(init.cache,"no-store");
  if(step.response===null) throw Error("Missing response");
  return {status:200,ok:true,json:async()=>step.response};
};
const context=createContext({console:{assert},document,fetch});
await runInContext(read("app.js"),context);
const page = () => elements.get("page").innerHTML;
const notice = () => elements.get("notice").textContent;
const actions = [];
async function click(key,value){
  const area = key==="project" ? elements.get("projects").innerHTML : page();
  assert(area.includes('data-'+key+'="'+value+'"'),"Missing control "+value);
  document.click({target:{closest:()=>({dataset:{[key]:value}})}});
  actions.push({[key]:value});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(runInContext("busy",context),false);
}
for (const kind of ["retrieval","tool"]) {
  if(kind==="tool") await click("project","1");
  assert(page().includes(kind==="retrieval"?"Document retrieval":"Tool lookup"));
  assert(page().includes("6 of 6 passed"));
  assert(page().includes("Release locally"));
  await click("tab","Evidence");
  assert(page().includes("Telemetry receipt"));
  assert(page().includes("Protected regressions"));
  await click("tab","Review");
  assert(page().includes("View unified diff"));
  await click("act","promote");
  assert(page().includes("Released locally"));
  assert(page().includes("Roll back"));
  assert(!page().includes("Release locally"));
  assert(notice().includes(kind==="tool"?"Review the active version":"Local release updated"));
  await click("act","rollback");
  assert(page().includes("Rolled back"));
  assert(page().includes("Recheck"));
  assert(!page().includes("Roll back"));
  await click("tab","History");
  assert(page().includes("Previous version restored"));
  assert(page().includes("The baseline is serving local requests"));
}
assert.equal(log.length,0);
console.log(JSON.stringify(actions));
