"use strict";
const offline = typeof snapshot !== "undefined";
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "—").replace(/[&<>"']/g, c =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c]);
const short = hash => hash ? hash.slice(0, 10) : "—";
const id = hash => '<code title="'+esc(hash)+'">'+esc(short(hash))+'</code>';
const svg = {
  retrieval:'<circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/>',
  tool:'<path d="m7 5-5 7 5 7m10-14 5 7-5 7M14 3l-4 18"/>',
  event:'<circle cx="12" cy="12" r="4"/><path d="M2 12h6m8 0h6"/>',
  rollback:'<path d="m4 4 0 7h7M4 11a8 8 0 1 1 2 7"/>',
  promote:'<path d="m5 12 5 5 10-11"/>',
  chart:'<path d="M3 7h14m-4-4 4 4-4 4M21 17H7m4 4-4-4 4-4"/>',
  download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
  detail:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8m-8 4h8m-8 4h5"/>'
};
const icon = key => '<svg class="glyph" aria-hidden="true" viewBox="0 0 24 24">'+(svg[key]||svg.event)+'</svg>';
let data=[], index=0, tab="Review", key="", busy=false;
const labels = {incident:"Original failure", fresh:"Fresh requests",protected:"Protected regressions",later:"Follow-up requests"};
const events = {initialize:"Baseline recorded",promote:"Released locally",rollback:"Previous version restored"};
function kind(p){ return p.example ? p.app.split("-").at(-1) : "detail"; }
function title(p){ return p.example ? (kind(p)==="tool"?"Tool lookup":"Document retrieval") : p.app; }
function badge(text,cls=""){return '<span class="verdict '+cls+'">'+esc(text)+'</span>';}
function notice(message,error=false){
  $("notice").hidden=!message;
  $("notice").className=error?"error":"";
  $("notice").textContent=message;
}
function state(p){
  if(p.kind==="promote"&&!p.current)return "Released locally";
  if(!p.report)return "Awaiting review";
  if(!p.current)return p.kind==="rollback"?"Rolled back":"Recheck required";
  return p.report.verdict==="verified"?"Verified":"Keep baseline";
}
function label(patch){
  const [field,value]=Object.entries(patch)[0];
  if(field==="retrieval.depth")return "Search "+value+" results";
  if(value==="unquote(key)")return "Decode the record key";
  return ({"prompt":"Revise the search prompt","code.argument":"Transform the record key",
   "skill":"Change the source field","retrieval.rank":"Change ranking","retrieval.tokens":"Retokenize",
   "tool.pages":"Change the page limit"})[field] || field;
}
function measurement(p,t){
  const output=t.pass?(p.example?"07:40":"Correct"):t.miss?"No record":"Incorrect";
  return '<span class="outcome '+(t.pass?"good":"bad")+'">'+esc(output)+'</span>';
}
function branches(p,r){
  const tests=r.diagnosis.tests;
  const rows=tests.map(t=>{
    const [field,value]=Object.entries(t.patch)[0];
    return '<div class="branch '+(t.pass?"win":"")+'"><div class="row"><div><b>'+esc(label(t.patch))+
      '</b><code>'+esc(field)+' = '+esc(JSON.stringify(value))+'</code></div>'+measurement(p,t)+'</div></div>';
  }).join("");
  const finding=r.diagnosis.patch?
    (p.example ? (kind(p)==="tool"?
      "The tool received an escaped key. Decoding it recovered the departure. Searching more documents did not.":
      "An archived listing ranked first. Searching one more result recovered the departure. Decoding the key did not."):
      "The passing change affects "+esc(r.diagnosis.explanation)+". Other explanations may remain.") :
    (r.diagnosis.status==="ambiguous"?"Different changes recovered this request. The replay cannot distinguish them.":"The available tests did not separate the alternatives.");
  return '<section class="panel"><div class="section-head"><h2>Controlled replays</h2><span class="small">'+
    tests.length+" of "+p.budget+' probes</span></div><p class="finding">'+finding+
    '</p><div class="control row"><span class="path">'+icon("chart")+'<b>Unchanged request</b></span>'+
    measurement(p,r.control)+'</div><div class="forks">'+rows+'</div></section>';
}
function checks(r){
  const all=Object.entries(r.checks);
  if(!all.length)return '<div class="empty">No candidate qualified for independent checks</div>';
  const n=all.reduce((sum,[,c])=>sum+c.after.n,0),passed=all.reduce((sum,[,c])=>sum+c.after.passed,0);
  const rows=all.map(([group,c])=>{
    const count=s=>s.passed+" / "+s.n;
    console.assert(c.after.n===c.rows.length && c.rows.filter(x=>x.after.pass).length===c.after.passed);
    return '<tr><td>'+esc(labels[group])+'</td><td>'+count(c.before)+'</td><td class="'+(c.after.pass?"good":"bad")+'">'+count(c.after)+'</td></tr>';
  }).join("");
  return '<section class="panel"><div class="section-head"><h2>Independent checks</h2>'+
    badge(passed+" of "+n+" passed",n===passed?"good":"bad")+
    '</div><table class="data"><thead><tr><th scope="col">Request set</th><th scope="col">Before</th><th scope="col">After</th></tr></thead><tbody>'+
    rows+'</tbody></table></section>';
}
function change(p,r){
  if(!r.diagnosis.patch)return '<div class="empty">The active version stays in place</div>';
  const [field,value]=Object.entries(r.diagnosis.patch)[0];
  const before=p.events.find(e=>e.hash===r.context.head);
  const old=before?.config[field];
  return '<section class="panel"><div class="section-head"><h2>Candidate change</h2>'+
    badge("1 edit")+'</div><div class="box"><code>'+esc(field)+'</code><div class="change">'+
    '<code class="minus">− '+esc(JSON.stringify(old))+'</code><code class="plus">+ '+esc(JSON.stringify(value))+'</code>'+
    '</div><div class="idrow"><span class="key">Base release</span>'+id(r.context.release)+'</div>'+
    '<div class="idrow"><span class="key">Candidate</span>'+id(r.candidate)+'</div></div>'+
    '<details><summary>View unified diff</summary><pre>'+esc(r.diff)+'</pre></details></section>';
}
function releaseHistory(p,all=false){
  const rows=p.events.slice().reverse().slice(0,all?undefined:3).map((e,i)=>
    '<li>'+icon(e.kind)+'<div><b>'+esc(events[e.kind])+'</b><code>'+esc(short(e.release))+'</code>'+
    (all?'<small>'+esc(new Date(e.time_ns/1e6).toLocaleString())+'</small><small>Entry '+esc(e.hash)+'</small>':"")+
    '</div>'+(i===0?badge("Active"):"")+'</li>').join("");
  return '<section class="panel"><div class="section-head"><h2>Release history</h2></div>'+
    '<ol class="history">'+rows+'</ol><p class="note">'+(p.release_depth>0?"A verified configuration is serving local requests.":"The baseline is serving local requests.")+'</p></section>';
}
function evidence(p,r){
  const list=(obj)=>Object.entries(obj).map(([k,v])=>'<div class="idrow"><span class="key">'+esc(k)+'</span><code>'+esc(v)+'</code></div>').join("");
  const trials=Object.entries(r.checks).map(([group,c])=>'<details><summary>'+esc(labels[group])+
    ' · '+c.rows.length+'</summary><pre>'+esc(JSON.stringify(c.rows,null,2))+'</pre></details>').join("");
  return '<div class="stack"><section class="panel"><div class="section-head"><h2>Experiment record</h2></div><div class="box">'+
    list({Experiment:r.id,Provider:r.provider,Release:r.context.release,Feedback:r.context.feedback,Dataset:r.context.dataset,
      Objective:r.context.objective,Controller:r.context.runtime,Grant:r.context.grant,Prior:r.context.prior||"None"})+'</div>'+trials+
    '<details><summary>Telemetry receipt</summary><pre>'+esc(JSON.stringify(p.trace,null,2))+'</pre></details>'+
    '<details><summary>Observed spans · '+p.observations.length+'</summary><pre>'+esc(JSON.stringify(p.observations,null,2))+'</pre></details>'+
    '<details><summary>Source observations · '+p.source_observations.length+'</summary><pre>'+esc(JSON.stringify(p.source_observations,null,2))+'</pre></details>'+
    '</section></div>';
}
function render(){
  const p=data[index],r=p.report;
  $("scope").textContent=p.example?"Departure board":p.app;
  $("mode").textContent=offline?"Offline report":p.example?"Local demo":"Local workspace";
  $("bound").textContent=offline?"Saved evidence. Release controls are available in the local workbench.":"Releases affect this local workspace only.";
  $("projects").innerHTML=data.map((a,i)=>'<button data-project="'+i+'" aria-current="'+(i===index)+'"><span class="nav-label">'+
    icon(kind(a))+esc(title(a))+'</span><small>'+state(a)+'</small></button>').join("");
  const tabs=["Review","Evidence","History"].map(t=>'<button data-tab="'+t+'" aria-pressed="'+(tab===t)+'">'+t+'</button>').join("");
  const action=(name,label,style="")=>'<button data-act="'+name+'" class="'+style+'">'+label+'</button>';
  let actions=r?action("download","Save evidence"):"";
  if(!offline){
    if(p.rollback_allowed)actions+=action("rollback","Roll back",p.release_allowed?"":"primary");
    if(p.release_allowed)actions+=action("promote","Release locally","primary");
    else if(p.check_allowed)actions+=action("check",r?"Recheck":"Run checks","primary");
  }
  let content="";
  if(tab==="History")content=releaseHistory(p,true);
  else if(!r)content='<div class="empty">Run the controlled replays to evaluate this incident</div>';
  else if(tab==="Evidence")content=evidence(p,r);
  else content='<div class="review"><div class="stack">'+branches(p,r)+checks(r)+'</div><div class="stack">'+change(p,r)+releaseHistory(p)+'</div></div>';
  $("page").innerHTML='<div class="title"><div><h1>'+esc(p.example?"North Pier departure missing":p.app)+'</h1>'+
    '<div class="small pair">'+esc(title(p))+' · '+esc(p.environment)+' '+badge(state(p),p.kind==="promote"||p.current&&r?.verdict==="verified"?"good":"")+'</div></div>'+
    '<div class="actionrow">'+actions+'</div></div><div class="tabs">'+tabs+'</div>'+content+
    (r?'<div class="small" id="meta">Experiment '+id(r.id)+' · Dataset '+id(r.context.dataset)+' · '+esc(r.provider)+' provider</div>':"");
  for(const b of document.querySelectorAll("button"))b.disabled=busy;
}
async function request(url, payload){
  const headers={"Content-Type":"application/json"};
  if(key)headers.Authorization="Bearer "+key;
  const res=await fetch(url,{method:payload?"POST":"GET",body:payload?JSON.stringify(payload):undefined,headers,cache:"no-store"});
  if(res.status===401){$("auth").hidden=false;throw Error("Enter the token configured by the operator");}
  const result=await res.json();
  if(!res.ok)throw Error(result.error || "Request failed");
  return result;
}
async function load(){
  try{
    data=offline?snapshot:await request("/api/projects");
    $("auth").hidden=true;
    notice("");
    render();
  }catch(e){$("page").textContent="";notice(e.message,true);}
}
async function act(action){
  const p=data[index];
  if(action==="download"){
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([JSON.stringify(p.report,null,2)],{type:"application/json"}));
    a.download="replay-"+short(p.report.id)+".json";
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),10000);
    return;
  }
  if(offline||busy)return;
  const payload=action==="promote"?{experiment:p.report?.id}:action==="rollback"?{head:p.head}:{};
  busy=true;render();notice(action==="check"?"Running isolated replay checks…":"Updating the local pointer…");
  try{
    data[index]=await request("/api/"+encodeURIComponent(p.app)+"/"+action,payload);
    notice(({promote:"Local release updated",rollback:"Previous release restored",check:"Checks complete"})[action]);
  }catch(e){
    try{data=await request("/api/projects");}catch{}
    notice(e.message+" · Review the active version before trying again",true);
  }finally{busy=false;render();}
}
document.addEventListener("click",e=>{
  const button=e.target.closest("button");
  if(!button||busy)return;
  const d=button.dataset;
  if(d.project!==undefined){index=Number(d.project);tab="Review";notice("");render();}
  if(d.tab){tab=d.tab;render();document.querySelector('[data-tab="'+tab+'"]')?.focus({preventScroll:true});}
  if(d.act)act(d.act);
});
$("auth").addEventListener("submit",e=>{e.preventDefault();key=$("token").value;$("token").value="";load();});
load();
