// Feed complete immutable snapshots. No replay operation should contact Python.
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";

const source = ["table", "review"]
  .map((name) => readFileSync(new URL(`../${name}.js`, import.meta.url), "utf8"))
  .join("\n");
const { default: render } = await import(
  "data:text/javascript;base64," + Buffer.from(source).toString("base64")
);

function fixture(values = {}) {
  const bid = { kind: "bid", label: "Bid 1", seat: 0, action: "Miserie", context: "Opening auction" };
  const result = (value, positive) => ({
    actual: value,
    best: "Miserie",
    preferred: value,
    gap: 0,
    options: [{ name: "Miserie", ev: value, positive, samples: 30 }],
  });
  const data = {
    key: "test",
    revision: 0,
    names: ["You", "Left", "<script>", "Right"],
    dealer: 0,
    turned: "H5",
    exchange: ["S3", 1],
    exposed: [],
    available: true,
    scores: [21, -7, -7, -7],
    side: [0],
    contract: "Miserie",
    trump: null,
    hands: [["S3", "D7"], ["H5", "C2"], ["HA"], ["C6"]],
    events: [
      { ...bid, analysis: result(-5, 0.25), fixed: result(12, 0.81) },
      { kind: "bid", label: "Bid 2", seat: 1, action: "Pass" },
      { kind: "exchange", label: "Exchange", seat: 1, action: "Swap" },
      { kind: "card", label: "Trick 1", seat: 1, action: "C2", won: [0, 0, 0, 0] },
      { kind: "card", label: "Trick 1", seat: 0, action: "S3", context: "Discard", won: [0, 0, 0, 0] },
      { kind: "end", label: "Result", seat: null, action: "Miserie", won: [0, 0, 0, 0] },
    ],
    ...values,
  };
  const root = {};
  const paint = () => render({ parentElement: { querySelector: () => root }, data });
  paint();
  return {
    root,
    data,
    paint,
    click: (dataset) => root.onclick({ target: { closest: () => ({ dataset }) } }),
    key: (key) => root.onkeydown({ key, preventDefault() {} }),
    hand: () => root.innerHTML.split('class="holding"')[1].split("</div>")[0],
  };
}

test("replay swaps only after bidding, jumps to recorded actions and preserves selected move", () => {
  const { root, click, key, hand, paint } = fixture();
  assert.match(hand(), /5 of Hearts/);
  assert.doesNotMatch(hand(), /3 of Spades/);
  assert.doesNotMatch(root.innerHTML, /<script>|class="others"/);
  key("ArrowRight");
  assert.match(root.innerHTML, /Bid 2 · Left/);
  click({ to: 4 });
  assert.match(hand(), /3 of Spades/);
  assert.doesNotMatch(hand(), /5 of Hearts/);
  assert.match(root.innerHTML, /No estimate saved/);
  paint();
  assert.equal(root.view.i, 4);
  key("End");
  assert.match(root.innerHTML, /Final settlement/);
  assert.match(root.innerHTML, /\+21 points/);
  key("ArrowRight");
  assert.equal(root.view.i, 5);
  key("Home");
  assert.equal(root.view.i, 0);
});

test("personal and actual estimates are distinct and never filled in from one another", () => {
  const { root, click, data, paint } = fixture();
  assert.match(root.innerHTML, /-5\.00 pts/);
  assert.match(root.innerHTML, /25\.0%/);
  click({ mode: "fixed" });
  assert.match(root.innerHTML, /class="others"/);
  assert.match(root.innerHTML, /\+12\.00 pts/);
  assert.match(root.innerHTML, /81\.0%/);
  assert.doesNotMatch(root.innerHTML, /25\.0%/);
  delete data.events[0].fixed;
  paint();
  assert.match(root.innerHTML, /No estimate saved/);
  assert.doesNotMatch(root.innerHTML, /25\.0%/);
  data.revision++;
  data.focus = "Trick 1";
  paint();
  assert.equal(root.view.i, 4);
  assert.equal(root.view.fixed, false);
});

test("incomplete historical deals cannot reveal unknown cards", () => {
  const { root } = fixture({ available: false });
  assert.match(root.innerHTML, /Actual deal unavailable/);
  assert.match(root.innerHTML, /data-mode="fixed"[^>]+disabled/);
  assert.doesNotMatch(root.innerHTML, /class="others"/);
});

test("opponents show their own estimates and cards but never drive the personal forecast graph", () => {
  const { root, click, data, paint, hand } = fixture();
  const result = {
    actual: -3,
    best: "Pass",
    preferred: -3,
    gap: 0,
    options: [{ name: "Pass", ev: -3, positive: 0.17 }],
  };
  Object.assign(data.events[1], { context: "Bidding", analysis: result });
  paint();
  click({ to: 1 });
  assert.match(root.innerHTML, /Points and win chances below are for <b>Left/);
  assert.match(root.innerHTML, /17\.0%/);
  assert.match(hand(), /3 of Spades/);
  assert.doesNotMatch(hand(), /5 of Hearts/);
  const graph = root.innerHTML.split('class="graph"')[1].split("</section>")[0];
  assert.doesNotMatch(graph, /17\.0%|data-to="1"/);
  assert.match(graph, /25\.0%/);
});

test("an unchanged background poll leaves the existing replay DOM in place", () => {
  const { root, paint, data } = fixture();
  root.firstElementChild = {};
  const initial = root.onclick;
  paint();
  assert.equal(root.onclick, initial);
  data.events[0].analysis.actual = 2;
  paint();
  assert.notEqual(root.onclick, initial);
  assert.match(root.innerHTML, /\+2\.00 pts/);
});
