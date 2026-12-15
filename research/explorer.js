"use strict";
const $ = id => document.getElementById(id);
const {panel,hash,bank} = JSON.parse($("data").textContent);
const policies = {
  repair:"Weighted + probes", agent:"Full-trace agent", langfuse:"Native sweep",
  script:"Scripted fixes", gepa:"GEPA-style", "nearest-probe":"Nearest + probes",
  direct:"Direct choice", cold:"Probes alone", nearest:"Nearest only",
  "bank-only":"Weighted only", "no-cache":"Without reuse", "direct-sweep":"Direct sweep"
};
const methods = budget => Object.keys(policies).filter(m => budget === "6" || !["no-cache","direct-sweep"].includes(m));
const entries = Object.entries(panel);
const esc = value => String(value).replace(/[&<>"']/g, ch =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[ch]);
const number = new Intl.NumberFormat("en-US");
const cost = run => run.q + run.r + run.t;
const earns = (run,limit) => run.ok && cost(run) <= limit;
const selectCases = (family, split) => entries.filter(([, c]) =>
  (family === "all" || c.family === family) && (split === "all" || c.split === split));
const option = (value, name) => `<option value="${esc(value)}">${esc(name)}</option>`;
const fill = (id, options) => {
  const field = $(id), previous = field.value;
  field.innerHTML = options.map(([key,name]) => option(key,name)).join("");
  field.disabled = !options.length;
  field.value = options.some(([k]) => k===previous) ? previous : (options[0]?.[0] || "");
};
function tally(cases, budget, method, limit){
  let durable=0, exhausted=0, work=0, failedWork=0;
  for(const [,c] of cases){
    const run = c.runs[budget][method];
    const spent = Math.min(limit,cost(run));
    work += spent;
    if(cost(run)>limit) exhausted++;
    if(earns(run,limit)) durable++;
    else failedWork += spent;
  }
  return {n:cases.length,durable,exhausted,failed:cases.length-durable-exhausted,work,failedWork};
}
function characteristics(cases,budget,method){
  const runs = cases.map(([,c]) => c.runs[budget][method]);
  const times = runs.map(r => r.ns).sort((a,b) => a-b);
  const n = times.length;
  const median = n ? (times[Math.floor((n-1)/2)] + times[Math.floor(n/2)]) / 2e6 : null;
  return {
    claims: runs.filter(r => r.claim).length,
    unsupported: runs.filter(r => r.unsupported).length,
    contradicted: runs.filter(r => r.contradicted).length,
    regressions: runs.filter(r => r.regressed > 0).length,
    reviews: runs.filter(r => r.patch).length,
    median
  };
}
function claimRows(cases,budget,shown){
  if(!cases.length) return '<tr><td colspan="7">No matching cases.</td></tr>';
  return shown.map(m=>{
    const x=characteristics(cases,budget,m);
    const cells=[x.claims,x.unsupported,x.contradicted,x.regressions,x.reviews,x.median.toFixed(2)];
    return '<tr><th scope="row">'+policies[m]+'</th>'+cells.map(n=>'<td>'+n+'</td>').join("")+'</tr>';
  }).join("");
}
function pair(cases,budget,other,limit){
  const groups = {win:[],loss:[],both:[],neither:[]};
  for(const [id,c] of cases){
    const a = earns(c.runs[budget].repair,limit);
    const b = earns(c.runs[budget][other],limit);
    groups[a ? (b ? "both" : "win") : (b ? "loss" : "neither")].push(id);
  }
  return groups;
}
function methodRow(method,stats){
  const {n,durable,exhausted,failed,work} = stats;
  const part = x => n ? (100 * x / n).toFixed(4) : 0;
  return `<tr class="${method === "repair" ? "active" : ""}">
    <th scope="row">${policies[method]}</th>
    <td><div class="rate">
      <div class="rail" aria-hidden="true"><i style="width:${part(durable)}%"></i><em style="width:${part(exhausted)}%"></em></div>
      <b>${durable} / ${n}</b>
    </div></td><td>${failed}</td><td>${exhausted}</td><td>${number.format(work)}</td>
    <td>${durable ? (work / durable).toFixed(2) : "—"}</td></tr>`;
}
function describe(run,limit){
  if(cost(run)>limit) return '<span class="limit">Limit reached</span>';
  if(run.ok) return '<span class="win">Durable repair</span>';
  if(!run.patch) return 'Abstained';
  if(run.regressed) return 'Protected check failed';
  if(run.verified) return 'Follow-up failed';
  return 'Verification failed';
}
function caseRow(method,c,budget,limit){
  const r = c.runs[budget][method];
  const patch = r.patch ? Object.entries(r.patch).map(([field,v]) => esc(field+" = "+JSON.stringify(v))).join(", ") : "No submission";
  return `<tr><th scope="row">${policies[method]}</th>
    <td><code>${patch}</code></td><td>${r.probes}</td>
    <td>${r.q} + ${r.r} + ${r.t} = ${cost(r)}</td><td>${describe(r,limit)}</td></tr>`;
}
function detail(){
  const id = $("incident").value, c = panel[id];
  if(!c){
    $("example").innerHTML = '<p class="sub">No cases match these filters. Choose another outcome or test set.</p>';
    return;
  }
  const budget = $("budget").value, limit = Number($("limit").value);
  const players = ["repair",$("opponent").value];
  const runs = players.map(m => caseRow(m,c,budget,limit)).join("");
  $("example").innerHTML = `<h3>${esc(c.query)}</h3><p class="sub">${esc(id)} · ${esc(c.family)} · Injected pattern <code>${esc(c.fault)}</code></p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Two original trials and limited outcomes"><table><thead><tr>
      <th scope="col">Policy</th><th scope="col">Recorded edit</th><th scope="col">Probes</th>
      <th scope="col">Full work</th><th scope="col">At ${limit} units</th>
    </tr></thead><tbody>${runs}</tbody></table></div>
    <p class="note">Full work adds requests, rankings and page lookups. Edits and probe counts show the original runs, even when the selected limit would have cut a run short.</p>`;
}
function compare(){
  const cases = selectCases($("family").value,$("split").value);
  const budget = $("budget").value, other = $("opponent").value;
  const groups = pair(cases,budget,other,Number($("limit").value));
  const names = ["Only weighted + probes","Only "+policies[other],"Both succeed","Neither succeeds"];
  $("pairs").innerHTML = Object.values(groups).map((ids,i) => `<p><b>${ids.length}</b> ${names[i]}</p>`).join("");
  const outcome = $("outcome").value;
  const ids = outcome === "all" ? cases.map(([id]) => id) : groups[outcome];
  fill("incident",ids.map(id => [id,id+" · "+panel[id].query]));
  detail();
}
function render(){
  const family = $("family").value, split = $("split").value;
  const cases = selectCases(family,split);
  const budget = $("budget").value, limit = Number($("limit").value);
  const shown = methods(budget);
  $("value").textContent = String(limit);
  $("scope").textContent = `${cases.length} cases · ${budget} visible trials · ${limit} units per case`;
  const rows = shown.map(method => [method,tally(cases,budget,method,limit)]);
  $("policies").innerHTML = cases.length ? rows.map(([m,s]) => methodRow(m,s)).join("") :
    '<tr><td colspan="6">No cases in this test set have this failure type.</td></tr>';
  $("characteristics").innerHTML = claimRows(cases,budget,shown);
  const primary = rows[0][1];
  $("interpretation").textContent = cases.length ?
    `Weighted + probes spent ${number.format(primary.failedWork)} of ${number.format(primary.work)} units on cases without a durable repair. Work includes all attempts and independent checks. The shared development bank cost another ${number.format(bank)} units.` :
    "Change the failure type or test set to include at least one case.";
  fill("opponent",shown.slice(1).map(m => [m,policies[m]]));
  compare();
}
for(const id of ["family","split","budget"]) $(id).addEventListener("change",render);
$("limit").addEventListener("input",render);
$("opponent").addEventListener("change",compare);
$("outcome").addEventListener("change",compare);
$("incident").addEventListener("change",detail);
$("reset").addEventListener("click",() => {
  for(const id of ["family","split","outcome"]) $(id).value="all";
  $("budget").value="6";
  $("limit").value=$("limit").max;
  $("opponent").value="agent";
  $("incident").value="";
  render();
});
$("fingerprint").textContent=hash;
render();
