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

test("every complete study export preserves the original two streams", {
  skip: !process.env.WIEZEN_DECISIONS_HTML,
}, async () => {
  const page=readFileSync(process.env.WIEZEN_DECISIONS_HTML,"utf8");
  const script=page.split("<script>")[1].split("</script>")[0];
  const raw=JSON.parse(script.split("const data=")[1].split(";\nconst $=")[0]);
  assert.equal(raw.summary.inputs.length,4);
  const elements={gen:{value:"strong"},subset:{value:"all"}};
  const document={
    getElementById: id => (elements[id] ??= {value:"",setAttribute(){},scrollIntoView(){}}),
    createElement:()=>({click(){}}),
  };
  let file;
  runInNewContext(script,{document,URL:{createObjectURL(blob){file=blob;}},Blob,setTimeout(){}});
  const all=new Set();
  for(const g of ["strong","shallow","public"]){
    for(const stage of ["later","alone","first","void"]){
      elements.gen.value=g;
      elements.stage.value=stage;
      elements.stage.onchange();
      elements.save.onclick();
      const shown=JSON.parse(await file.text());
      const expected=raw.summary.stages[stage][g];
      assert.equal(shown.length,expected?.views??0);
      if(!shown.length)continue;
      elements.cases.onclick({target:{closest:()=>({dataset:{index:0}})}});
      assert.ok(elements.detail.innerHTML.includes(shown[0].id));
      for(const row of shown){
        assert.ok(row.stages.includes(stage)&&row.generator===g);
        assert.equal(row.choices.length,4);
        assert.equal(new Set(row.choices.map(c=>c.arm+c.rep)).size,4);
        assert.ok(!("token" in row || "facts" in row || "context" in row));
        for(const a of row.alternatives){
          assert.equal(a.reviews.length,2);
          assert.ok(a.reviews.every(Number.isFinite));
        }
        assert.deepEqual(row,raw.rows.find(x=>x.id===row.id));
        all.add(row.id);
      }
    }
  }
  assert.equal(all.size,raw.rows.length);
});
