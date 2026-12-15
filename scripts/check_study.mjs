// Execute only the tracked presentation logic against the exported study and local CSVs.
import { strict as assert } from "node:assert";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const local = path => readFileSync(new URL("../" + path, import.meta.url), "utf8");
const html = readFileSync(process.argv[2], "utf8");
const source = local("research/explorer.js");
assert(html.includes("<script>" + source + "</script>"));
assert(!html.includes("script src=") && !html.includes("link rel="));
assert.equal((html.match(/data:font\/woff2;base64/g) || []).length, 4);
assert(html.includes("SIL OPEN FONT LICENSE"));
const elements = new Map([...html.matchAll(/ id="([\w-]+)"/g)].map(m => [m[1], {
  value: "", addEventListener(name, onEvent) {this[name] = onEvent;}
}]));
const el = id => {
  assert(elements.has(id), "Unbound element " + id);
  return elements.get(id);
};
el("data").textContent = html.split('<script id="data" type="application/json">')[1].split("</script>")[0];
el("family").value = el("split").value = el("outcome").value = "all";
el("budget").value = "6";
el("limit").max = el("limit").value = "74";
const result = runInNewContext(source + "\n;({selectCases, tally, pair, methods, esc, characteristics})", {
  document: {getElementById:el}
});
assert.equal(el("fingerprint").textContent, JSON.parse(local("evidence/analysis/summary.json")).trial_hash);
assert(el("policies").innerHTML.includes("128 / 156"));
assert(el("example").innerHTML.includes("Recorded edit"));
assert.equal(result.esc("<tag>"), "&lt;tag&gt;");

function table(path) {
  // These generated tables have only numeric columns and unquoted, single-word IDs.
  const [head,...lines] = local(path).trim().split("\n");
  const names = head.split(",");
  return lines.map(line => {
    const values = line.split(",");
    assert.equal(values.length,names.length);
    return Object.fromEntries(names.map((name,i) => [name, values[i]]));
  });
}
const counts = table("evidence/analysis/work-limits.csv");
const keys = new Set();
for (const r of counts) {
  keys.add([r.budget,r.group,r.method,r.limit].join("/"));
  const data = result.selectCases(r.group,"all");
  const x = result.tally(data,r.budget,r.method,+r.limit);
  assert.deepEqual([x.n,x.durable,x.exhausted,x.failed,x.work,x.failedWork],
    [+r.n,+r.durable,+r.exhausted,+r.completed_without_repair,+r.work,+r.failed_work]);
  if (x.durable) assert(Math.abs(x.work/x.durable-Number(r.work_per_durable))<0.000001);
  else assert.equal(r.work_per_durable,"");
}
assert.equal(keys.size,6600);
assert.equal(counts.length,keys.size);
for (const g of table("evidence/analysis/groups.csv")) {

  const records = result.selectCases(g.dimension==="family"?g.group:"all",g.dimension==="split"?g.group:"all")
    .filter(([,c]) => g.dimension!=="app" || c.app===g.group);
  const c = result.characteristics(records,g.budget,g.method);
  assert.deepEqual([c.claims,c.unsupported,c.contradicted,c.regressions,c.reviews],
    [+g.claims,+g.unsupported,+g.contradicted,+g.regressed_incidents,+g.review_candidates]);
  assert(Math.abs(c.median-Number(g.median_ms))<0.000001);
  const total = result.tally(records,g.budget,g.method,74);
  assert.deepEqual([total.n,total.durable,total.work,total.failedWork,total.exhausted],
    [+g.n,+g.durable,+g.work,+g.failed_work,0]);
}
for (const p of table("evidence/analysis/paired.csv")) {
  const cases = result.selectCases(p.dimension==="family"?p.group:"all",p.dimension==="split"?p.group:"all");
  const both = result.pair(cases,p.budget,p.method,74);
  assert.equal(both.win.length,+p.wins);
  assert.equal(both.loss.length,+p.losses);
  assert.equal(Object.values(both).flat().length,+p.n);
}
function choose(id,value) {
  el(id).value = value;
  el(id)[id==="limit"?"input":"change"]();
  assert(!el("policies").innerHTML.includes("NaN"));
}
choose("limit","54");
assert(el("policies").innerHTML.includes("34 / 156"));
choose("limit","57");
assert(el("policies").innerHTML.includes("104 / 156"));
choose("limit","0");
assert(el("example").innerHTML.includes("Limit reached"));
choose("limit","74");
choose("outcome","loss");
assert.equal(el("incident").innerHTML.match(/<option /g).length,4);
choose("outcome","win");
assert(el("incident").disabled);
choose("family","mixed");
choose("split","transfer");
assert(el("policies").innerHTML.includes("No cases"));
choose("opponent","no-cache");
choose("budget","2");
assert.equal(el("opponent").value,"agent");
assert.equal(result.methods("2").length,10);
el("reset").click();
assert(!el("incident").disabled && el("policies").innerHTML.includes("128 / 156"));
console.log("Verified 6,600 work limits, all group totals and medians, attribution, regressions, reviews, paired wins, filters and reset.");
