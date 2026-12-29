import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";

const source = ["table", "archive"]
  .map((name) => readFileSync(new URL(`../${name}.js`, import.meta.url), "utf8"))
  .join("\n");
const { default: render } = await import(
  "data:text/javascript;base64," + Buffer.from(source).toString("base64")
);

function fixture(count = 9) {
  const games = Array.from({length: count}, (_, i) => ({
    key: "key-" + i, number: count - i, source: i%2 ? "manual" : "practice",
    players: i%2 ? ["Alice", "José", "Chloë", "Stef"] : [],
    game_no: i+1, date:"2026-12-28T13:41:12", contract: i%2 ? "Solo" : "Vraag alleen",
    trump: i%2 ? "H" : "D", score: i%2 ? -25 : 3, target: i%2 ? 13 : 5, fixed_available:true,
    all_seats: !!(i%2), done:i%2 ? 56 : 3, total:i%2 ? 56 : 14, status:i%2 ? "done" : "running",
  }));
  const data = { games, selected: "key-0", token: "session", revision: 1 };
  const nodes = new Map(), clicks = [];
  const root = {
    querySelector(key) {
      if (!nodes.has(key)) nodes.set(key, { value:"", focus() {}, querySelector(){return null;} });
      return nodes.get(key);
    },
  };
  const paint = () => {
    render({parentElement: {querySelector: () => root}, data, setTriggerValue: (...args) => clicks.push(args)});
    root.firstElementChild = true;
  };
  paint();
  const input = root.querySelector("input");
  const search = (value) => { input.value = value; input.oninput(); };
  const click = (dataset) => root.onclick({ target: { closest: () => ({dataset}) } });
  return { root, data, input, paint, search, click, clicks, list: root.querySelector(".cards") };
}

test("search, clear and pagination never request a replay", () => {
  const {search, list, input, click, clicks} = fixture(1001);
  assert.equal(list.innerHTML.match(/class="deal"/g).length, 3);
  assert.match(list.innerHTML, /Running.*3\/14/s);
  assert.match(list.innerHTML, /Complete.*56\/56/s);
  search("ASSIST jose chloe solo hearts 13 2026-12-28");
  assert.doesNotMatch(list.innerHTML, /Practice|Vraag/);
  assert.match(list.innerHTML,/José/);
  search("manual ♥ Game 2");
  assert.match(list.innerHTML, /Game 2/);
  search("practice diamonds 5");
  assert.doesNotMatch(list.innerHTML, /Assist/);
  assert.match(list.innerHTML, /Play/);
  search("missing");
  assert.match(list.innerHTML, /No matching/);
  click({do:"selected"});
  assert.equal(input.value,"");
  assert.match(list.innerHTML,/aria-current/);
  click({do:"next"});
  assert.doesNotMatch(list.innerHTML,/aria-current/);
  click({do:"prev"});
  search("jose");
  click({do:"clear"});
  assert.equal(input.value,"");
  assert.deepEqual(clicks, []);
  click({key:"key-1"});
  assert.deepEqual(clicks, [["select", {token:"session",key:"key-1"}]]);
});

test("automatic updates keep the search field and page, shortcuts reveal the selected game", () => {
  const {data, input, paint, search, click, list, root, clicks} = fixture();
  search("Play");
  click({do:"next"});
  const old = root.onclick;
  data.games[6].done = 12;
  data.games[6].players = ["<script>"];
  paint();
  assert.equal(input.value,"Play");
  assert.match(list.innerHTML,/12\/14/);
  assert.doesNotMatch(list.innerHTML,/<script>/);
  assert.match(list.innerHTML,/&lt;script&gt;/);
  data.revision++;
  data.selected="key-1";
  data.games[1].status="error: failed";
  data.games[1].done=0;
  paint();
  assert.equal(input.value,"");
  assert.match(list.innerHTML,/Error/);
  assert.match(list.innerHTML,/data-key="key-1" aria-current/);
  old({target:{closest:()=>({dataset:{key:"key-2"}})}});
  assert.deepEqual(clicks,[]);
});

test("game numbers match exactly and older log identities use explicit fallbacks", () => {
  const { data, search, list, paint } = fixture(25);
  search("game 2");
  assert.equal(list.innerHTML.match(/class="deal"/g).length, 1);
  assert.match(list.innerHTML,/Game 2</);
  Object.assign(data.games[0], {game_no:null, status:"", done:0});
  paint();
  search("Deal #25");
  assert.match(list.innerHTML,/Deal #25/);
  assert.match(list.innerHTML,/Incomplete/);
});

test("complete excludes incomplete games and source searches ignore player names", () => {
  const { data, search, list, paint } = fixture(2);
  Object.assign(data.games[0], {status:"", players:["Manual", "A", "B", "C"]});
  Object.assign(data.games[1], {players:["Player", "A", "B", "C"]});
  paint();
  search("complete");
  assert.match(list.innerHTML, /Complete/);
  assert.doesNotMatch(list.innerHTML, /Incomplete/);
  search("play");
  assert.match(list.innerHTML, /Incomplete/);
  assert.doesNotMatch(list.innerHTML, /Assist/);
  search("manual");
  assert.match(list.innerHTML, /Assist/);
  assert.doesNotMatch(list.innerHTML, /Incomplete/);
});

test("repeated practice opponents collapse without losing searchable labels", () => {
  const { data, search, list, paint } = fixture(2);
  data.games[0].players = ["You", "Rust · full rollouts", "Rust · full rollouts", "Rust · full rollouts"];
  paint();
  search("rust");
  assert.match(list.innerHTML, /You · 3 × Rust · full rollouts/);
  assert.doesNotMatch(list.innerHTML, /Assist/);
});

test("filter sessions separately from game numbers, including earlier unassigned deals", () => {
  const { root, data, paint, search, click, list, clicks } = fixture(5);
  data.games[0].session_id = data.games[2].session_id = 12;
  data.games[1].session_id = 2;
  paint();
  const filter = root.querySelector("select");
  assert.match(filter.innerHTML, /Play · Session 12/);
  assert.match(filter.innerHTML, /Assist · Session 2/);
  assert.match(list.innerHTML, /Session 12 · 2026/);
  search("session #2");
  assert.match(list.innerHTML, /Session 2 · 2026/);
  assert.doesNotMatch(list.innerHTML, /Session 12/);
  click({do:"clear"});
  filter.value = "12";
  filter.onchange();
  assert.equal(list.innerHTML.match(/class="deal"/g).length, 2);
  search("game 3");
  data.games[2].done++;
  paint();
  assert.equal(filter.value, "12");
  assert.match(list.innerHTML, /Game 3/);
  assert.doesNotMatch(list.innerHTML, /Game 1/);
  click({do:"clear"});
  assert.equal(filter.value, "");
  filter.value = "old";
  filter.onchange();
  assert.match(list.innerHTML, /Unassigned/);
  assert.doesNotMatch(list.innerHTML, /Session 12/);
  click({do:"selected"});
  assert.equal(filter.value, "");
  assert.match(list.innerHTML, /aria-current/);
  assert.deepEqual(clicks, []);
});

test("untouched practice deals have no invented progress and single moves have their own scope", () => {
  const {data, search, list, paint} = fixture(3);
  Object.assign(data.games[0], {scope:null, total:0, done:0, status:""});
  Object.assign(data.games[2], {scope:"position", total:2, done:1, status:"running"});
  paint();
  assert.match(list.innerHTML, /No review requested/);
  assert.doesNotMatch(list.innerHTML, /0\/0/);
  assert.match(list.innerHTML, /Individual moves/);
  search("no review requested");
  assert.match(list.innerHTML, /Game 1/);
  assert.doesNotMatch(list.innerHTML, /Game 3|Complete/);
});
