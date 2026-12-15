// Presentation logic and arithmetic only. No network or browser.
import {readFileSync} from 'node:fs';
import {strict as assert} from 'node:assert';
import {runInNewContext} from 'node:vm';

const js=readFileSync(new URL('../repair_loop/static/app.js',import.meta.url),'utf8');
const html=readFileSync(process.argv[2],'utf8');
const payload=html.split('const snapshot=')[1].split(';\n')[0];
const data=JSON.parse(payload);
assert.equal(data.length,2);
assert(!html.includes('<script src='));
assert(!html.includes('href="/style'));
assert.equal((html.match(/data:font\/woff2;base64/g)||[]).length,4);
assert(html.includes('SIL OPEN FONT LICENSE'));
const unit=js.slice(0,js.indexOf('function render()'))+
  '\n;({state,branches,checks,change,releaseHistory,evidence,esc})';
const helpers=runInNewContext(unit,{snapshot:data,console:{assert}});
for (const p of data){
  const r=p.report;
  assert.equal(helpers.state(p),'Verified');
  assert(!p.release_allowed);
  const text=helpers.branches(p,r);
  assert(text.includes('07:40'));
  assert(text.includes('No record'));
  assert(text.includes('Decode the record key'));
  assert(text.includes('Search 2 results'));
  assert(helpers.checks(r).includes('6 of 6 passed'));
  assert(helpers.change(p,r).includes(r.candidate.slice(0,10)));
  assert(helpers.evidence(p,r).includes(r.context.dataset));
  assert(helpers.releaseHistory(p).includes('Baseline recorded'));
}
assert.equal(helpers.esc('<x>'),'&lt;x&gt;');
console.log('Report content, inline dependencies, contrast rows, counts, diffs and timeline passed');
