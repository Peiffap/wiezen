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
  const data = { games, place: {}, token: "session" };
  const nodes = new Map(), clicks = [];
  const list = {
    children: [], scrollTop: 0,
    ownerDocument: { createElement: () => ({
      dataset:{}, offsetTop:54, focus() {},
      setAttribute(name, value) { this[name] = value; },
      removeAttribute(name) { delete this[name]; },
      remove() { list.children.splice(list.children.indexOf(this),1); },
    }) },
    insertBefore(button, before) {
      if (this.children.includes(button)) button.remove();
      this.children.splice(before ? this.children.indexOf(before) : this.children.length, 0, button);
    },
    get innerHTML() { return this.children.map(c => c.innerHTML).join(""); },
    set innerHTML(html) {
      const empty = this.ownerDocument.createElement();
      empty.innerHTML = html;
      this.children = [empty];
    },
  };
  nodes.set(".cards", list);
  const root = {
    contains(button) { return button.dataset.do === "clear" || list.children.includes(button); },
    querySelector(key) {
      if (!nodes.has(key)) nodes.set(key, { value:"", scrollTop:0, children:[], focus() {} });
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
  const click = (dataset) => root.onclick({ target: { closest: () =>
    dataset.do ? {dataset} : list.children.find(c => c.dataset.key === dataset.key) } });
  return { root, data, input, paint, search, click, clicks, list: root.querySelector(".cards") };
}

test("all 1,001 game cards scroll together and search never requests a replay", () => {
  const {root, search, list, input, click, clicks} = fixture(1001);
  assert.equal(list.children.length, 1001);
  assert.match(list.innerHTML, /Running.*3\/14/s);
  assert.match(list.innerHTML, /Complete.*56\/56/s);
  search("ASSIST jose chloe solo hearts 13 2026-12-28");
  assert.doesNotMatch(list.innerHTML, /Practice|Vraag/);
  assert.match(list.children[0]["aria-description"],/José/);
  search("manual ♥ Game 2");
  assert.match(list.innerHTML, /Game 2/);
  search("practice diamonds 5");
  assert.doesNotMatch(list.innerHTML, /Assist/);
  assert.match(list.innerHTML, /Play/);
  search("missing");
  assert.match(list.innerHTML, /No matching/);
  assert.doesNotMatch(root.innerHTML, /data-do="(next|prev|selected)"/);
  search("jose");
  click({do:"clear"});
  assert.equal(input.value,"");
  assert.deepEqual(clicks, []);
  click({key:"key-1"});
  assert.deepEqual(clicks, [["select", {token:"session",key:"key-1",search:"",session:"",offset:54}]]);
});

test("progress updates keep search and scroll while stale handlers cannot open a replay", () => {
  const {data, input, paint, search, click, list, root, clicks} = fixture();
  search("Play");
  list.scrollTop = 40;
  const old = root.onclick;
  data.games[6].done = 12;
  data.games[6].players = ["<script>"];
  paint();
  assert.equal(input.value,"Play");
  assert.match(list.innerHTML,/12\/14/);
  assert.doesNotMatch(list.innerHTML,/<script>/);
  assert.match(list.children[3]["aria-description"],/<script>/);
  assert.equal(list.scrollTop,40);
  search("assist");
  assert.equal(list.scrollTop,0);
  data.games[1].status="error: failed";
  data.games[1].done=0;
  paint();
  assert.match(list.innerHTML,/Error/);
  old({target:{closest:()=>({dataset:{key:"key-2"}})}});
  assert.deepEqual(clicks,[]);
});

test("game numbers match exactly and older log identities use explicit fallbacks", () => {
  const { data, search, list, paint } = fixture(25);
  search("game 2");
  assert.equal(list.children.length, 1);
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
  assert.match(list.children[0]["aria-description"], /You · 3 × Rust · full rollouts/);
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
  assert.equal(list.children.length, 2);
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
  assert.deepEqual(clicks, []);
});

test("untouched practice deals have no invented progress and single moves have their own scope", () => {
  const {data, search, list, paint} = fixture(3);
  Object.assign(data.games[0], {scope:null, total:0, done:0, status:""});
  Object.assign(data.games[2], {scope:"position", total:2, done:1, status:"running"});
  paint();
  assert.match(list.innerHTML, /No review requested/);
  assert.doesNotMatch(list.innerHTML, /0\/0/);
  assert.match(list.children[2]["aria-description"], /Individual moves/);
  search("no review requested");
  assert.match(list.innerHTML, /Game 1/);
  assert.doesNotMatch(list.innerHTML, /Game 3|Complete/);
});

test("a poll reuses buttons, refreshes the matching game and retires stale handlers", () => {
  const {root, data, input, paint, search, clicks, list} = fixture(101);
  const original = [...list.children];
  const oldClick = root.onclick;
  const oldSearch = input.oninput;
  search("running");
  data.games[2].status = "done";
  data.games[2].done = 14;
  data.games[4].done = 9;
  data.token = "next";
  paint();
  assert.equal(list.children.length, 50);
  assert.equal(list.children[1], original[4]);
  assert.match(original[4].innerHTML, /9\/14/);
  assert.match(original[4]["aria-description"], /9 of 14/);
  oldSearch();
  assert.equal(list.children[1], original[4]);
  const event = button => ({target:{closest:()=>button}});
  oldClick(event(original[4]));
  root.onclick(event(original[2]));
  assert.deepEqual(clicks, []);
  root.onclick(event(original[4]));
  assert.deepEqual(clicks, [["select", {token:"next", key:"key-4", search:"running", session:"", offset:54}]]);

  search("");
  assert.ok(original.every((button, i) => button === list.children[i]));
  assert.match(original[2].innerHTML, /Complete/);
  data.games.splice(1,1);
  data.games.unshift({...data.games[0], key:"new-game"});
  paint();
  assert.equal(list.children[0].dataset.key, "new-game");
  assert.equal(list.children[1], original[0]);
  assert.equal(list.children[2], original[2]);
  root.onclick(event(original[1]));
  assert.equal(clicks.length, 1);
});

test("returning restores filters and focus relative to the same card after new saves", () => {
  const {root, search, input, list, click, data, clicks, paint} = fixture(12);
  const filter = root.querySelector("select");
  filter.value = "old";
  search("jose");
  list.scrollTop = 19;
  click({key:"key-5"});
  const [, place] = clicks[0];
  assert.deepEqual(place, {token:"session",key:"key-5",search:"jose",session:"old",offset:35});
  let focused = false;
  const current = list.children.find(c => c.dataset.key === "key-5");
  current.offsetTop = 170;
  current.focus = () => { focused = true; };
  root.firstElementChild = false;
  input.value=filter.value="";
  data.place = place;
  data.token = "new";
  paint();
  assert.equal(list.scrollTop,135);
  assert.equal(focused,true);
  assert.equal(filter.value,"old");
  assert.equal(input.value,"jose");
  assert.equal(current["aria-current"], "true");
  assert.doesNotMatch(list.innerHTML,/Vraag/);
  click({key:"key-5"});
  assert.equal(clicks[1][1].token,"new");
});

test("progress uses the review state independent of the Play or Assist tag", () => {
  const {data, list, paint} = fixture(7);
  const states = ["done", "running", "queued", "error: interrupted", "paused: stopped", "", ""];
  states.forEach((status, i) => Object.assign(data.games[i], {
    status, done: i === 0 ? 14 : 0, total: i === 6 ? 0 : 14,
  }));
  paint();
  const result = () => [...list.innerHTML.matchAll(/data-review-state="(\w+)"/g)].map(([,s]) => s);
  const expected = ["done","running","queued","error","paused","incomplete","none"];
  assert.deepEqual(result(), expected);
  data.games[0].source = "manual";
  data.games[1].source = "practice";
  paint();
  assert.deepEqual(result(), expected);
});
