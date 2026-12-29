import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

test("search, estimates, selection detail and download follow stage and generator", async () => {
  const page = readFileSync(new URL("../experiments/mechanism/dashboard.html", import.meta.url), "utf8");
  const script = page.split("<script>")[1].split("</script>")[0];
  const gain = {mean: -1, low: -2, lower95: -1.8, high: 0.1, n: 12, negative: 0.4};
  const section = {strong: {views: 42, clusters: 12, changes: {mean: .3}, gain,
    work_paired: {mean: [0,0,0,90]}, matched_5: {gain}, matched_10: {gain},
    ess: {mean: [120,100]}, forecast: {log: gain}, largest_loss: -6}};
  const data = {
    summary: {source: {}, stages: {later: section, first: section, void: {}}},
    rows: ["later","first"].map((stage,i)=>({generator:"strong",id:"choice"+i,stages:[stage],
      choices:[{arm:"A",rep:0,name:"Pass"}],history:["Vraag"],alternatives:[{name:"Pass",reviews:[1,3]}],
      contract:"<game>",outcome:{gain:-1},seat:3,groups:3,played:0})),
  };
  const elements = {gen: {value:"strong"}, subset:{value:"all"}};
  const document = {
    getElementById: id => (elements[id] ??= {value:"",setAttribute(){},scrollIntoView(){}}),
    createElement: () => ({ click() {} }),
  };
  let file;
  const URLMock={createObjectURL(blob){file=blob;}};
  runInNewContext(script.replace("__DATA__",JSON.stringify(data)),{document,URL:URLMock,Blob,setTimeout(){}});
  assert.match(elements.cases.innerHTML,/&lt;game&gt;/);
  assert.match(elements.effects.innerHTML,/class="plot"/);
  elements.numbers.onclick();
  assert.doesNotMatch(elements.effects.innerHTML,/class="plot"/);
  elements.cases.onclick({target:{closest:()=>({dataset:{index:0}})}});
  assert.match(elements.detail.innerHTML,/2\.000/);
  elements.play.onclick();
  elements.save.onclick();
  assert.deepEqual(JSON.parse(await file.text()).map(r=>r.id),["choice1"]);
  elements.query.value="missing";
  elements.query.oninput();
  elements.save.onclick();
  assert.deepEqual(JSON.parse(await file.text()),[]);
  elements.stage.value="void";
  elements.stage.onchange();
  assert.match(elements.headline.innerHTML,/No eligible/);
});
