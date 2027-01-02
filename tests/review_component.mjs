// Feed complete immutable snapshots. Navigation stays local. Only explicit requests contact Python.
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";

const source = ["table", "review"]
  .map((name) => readFileSync(new URL(`../${name}.js`, import.meta.url), "utf8"))
  .join("\n");
const { default: render } = await import(
  "data:text/javascript;base64," + Buffer.from(source).toString("base64")
);

// Node and browsers can persist sessionStorage across renders and test cases.
let nextDeal = 0;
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
    key: `test-${++nextDeal}`,
    revision: 0,
    names: ["You", "Left", "<script>", "Right"],
    dealer: 0,
    turned: "H5",
    exchange: ["S3", 1],
    bidding_hands: [["H5", "D7"], ["S3", "C2"], ["HA"], ["C6"]],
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
  const requests = [];
  const paint = () => render({ parentElement: { querySelector: () => root }, data,
    setTriggerValue: (key, value) => requests.push([key, value]) });
  paint();
  return {
    root, requests,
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

test("the projection alone supplies exchanged auction hands in both views and retries", () => {
  const {root, data, paint, click, hand, requests} = fixture();
  data.events[0].analysis.options.push({name:"Pass",ev:0});
  data.bidding_hands = [["H5", "D7"], ["S3", "C2"], ["D8"], ["C6"]];
  data.hands[0] = ["S3","H9"];
  paint();
  assert.match(hand(), /7 of Diamonds/);
  assert.doesNotMatch(hand(), /9 of Hearts|3 of Spades/);
  click({mode:"fixed"});
  assert.match(root.innerHTML, /class="others".*8 of Diamonds/s);
  assert.doesNotMatch(root.innerHTML, /A of Hearts|9 of Hearts/);
  click({mode:"personal"});
  click({try:0});
  assert.match(hand(), /7 of Diamonds/);
  assert.doesNotMatch(root.innerHTML, /8 of Diamonds|9 of Hearts|3 of Spades/);
  click({exit:""});
  click({to:4});
  assert.match(hand(), /9 of Hearts/);
  assert.deepEqual(requests, []);
});

test("unavailable original hands hide only the auction holding and bid retry", () => {
  const {root, data, click, paint, hand, requests} = fixture({read_only:true, bidding_hands:null});
  data.events[0].analysis.options.push({name:"Pass",ev:0});
  paint();
  assert.match(root.innerHTML,/Original hand unavailable/);
  assert.match(root.innerHTML,/-5.00 pts expected/);
  assert.doesNotMatch(root.innerHTML,/class="holding"|class="others"|data-try/);
  click({mode:"fixed"});
  assert.match(root.innerHTML,/\+12.00 pts expected/);
  assert.doesNotMatch(root.innerHTML,/class="holding"|class="others"/);
  click({mode:"personal"});
  data.bidding_hands = [["H5","D7"],[],[],[]];
  data.available = false;
  paint();
  assert.match(hand(),/5 of Hearts/);
  assert.match(root.innerHTML,/data-try="0"/);
  click({to:4});
  assert.match(hand(),/3 of Spades/);
  assert.deepEqual(requests, []);
});

test("sparse exchanged auctions show only known bidders even with all post-swap hands saved", () => {
  const {root, click, hand, requests} = fixture({
    bidding_hands:[[], ["S3", "C2"], [], []],
  });
  assert.match(root.innerHTML, /You · Original hand unavailable/);
  assert.doesNotMatch(root.innerHTML, /class="holding"|class="others"/);
  click({mode:"fixed"});
  assert.match(root.innerHTML, /class="others"><b>Left.*2 of Clubs.*3 of Spades/s);
  assert.match(root.innerHTML, /Right · Original hand unavailable/);
  assert.doesNotMatch(root.innerHTML, /A of Hearts|6 of Clubs|7 of Diamonds/);
  click({to:4});
  assert.match(hand(), /7 of Diamonds/);
  assert.doesNotMatch(root.innerHTML,/Original hand unavailable/);
  assert.deepEqual(requests, []);
});

test("a missing turned card stays unknown and does not prevent replay", () => {
  const { root, click } = fixture({ turned: null, exchange: null });
  assert.match(root.innerHTML, /Turned card not recorded/);
  assert.match(root.innerHTML, /Default trump <b>Unknown/);
  click({ to: 4 });
  assert.match(root.innerHTML, /No trump/);
  assert.doesNotMatch(root.innerHTML, /undefined/);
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
  data.events[4].coaching = "Revisit";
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
  assert.match(root.innerHTML, /Estimates for <b>Left/);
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

test("off-screen progress updates navigation without replacing the current replay", () => {
  const {root, data} = fixture();
  root.firstElementChild = {};
  const writes = [];
  Object.defineProperty(root, "innerHTML", {set: html => writes.push(html)});
  const update = structuredClone(data);
  Object.assign(update.events[1], {
    context: "Bidding",
    position: {state:"running", done:1, total:2, seconds:5},
  });
  render({parentElement:{querySelector:()=>root}, data:update});
  assert.equal(writes.length, 0);
  root.onkeydown({key:"ArrowRight", preventDefault() {}});
  assert.equal(writes.length, 1);
  assert.match(writes[0], /Running · 1\/2 views · 5s/);
});

test("rounds jump to the first move and each action keeps its exact index", () => {
  const events = [
    { kind: "declare", label: "Declaration", seat: 1, action: "Troel" },
    ...Array.from({ length: 6 }, (_, i) => ({
      kind: "bid",
      label: "Bid " + (i + 1),
      seat: i % 4,
      action: i === 2 ? "Solo H" : "Pass",
      round: i < 2 ? "Bidding 1" : "Bidding 2",
    })),
    ...Array.from({ length: 8 }, (_, i) => ({
      kind: "card",
      label: "Trick " + (1 + Math.floor(i / 4)),
      seat: (i + 2) % 4,
      action: "H" + (i + 2),
      won: [0, 0, 0, 0],
    })),
    { kind: "end", label: "Result", seat: null, action: "Solo", won: [0, 0, 0, 0] },
  ];
  const { root, click } = fixture({ events, contract: "Solo", trump: "H", exchange: null });
  const rows = [...root.innerHTML.matchAll(/<button class="jump" data-to="(\d+)"[^>]*>([^<]+)<\/button>/g)];
  assert.deepEqual(
    rows.map(([, i, label]) => [Number(i), label]),
    [
      [0, "Declaration"],
      [1, "Bidding 1"],
      [3, "Bidding 2"],
      [7, "Trick 1"],
      [11, "Trick 2"],
      [15, "Result"],
    ],
  );
  assert.doesNotMatch(root.innerHTML, /data-team="defense"/);
  click({ to: rows[4][1] });
  assert.equal(root.view.i, 11);
  assert.match(root.innerHTML, /class="round selected"[^>]+aria-label="Trick 2"/);
  assert.match(root.innerHTML, /class="played p2".*6 of Hearts/);
  assert.match(root.innerHTML, /data-team="defense"/);
  click({ to: "13" });
  assert.match(root.innerHTML, /class="played p0".*8 of Hearts/);
  assert.match(root.innerHTML, /data-to="13"[^>]+aria-current="step"/);
  click({ to: rows[2][1] });
  assert.equal(root.view.i, 3);
});

test("unjoined decision does not merge into a partial bidding round", () => {
  const { root } = fixture({
    events: [
      { kind: "bid", seat: 0, action: "Vraag", label: "Bid 1" },
      { kind: "bid", seat: 0, action: "Vraag alleen", label: "Unjoined Vraag" },
      { kind: "end", label: "Result", seat: null, action: "Vraag alleen", won: [0, 0, 0, 0] },
    ],
  });
  assert.match(root.innerHTML, /class="jump" data-to="1"[^>]+>Unjoined Vraag/);
});

test("one row and one sample count per explicit private group, including a played alias", () => {
  const { root, data, click, paint } = fixture();
  data.hands[0] = ["S2", "S3", "S4", "S5"];
  const option = (name, representative) => ({
    name, representative, samples: 123, ev: 1, positive: 0.6, standard_error: 0.25,
  });
  const result = {
    actual: 1, best: "S3", preferred: 1, gap: 0,
    options: [option("S2", "S2"), option("S3", "S2"), option("S4", "S4"), option("S5")],
  };
  Object.assign(data.events[4], { analysis: result, coaching:"Equivalent top choice" });
  paint();
  click({ to: 4 });
  const html = root.innerHTML;
  assert.match(html, /Equivalent top choice/);
  assert.match(html, /no live rank between them.*completed tricks/);
  assert.match(html, /Option \(3\)/);
  assert.match(html, /class="card best"[^>]+2 of Spades/);
  assert.match(html, /class="card current"[^>]+3 of Spades/);
  assert.doesNotMatch(html, /class="card best"[^>]+[45] of Spades/);
  const rows = html.split("<tbody>")[1].split("</tbody>")[0];
  assert.equal((rows.match(/<tr/g) || []).length, 3);
  assert.equal((rows.match(/123/g) || []).length, 3);
  assert.match(rows, /2 of Spades.*3 of Spades/s);
  assert.match(rows, /0\.25/);
  assert.doesNotMatch(html, /0\.00 pts difference|Revisit !/);
  assert.equal(result.options.length, 4);
  click({ mode: "fixed" });
  assert.doesNotMatch(root.innerHTML, /Equivalent top choice|class="card best"/);
});

test("screened bids keep initial comparison distinct from rechecked and conditional estimates", () => {
  const { root, data, paint } = fixture();
  Object.assign(data.events[0].analysis, {
    best: "Vraag", actual: -5, preferred: -2, initial: true, gap: 3, flag: true,
    repeat: { best: "Vraag", gap: 1.5 },
    options: [
      { name: "Vraag", ev: 7, initial: -2, positive: 0.62, stands: 0.51, success: 0.77,
        standing_points: 9, samples: 100, standard_error: 1.1, confirmed: true },
      { name: "Miserie", ev: -5, initial: -5, positive: 0.25, samples: 1, confirmed: false },
    ],
  });
  paint();
  const aside = root.innerHTML.split("<aside")[1].split("</aside>")[0];
  assert.match(aside, /Initial comparison/);
  assert.match(aside, /-2\.00 pts/);
  assert.match(aside, /Rechecked/);
  assert.match(aside, /Initial only/);
  assert.match(aside, /51\.0%.*77\.0%.*\+9\.00/s);
  assert.match(aside, /Independent recheck/);
  assert.doesNotMatch(aside, /NaN|undefined/);
});

test("a played bid outside the shortlist can have fresh comparisons", () => {
  const { root, data, paint } = fixture();
  const bid = data.events[0];
  bid.action = "Vraag";
  const pair = { paired: true, paired_samples: 3, paired_se: 0.1, paired_stage: "confirm" };
  bid.analysis = {
    ...pair, best: "Redeal", actual: -1, preferred: 0, gap: 1, unresolved: true,
    options: [
      { name: "Redeal", ev: 0, samples: 0, exact: true },
      { name: "Vraag", ev: -1, samples: 3, confirmed: false, initial: null, initial_samples: 11,
        confirmation_samples: 3, evaluated_samples: 14, ...pair, paired_gap: 1 },
    ],
  };
  paint();
  const aside = root.innerHTML.split("<aside")[1].split("</aside>")[0];
  assert.match(aside, /Chosen · Rechecked for comparison/);
  assert.match(aside, /3 shared recheck deals/);
  assert.match(aside, /11 initial draws · 3 recheck draws/);
  assert.doesNotMatch(aside, /Initial only|NaN|undefined|<td>14<\/td>/);
});

test("a new estimate preserves both scroll regions even when detached nodes reset", () => {
  const { root, data, paint } = fixture();
  let options = { scrollTop: 34, scrollLeft: 21 };
  let list = { scrollTop: 110, clientHeight: 140 };
  const active = { closest: () => list, offsetTop: 80, offsetHeight: 30 };
  root.querySelector = (s) => ({ ".options": options, ".moveset": list, ".moveset [aria-current]": active })[s];
  Object.defineProperty(root, "innerHTML", {
    set() {
      options.scrollTop = options.scrollLeft = list.scrollTop = 0;
      options = {};
      list = {};
    },
  });
  data.events[0].analysis.actual++;
  paint();
  assert.equal(list.scrollTop, 110);
  assert.deepEqual(options, { scrollTop: 34, scrollLeft: 21 });
});

test("replay shortcuts leave keyboard scrolling in the options table alone", () => {
  const { root } = fixture();
  root.onkeydown({ key: "End", target: { closest: () => true }, preventDefault: assert.fail });
  assert.equal(root.view.i, 0);
});

test("declarer targets appear after the auction and stay visible at settlement", () => {
  const { root, click, key } = fixture({ target: 0 });
  assert.doesNotMatch(root.innerHTML, /Declarer goal/);
  click({ to: 4 });
  assert.match(root.innerHTML, /Declarer goal .*No tricks/);
  key("End");
  assert.match(root.innerHTML, /Declarer goal .*No tricks/);
});

test("adaptive replay keeps standalone values, shared comparisons and challengers distinct", () => {
  const { root, data, paint } = fixture();
  const r = data.events[0].analysis;
  const pair = { paired: true, paired_samples: 12, paired_se: 0.18 };
  Object.assign(r, pair, {
    best: "Vraag", actual: -3, preferred: 6, gap: 1.25, flag: true,
    options: [
      { name: "Vraag", ev: 6, samples: 80, positive: 0.63, standard_error: 0.42 },
      { name: "Pass", ev: 3, samples: 30, positive: 0.45, paired: false },
      { name: "Solo H", ev: 4, samples: 49, contender: true, ...pair, paired_gap: 0.12 },
      { name: "Miserie", ev: -3, samples: 17, positive: 0.35, ...pair, paired_gap: 1.25 },
    ],
  });
  paint();
  const aside = () => root.innerHTML.split("<aside")[1].split("</aside>")[0];
  assert.match(aside(), /-3\.00 pts expected.*\+6\.00 pts expected/s);
  assert.match(aside(), /1\.25 pts paired gap · SE 0\.18 · 12 shared deals/);
  assert.doesNotMatch(aside(), /9\.00 pts/);
  assert.match(aside(), /Still in contention.*Solo/s);
  const rows = aside().split("<tbody>")[1];
  assert.match(rows, /Vraag.*Solo.*Pass.*Miserie.*Chosen/s);
  assert.match(rows, /0\.42.*80.*49.*30.*17/s);
  assert.match(aside(), /excludes model bias/);
  data.events[0].coaching = "Unresolved";
  Object.assign(r, { paired: false, unresolved: true, gap: 9 });
  paint();
  assert.match(aside(), /Unresolved.*Unpaired/s);
  assert.doesNotMatch(root.innerHTML, /9\.00 pts|Revisit !|aria-label="Revisit"/);
  Object.assign(r, { best: "Miserie", paired: true, gap: 0, flag: false, unresolved: false });
  paint();
  assert.match(aside(), /Unresolved/);
  assert.doesNotMatch(aside(), /Equivalent top choice/);
});

test("both review views and recorded advice rank points, with missing estimates last", () => {
  const { root, data, paint, click } = fixture();
  const turn = data.events[0];
  const options = [
    { name: "Piccolo", ev: null }, { name: "Miserie", ev: -3 },
    { name: "Vraag", ev: 1 }, { name: "Pass", ev: 1 },
  ];
  turn.analysis.options = options;
  turn.fixed.options = options.map(o => o.name === "Pass" ? { ...o, ev: 2 } : o);
  turn.live = { options, settings: {}, origin: {} };
  paint();
  const tables = () => [...root.innerHTML.matchAll(/<tbody>(.*?)<\/tbody>/gs)].map(m => m[1]);
  assert.match(tables()[0], /Vraag.*Pass.*Miserie.*Chosen.*Piccolo/s);
  assert.match(tables()[1], /Vraag.*Pass.*Miserie.*Played.*Piccolo/s);
  click({ mode: "fixed" });
  assert.match(tables()[0], /Pass.*Vraag.*Miserie.*Chosen.*Piccolo/s);
  assert.equal(options[0].name, "Piccolo");
});

test("read-only replay leaves missing trick totals blank and shows stored points", () => {
  const { root, data, click } = fixture({ read_only: true });
  data.events[4].won = data.events[5].won = [null, null, null, null];
  click({ to: 4 });
  assert.doesNotMatch(root.innerHTML, /null tricks|0 tricks|undefined tricks/);
  click({ to: 5 });
  assert.match(root.innerHTML, /<td>You<\/td><td>—<\/td><td>\+21<\/td>/);
});

test("bot position requests are explicit, tied to the visible move and leave hindsight selected", () => {
  const { root, data, requests, paint, key, click } = fixture({ token: "first" });
  for (const i of [1, 3]) Object.assign(data.events[i], {
    context: "Bot decision", position: { requestable: true, seconds: i === 1 ? 25 : 4 },
  });
  paint();
  key("ArrowRight");
  assert.match(root.innerHTML, /Just this bid .*25s per view/);
  assert.match(root.innerHTML, /Analyze this position/);
  click({ mode: "fixed" });
  click({ to: 3 });
  assert.match(root.innerHTML, /Just this card .*4s per view/);
  assert.doesNotMatch(root.innerHTML, /Pending/);
  click({ position: "1", token: "first" });
  click({ position: "3", token: "old" });
  assert.deepEqual(requests, []);
  const button = { position: "3", token: "first" };
  click(button);
  key("ArrowLeft");
  key("ArrowRight");
  click(button);
  assert.deepEqual(requests, [["position", { token: "first", index: 3 }]]);
  data.token = "second";
  data.events[3].position = { state: "running", done: 1, seconds: 4 };
  paint();
  assert.match(root.innerHTML, /data-review-state="running">Running · 1\/2 views/);
  assert.doesNotMatch(root.innerHTML, /Analyze this position/);
  data.events[3].position = { requestable: true, seconds: 4, error: "Try <again>" };
  paint();
  assert.match(root.innerHTML, /data-review-state="paused">Paused · Try &lt;again&gt;/);
  Object.assign(data.events[3].position, {state:"error: failed", saved:3});
  paint();
  assert.match(root.innerHTML, /data-review-state="done">Saved analysis · 3s/);
  assert.match(root.innerHTML, /data-review-state="error">Error/);
  assert.match(root.innerHTML, /Analyze this position/);
  data.events[3].position = { saved: 4 };
  data.events[3].fixed = data.events[0].fixed;
  paint();
  assert.equal(root.view.i, 3);
  assert.ok(root.view.fixed);
  assert.match(root.innerHTML, /Saved analysis · 4s per view/);
  assert.match(root.innerHTML, /\+12.00/);
  assert.doesNotMatch(root.innerHTML, /Analyze this position/);
  assert.equal(requests.length, 1);
});

test("saved summaries and read-only replays do not invite bot analysis", () => {
  const { root, data, click, requests, paint } = fixture({ read_only: true });
  Object.assign(data.events[1], { context: "Recorded", position: {}, analysis: { actual: 8 } });
  paint();
  click({ to: 1 });
  assert.match(root.innerHTML, /\+8.00 pts expected · Saved summary/);
  assert.doesNotMatch(root.innerHTML, /Analyze this position|Pending/);
  assert.deepEqual(requests, []);
});

test("my unreviewed choice can be requested without fixed hands or automatically opening a search", () => {
  const { root, data, requests, paint, click } = fixture({ token:"K" });
  Object.assign(data.events[0], {analysis:null, fixed:null, position:{total:1, requestable:true, seconds:7, model:"Rust A"}});
  paint();
  click({to:0});
  assert.match(root.innerHTML, /Player view only · Rust A/);
  assert.match(root.innerHTML, /Analyze this position/);
  assert.doesNotMatch(root.innerHTML, /Bot decision/);
  assert.deepEqual(requests, []);
  data.events[0].position.reuse = true;
  paint();
  assert.match(root.innerHTML, /Show saved position/);
  click({position:"0", token:"K"});
  assert.deepEqual(requests, [["position", {token:"K", index:0}]]);
});

test("replay keeps the mode, session and game on the result and earlier moves", () => {
  const {root, click} = fixture({source:"manual", session_id:5, game_no:2});
  for (const to of [5, 0]) {
    click({to});
    assert.match(root.innerHTML, /data-wiezen="manual">Assist · Session 5 · Game 2</);
  }
  const old = fixture({source:"practice", session_id:null});
  assert.match(old.root.innerHTML, /data-wiezen="practice">Play · Unassigned</);
});

test("history changes retain cursor, label the source and keep the live record out of hindsight", () => {
  const {root, data, paint, click, requests} = fixture();
  const turn = data.events[4];
  turn.analysis = data.events[0].analysis;
  turn.fixed = data.events[0].fixed;
  turn.analysis_origin = {run:4,model:"Rust A",clock:"9s",time:"Yesterday"};
  turn.fixed_origin = {run:5,model:"Other",clock:"8s",time:"Earlier"};
  turn.live = {origin:{model:"Test <model>",clock:"4s",time:"At the table"},settings:{displayed:false},
    options:[{name:"S3",ev:2.4,positive:0.65,samples:10}]};
  paint();
  click({to:4});
  assert.match(root.innerHTML, /Review #4[\s\S]*Rust A · 9s[\s\S]*Yesterday/);
  assert.match(root.innerHTML, /At play · Completed before display[\s\S]*Test &lt;model&gt; · 4s[\s\S]*\+2.40 pts expected/);
  turn.analysis_origin = {run:6,model:"Other",clock:"3s",time:"Today"};
  paint();
  assert.equal(root.view.i,4);
  assert.match(root.innerHTML, /Review #6/);
  click({mode:"fixed"});
  assert.match(root.innerHTML, /Hindsight #5/);
  assert.doesNotMatch(root.innerHTML,/At play|At the table|Yesterday|Today/);
  click({mode:"personal"});
  click({to:1});
  assert.match(root.innerHTML,/At play · Estimate unavailable/);
  assert.deepEqual(requests, []);
});

test("bot policy values stay labelled with their build and rounded effort", () => {
  const {root, data, paint, click} = fixture();
  data.events[3].live = {
    origin:{model:"Rust A",clock:"0.25s",time:"Yesterday",policy:"paired_screen_v2",build:"abcdef"},
    settings:{elapsed_ms:211.53},expected_score:-0.5,options:[],
  };
  paint();
  click({to:3});
  assert.match(root.innerHTML, /At play · Bot[\s\S]*Rust A · 0.25s[\s\S]*0.50 pts expected/);
  assert.match(root.innerHTML, /paired_screen_v2[\s\S]*Build abcdef/);
  assert.match(root.innerHTML, /212 ms elapsed/);
});

test("replay help leaves estimates and statuses visible without repeating definitions", () => {
  const {root, requests, key} = fixture();
  const help = [...root.innerHTML.matchAll(/aria-label="([^"]+)" aria-describedby="help-(\w+)" aria-expanded="false">\?<\/button><span id="help-\2" role="tooltip" hidden>/g)];
  assert.deepEqual(help.map(m => m[2]), ["view", "estimates", "chart", "moves"]);
  const visible = root.innerHTML.replaceAll(/<span id="help-[^>]+>.*?<\/span>/g, "");
  assert.doesNotMatch(visible, /model bias|dot to jump|cannot be added/);
  assert.match(visible, /Saved estimate[\s\S]*-5.00 pts expected/);
  key("Escape");
  assert.equal(root.view.i, 0);
  assert.deepEqual(requests, []);
});

test("bid retry shows the pre-exchange hand and saved bids without rankings, future events or callbacks", () => {
  const {root, data, paint, click, hand, requests, key} = fixture();
  const turn = data.events[0];
  Object.assign(turn.analysis, {options:[{name:"Miserie",ev:2},{name:"Abondance 9 S",ev:-5},{name:"Pass",ev:0}]});
  turn.live = {origin:{model:"LiveSecret"},settings:{},options:[]};
  data.contract = "FinalSecret";
  data.target = 9;
  data.exposed = [2];
  turn.position = {requestable:true, seconds:3};
  data.token = "valid";
  data.events[1].action = "NextSecret";
  turn.note = "HintSecret";
  paint();
  click({mode:"fixed"});
  assert.match(root.innerHTML, /class="others"/);
  assert.doesNotMatch(root.innerHTML, /data-try/);
  click({mode:"personal"});
  click({try:0});
  assert.match(hand(), /5 of Hearts/);
  assert.doesNotMatch(hand(), /3 of Spades/);
  const prompt = root.innerHTML;
  assert.match(prompt, /Choose a bid/);
  assert.match(prompt, /data-id="0">Abondance 9 ♠.*data-id="1">Miserie.*data-id="2">Pass/s);
  assert.doesNotMatch(prompt, /Secret|graph|moveset|result|estimate|expected|Revisit|At play|data-mode|data-position|\+21|Top|Chosen/);
  assert.doesNotMatch(prompt, /Declarer|Defense|Declaring team|data-team="[^"]+"|Swap|class="others"|A of Hearts|Hindsight/);
  assert.match(prompt, /Default trump.*Hearts/);
  key("ArrowRight");
  key("End");
  click({to:5});
  click({position:0});
  click({id:42});
  assert.equal(root.innerHTML, prompt);
  data.events[1].action = "Different future";
  data.hands[3] = ["HA"];
  turn.analysis.options.reverse();
  turn.analysis.best = "Pass";
  turn.analysis.flag = true;
  data.scores[0] = 123;
  data.trump = "S";
  data.side = [2,3];
  // Same original holding without the later swap or an exposed hand.
  data.exchange = null;
  data.hands[0] = ["H5","D7"];
  data.hands[1] = ["S3","C2"];
  data.exposed = [];
  data.target = 13;
  data.events[2].action = "Keep turned card";
  paint();
  assert.equal(root.innerHTML, prompt);
  click({id:0});
  assert.match(root.innerHTML, /Your retry · Abondance 9 ♠.*No paired comparison saved/s);
  assert.match(root.innerHTML, /FinalSecret/);
  assert.equal(root.view.i,0);
  assert.deepEqual(requests, []);
});

test("card retry uses the public prefix, preserves equivalent choices and hides the trick outcome", () => {
  const {root,data,paint,click,requests,key} = fixture();
  data.exchange = null;
  data.hands = [["S2","S3","S4","H7"],["SJ","H9"],["SQ","D9"],["SK","C9"]];
  const prior = [1,2,3].map((seat,i) => ({
    kind:"card",seat,action:["SJ","SQ","SK"][i],won:[1,0,0,0],label:"Trick 2",
  }));
  const rows = [
    {name:"S2",representative:"S2",ev:4,positive:0.6},
    {name:"S3",representative:"S2",ev:4,positive:0.6},
    {name:"S4",ev:3,paired:true,paired_gap:0.7,paired_se:0.1,paired_samples:14},
  ];
  const turn = {kind:"card",seat:0,action:"S4",coaching:"Revisit",label:"Trick 2",winner:3,won:[1,0,0,1],context:"Follow suit",
    analysis:{actual:3,preferred:4,best:"S2",options:rows,paired:true,gap:0.7,flag:true,
      paired_samples:14,repeat:{paired:true,best:"S2",paired_samples:12,gap:0.6}}};
  data.events = [...prior,turn,data.events.at(-1)];
  data.revision++;
  paint();
  click({try:3});
  const question = root.innerHTML;
  assert.equal((question.match(/class="played/g) ?? []).length,3);
  assert.equal((question.match(/data-id=/g) ?? []).length,3);
  assert.match(question,/7 of Hearts/);
  assert.doesNotMatch(question,/9 of |winner|takes|class="others"|class="card (best|current)|% gain|feedback|class="graph"/);
  turn.won = [2,0,0,0];
  turn.winner = 0;
  data.hands[2] = ["SQ","C8"];
  turn.action = "S3";
  turn.coaching = "Equivalent top choice";
  paint();
  assert.equal(root.innerHTML,question);
  click({id:1});
  assert.match(root.innerHTML,/Your retry.*3 of Spades.*Equivalent top choice/s);
  assert.equal(root.view.i,3);
  click({try:3});
  click({id:0});
  assert.match(root.innerHTML,/Equivalent to the card played/);
  assert.doesNotMatch(root.innerHTML,/Same as played/);
  turn.action = "S4";
  turn.coaching = "Revisit";
  paint();
  click({try:3});
  click({id:2});
  assert.match(root.innerHTML,/Revisit.*Same as played.*0.70 pts paired gap · SE 0.10 · 14 shared deals/s);
  turn.coaching = "Unresolved";
  turn.analysis.flag = false;
  rows[2].unresolved = true;
  paint();
  assert.match(root.innerHTML,/Your retry.*Unresolved/s);
  assert.doesNotMatch(root.innerHTML,/Better alternative confirmed/);
  click({try:3});
  key("Escape");
  assert.doesNotMatch(root.innerHTML,/Your retry/);
  assert.equal(root.view.i,3);
  assert.deepEqual(requests,[]);
});

test("only personal non-forced public reviews can be retried, including unjoined Vraag", () => {
  const {root, data, paint, click, requests} = fixture();
  const first = data.events[0];
  const options = [{name:"Vraag alleen",ev:2},{name:"Redeal",ev:0}];
  first.fixed.options = options;
  data.events[1].analysis = {...first.analysis, options};
  paint();
  assert.doesNotMatch(root.innerHTML,/data-try/);
  Object.assign(first,{forced:true,action:"Redeal",label:"Unjoined Vraag",analysis:{best:"Vraag alleen",options}});
  paint();
  assert.doesNotMatch(root.innerHTML,/data-try/);
  first.forced = false;
  paint();
  click({mode:"fixed"});
  assert.doesNotMatch(root.innerHTML,/data-try/);
  click({mode:"personal"});
  click({to:1});
  assert.match(root.innerHTML,/Try next decision/);
  click({try:0});
  assert.match(root.innerHTML,/Unjoined Vraag.*Redeal.*Vraag alleen/s);
  click({exit:""});
  assert.equal(root.view.i,1);
  click({try:0});
  click({id:1});
  assert.match(root.innerHTML,/Your retry · Vraag alleen.*Top estimate/s);
  assert.equal(root.view.i,0);
  assert.deepEqual(requests,[]);
});

test("try next keeps open hands public and compares a new move without borrowing a flag or a gap", () => {
  const {root, data, click, paint, requests} = fixture({read_only:true,exposed:[2]});
  const first = data.events[0];
  first.analysis.options.push({name:"Pass",ev:2});
  const turn = data.events[4];
  data.hands[0].push("S2");
  turn.analysis = {
    best:"S2", actual:0, preferred:2, flag:true, paired:true, gap:2, paired_samples:70,
    repeat:{best:"S2",paired:true,paired_samples:90,gap:3},
    options:[{name:"S2",ev:2},{name:"S3",ev:0},{name:"D7",ev:1,paired:true,paired_gap:0.14,
      paired_se:0.3,paired_samples:10,contender:true,unresolved:true}],
  };
  paint();
  click({to:0});
  click({try:0});
  assert.doesNotMatch(root.innerHTML,/A of Hearts|class="others"/);
  click({id:0});
  assert.match(root.innerHTML,/data-try="4">Try next decision/);
  click({try:4});
  assert.match(root.innerHTML,/class="others".*A of Hearts/s);
  assert.doesNotMatch(root.innerHTML,/6 of Clubs|Revisit|contender|data-position/);
  click({id:0});
  const answer = root.innerHTML.split('class="feedback"')[1].split("</aside>")[0];
  assert.match(answer,/7 of Diamonds.*Unresolved.*0.14 pts paired gap · SE 0.30 · 10 shared deals/s);
  assert.doesNotMatch(answer,/Better alternative confirmed/);
  click({mode:"fixed"});
  assert.doesNotMatch(root.innerHTML,/Your retry|data-try/);
  assert.deepEqual(requests,[]);
});

test("only confirmed personal moves get warnings, with separate marks for pending, equivalent and unresolved", () => {
  const {root, data, paint, click, requests} = fixture();
  const bid = data.events[0], card = data.events[4];
  bid.analysis.flag = true;
  bid.coaching = "Earlier flag";
  data.events[1].position = {state:"queued"};
  const list = () => root.innerHTML.split('class="moveset"')[1];
  paint();
  assert.doesNotMatch(list(), /warning|Pending|Revisit/);
  card.position = {state:"queued"};
  paint();
  assert.match(list(), /S3 · Pending/);
  card.analysis = {best:"S2",options:[{name:"S2",representative:"S2"},{name:"S3",representative:"S2"}]};
  paint();
  assert.doesNotMatch(list(),/Equivalent top choice|Pending/);
  card.coaching = "Equivalent top choice";
  paint();
  assert.match(list(),/S3 · Equivalent top choice/);
  assert.doesNotMatch(list(),/Pending/);
  card.coaching = "Unresolved";
  card.analysis = {best:"S2",unresolved:true,options:[{name:"S2"},{name:"S3"}]};
  paint();
  assert.match(list(),/S3 · Unresolved/);
  card.analysis.unresolved = false;
  card.coaching = "Revisit";
  paint();
  assert.match(list(),/S3 · Revisit/);
  click({to:4});
  assert.equal(root.view.i,4);
  click({mode:"fixed"});
  assert.doesNotMatch(list(),/Equivalent|Unresolved|Revisit|Pending|warning/);
  assert.deepEqual(requests, []);
});

test("history changes replace the producer's verdict everywhere and retries hide it even during polls", () => {
  const {root, data, paint, click, requests} = fixture();
  const bid = data.events[0];
  bid.analysis.options.push({name:"Pass",ev:2});
  const select = (run, label) => {
    bid.analysis_origin = {run,model:"Rust A",clock:"2s",time:"Yesterday"};
    bid.coaching = label;
    paint();
    assert.equal(root.view.i,0);
  };
  select(1,"Revisit");
  assert.match(root.innerHTML,/Miserie · Revisit/);
  assert.match(root.innerHTML,/class="dot flag"/);
  select(2,"Recheck preferred another move");
  assert.match(root.innerHTML,/Miserie · Recheck preferred another move/);
  assert.doesNotMatch(root.innerHTML,/class="dot flag"|Revisit !|class="warning"/);
  click({mode:"fixed"});
  select(3,"Unresolved");
  assert.doesNotMatch(root.innerHTML,/Miserie · Unresolved|Recheck preferred another move/);
  click({mode:"personal"});
  assert.match(root.innerHTML,/Miserie · Unresolved/);
  click({try:0});
  const question = root.innerHTML;
  select(1,"Revisit");
  assert.equal(root.innerHTML,question);
  assert.doesNotMatch(question,/Revisit|Unresolved|warning|Pending|Earlier flag|class="mark"/);
  click({id:0});
  assert.match(root.innerHTML,/Your retry · Miserie.*Revisit/s);
  select(4,"Earlier flag");
  assert.match(root.innerHTML,/Earlier flag/);
  assert.doesNotMatch(root.innerHTML,/class="dot flag"|Revisit !|class="warning"/);
  assert.deepEqual(requests,[]);
});

test("an interchangeable retry does not acquire the original played card's recheck", () => {
  const {root, data, click, paint} = fixture();
  const e = data.events[4];
  data.hands[0] = ["S2","S3","S4"];
  const pair = {representative:"S2",ev:2,paired:true,paired_gap:1,paired_samples:32};
  e.coaching = "Revisit";
  e.analysis = {best:"S4",options:[{name:"S4",ev:3},{name:"S2",...pair},{name:"S3",...pair}]};
  paint();
  click({try:4});
  click({id:0});
  const feedback = root.innerHTML.split('class="feedback"')[1].split("</div><small>Trick 1")[0];
  assert.match(feedback,/Equivalent to the card played/);
  assert.doesNotMatch(feedback,/Revisit/);
});

test("settlement shows separate exact goals, without guesses on read-only replay", () => {
  const { root, data, key, paint } = fixture({ side: [0,2], target: 0, independent: true });
  data.events.at(-1).won = [0,5,1,7];
  key("End");
  assert.match(root.innerHTML, /You · <b>Made<\/b><br>0 tricks · goal exactly 0/);
  assert.match(root.innerHTML, /&lt;script&gt; · <b>Failed<\/b><br>1 trick · goal exactly 0/);
  assert.doesNotMatch(root.innerHTML, /overtrick|<script>/);
  data.events.at(-1).won = Array(4).fill(null);
  data.independent = null;
  data.read_only = true;
  paint();
  assert.doesNotMatch(root.innerHTML, /contract-result/);
});

test("deeper analysis targets the current view once and reports each running stage", () => {
  const {root, data, requests, paint, click} = fixture({token:"start"});
  const deeper = {analysis:{seconds:60, label:"Rust A"}};
  data.events[0].position = {deeper, total:2, requestable:false};
  paint();
  assert.match(root.innerHTML, /Player view only[^<]*<b>60s<\/b>[\s\S]*Deeper analysis/);
  click({mode:"fixed"});
  assert.doesNotMatch(root.innerHTML, /Deeper analysis/);
  const target = {position:"0", token:"start", deeper:"analysis"};
  click(target);
  assert.deepEqual(requests, []);
  click({mode:"personal"});
  click(target);
  click(target);
  assert.deepEqual(requests, [["position", {token:"start", index:0, deeper:"analysis"}]]);
  data.token = "running";
  data.events[0].position = {state:"running", target:"analysis", total:1, done:0, seconds:60, elapsed:11, stage:"Independent recheck"};
  paint();
  assert.match(root.innerHTML, /Running · Player view only · 60s/);
  assert.match(root.innerHTML, /<progress [^>]+max="60" value="11"/);
  assert.match(root.innerHTML, /Independent recheck · 11s \/ 60s/);
  assert.doesNotMatch(root.innerHTML, /Deeper analysis/);
});

test("cross out an old round only when its replacement is visible", () => {
  const bid = {kind:"bid", label:"Bid 1", seat:0, context:"Opening"};
  const { root, click } = fixture({events:[
    {...bid,action:"Vraag",round:"Bidding 1"},
    {...bid,action:"Meegaan",seat:1,round:"Bidding 1"},
    {...bid,action:"Piccolo",seat:2,round:"Bidding 2"},
    {kind:"end",seat:null,action:"Piccolo",label:"Result",won:[0,0,0,0]},
  ]});
  click({to:1});
  assert.doesNotMatch(root.innerHTML,/Superseded bid/);
  click({to:2});
  for(const name of ["Vraag","Meegaan"]) assert.ok(root.innerHTML.includes(name+" · superseded"));
  assert.doesNotMatch(root.innerHTML,/Piccolo · superseded/);
  click({to:0});
  assert.doesNotMatch(root.innerHTML,/Superseded bid/);
});

test("replay invalidates a pass only when a new bidding round is revealed", () => {
  const bid = {kind: "bid", round: "Bidding 1", context: "Auction"};
  const { root, click } = fixture({events: [
    {...bid, label: "Bid 1", seat: 0, action: "Vraag"},
    {...bid, label: "Bid 2", seat: 1, action: "Pass"},
    {...bid, label: "Bid 3", seat: 2, action: "Meegaan"},
    {...bid, label: "Bid 4", seat: 3, action: "Piccolo", round: "Bidding 2"},
    {kind: "end", seat: null, action: "Piccolo", label: "Result", won: [0,0,0,0]},
  ]});
  click({to: 2});
  assert.doesNotMatch(root.innerHTML, /Pass · superseded/);
  click({to: 3});
  assert.match(root.innerHTML, /Pass · superseded/);
  click({to: 1});
  assert.doesNotMatch(root.innerHTML, /Pass · superseded/);
});

test("the trained joiner is separate from point ordering and actual-deal review", () => {
  const { root, data, paint, click } = fixture();
  const turn = data.events[0];
  turn.analysis.options = [
    { name: "Meegaan", ev: 1, meegaan_probability: 0.73 },
    { name: "Pass", ev: 2 },
    { name: "Miserie", ev: -3 },
  ];
  turn.fixed.options = turn.analysis.options;
  paint();
  assert.match(root.innerHTML, /Trained bidder · Meegaan/);
  assert.match(root.innerHTML, /Meegaan selection probability 73/);
  assert.match(root.innerHTML, /<tbody>.*Pass.*Meegaan.*Miserie.*<\/tbody>/s);
  click({ mode: "fixed" });
  assert.doesNotMatch(root.innerHTML, /Trained bidder/);
});
