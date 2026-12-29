// All state belongs to this test's fake component root, including pending edits.
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";

const source = ["table", "entry"].map((name) =>
  readFileSync(new URL(`../${name}.js`, import.meta.url), "utf8")
).join("\n");
const {default: render} = await import(
  "data:text/javascript;base64," + Buffer.from(source).toString("base64")
);

function fixture(values = {}) {
  const events = [];
  const root = {getRootNode: () => root, querySelectorAll: () => [], querySelector: () => null};
  const data = {
    title: "Test", token: "hand", seat: 0, limit: 13, revision: 0,
    selected: [], available: ["S2","H10","H2","CA","DK","HA"],
    names: ["You", "<Left>", "Across", "Right"], known: [[],["SJ"],[],[]], ...values
  };
  const show = (next) => render({
    parentElement: {querySelector: () => root}, data: {...data,...next},
    setTriggerValue: (key,value) => events.push([key,value]),
  });
  const click = (id) => root.onclick({target: {closest: () => ({dataset:{id}})}});
  show();
  return {root, events, click, show};
}

test("four fixed suit rows order ranks, escape ownership and ignore missing cards", () => {
  const {root, click, events} = fixture();
  assert.equal((root.innerHTML.match(/class="suit-row"/g) || []).length,4);
  assert.match(root.innerHTML, /2 of Hearts.*10 of Hearts.*A of Hearts.*A of Clubs.*K of Diamonds.*2 of Spades/s);
  assert.match(root.innerHTML,/&lt;Left&gt; · 1 known/);
  assert.doesNotMatch(root.innerHTML,/data-id="SJ"/);
  click("SJ");
  assert.deepEqual(events,[]);
});

test("rapid edits survive delayed echoes and stop at capacity", () => {
  const {root, click, events, show} = fixture({limit:2});
  click("DK");
  click("H2");
  show({revision:1,selected:["DK"]});
  assert.match(root.innerHTML,/2 \/ 2/);
  click("S2");
  assert.equal(events.length,2);
  assert.deepEqual(events[1],["edit",{token:"hand",revision:2,cards:["H2","DK"]}]);
  click("DK");
  assert.deepEqual(events[2][1].cards,["H2"]);
  show({token:"next",revision:0,selected:[]});
  assert.match(root.innerHTML,/0 \/ 2/);
});

test("a server echo preserves picker focus without scrolling or sending a second edit", () => {
  const {root, events, click, show} = fixture();
  const focused = [];
  root.contains = element => element === root.activeElement;
  root.querySelector = selector => {
    assert.match(selector, /button\[data-id="H10"\]/);
    return {focus(options) {
      root.activeElement = {dataset:{id:"H10"}};
      focused.push(options);
    }};
  };
  click("H10");
  show({revision:1,selected:["H10"]});
  show({token:"next"});
  assert.deepEqual(focused,[{preventScroll:true},{preventScroll:true}]);
  assert.equal(events.length,1);
});

test("single choices can be replaced and a locked turned card stays put", () => {
  const single = fixture({limit:1});
  single.click("CA");
  single.click("HA");
  assert.deepEqual(single.events.at(-1)[1].cards,["HA"]);
  const open = fixture({locked:"CA",selected:["CA"]});
  assert.doesNotMatch(open.root.innerHTML,/data-id="CA"/);
  open.click("CA");
  assert.equal(open.events.length,0);
});
