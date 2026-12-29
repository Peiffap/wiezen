import { readFileSync as read, writeFileSync as write } from "node:fs";
const out = process.argv[2];
if (!out) throw Error("Provide an empty output directory");

const base = {
  session_id: 4,
  source: "practice",
  game_no: 3,
  names: ["You", "Noor", "Alex", "Sam"],
  dealer: 2,
  turned: "H5",
  trump: "H",
  side: [1, 3],
  target: 8,
  contract: "Vraag + meegaan",
  bids: [
    [3, "Vraag"],
    [0, "Pass"],
    [1, "Meegaan"],
    [2, "Pass"],
  ],
  token: "test",
  number: 3,
  totals: [12, -5, -3, -4],
  exposed: [],
  records: [
    [0, "D6"],
    [1, "D10"],
    [2, "DK"],
    [3, "D3"],
    [2, "C2"],
    [3, "CJ"],
  ],
  won: [0, 0, 1, 0],
  phase: "Play",
  actor: 0,
  leader: 2,
  hand: ["H3", "H7", "HJ", "HA", "C3", "C6", "CQ", "D9", "DJ", "S3", "S7", "SQ"],
  menu: [
    [0, "C3"],
    [1, "C6"],
    [2, "CQ"],
  ],
  picks: Array(3).fill(["Rust · full rollouts", 250, 2000]),
};
const bids = {
  ...base,
  phase: "Auction",
  side: [],
  trump: null,
  bids: [],
  records: [],
  won: [0, 0, 0, 0],
  hand: [...base.hand, "D6"],
  menu: [
    [52, "Pass"],
    [53, "Vraag"],
    [54, "Piccolo"],
    [55, "Miserie"],
    [56, "Abondance 9", "H"],
    [57, "Abondance 9", "C"],
    [58, "Abondance 9", "D"],
    [59, "Abondance 9", "S"],
  ],
};
const entry = {
  names: base.names,
  token: "test",
  revision: 1,
  limit: 13,
  seat: 0,
  known: [[], [], ["H5"], []],
  selected: ["H7", "HJ", "C6", "C9", "D4", "D10", "S6", "SK"],
  title: "Your hand",
  available: Array.from("HCDS")
    .flatMap((s) => Array.from("23456789TJQKA", (r) => s + (r === "T" ? "10" : r)))
    .filter((c) => c !== "H5"),
};
const manual = {
  ...base, manual: true, source: "manual", picks: [],
  menu: [[14, "C3"], [17, "C6"], [23, "CQ"]],
  left: [12, 12, 11, 11],
};
const archive = {
  games: ["Assist", "Play", "Play"].map((item, i) => ({
    key: "key" + i,
    game_no: 12 - i,
    number: 37 - i,
    source: i ? "practice" : "manual",
    players: i ? ["You", "Rust · full rollouts", "Rust · full rollouts", "Rust · full rollouts"] : base.names,
    date: "2026-12-29T00:36",
    session_id: i ? 4 : 6,
    scope: ["all", "personal", null][i],
    contract: ["Vraag + meegaan", "Abondance 9", "Piccolo"][i],
    trump: ["H", "D", null][i],
    score: [6, -12, 3][i],
    all_seats: !i,
    fixed_available: true,
    status: ["done", "running", ""][i],
    done: [56, 7, 0][i],
    total: [56, 14, 0][i],
  })),
  place: {},
  token: "test",
  revision: 0,
};
const examples = archive.games;
archive.games = Array.from({length: 48}, (_, i) => ({
  ...examples[(i + Math.floor(i / 3)) % examples.length],
  key: "key" + i,
  game_no: 48 - i,
  number: 48 - i,
}));
const states = ["done", "running", "", "queued", "paused: stopped", "error: interrupted", "done"];
for (const [i, game] of archive.games.entries()) {
  const index = i % states.length;
  if (index === 2) Object.assign(game, {scope:null, total:0, done:0, source:"practice"});
  else {
    const total = game.source === "manual" ? 56 : 14;
    Object.assign(game, {scope:game.source === "manual" ? "all" : "personal", total, done:Math.floor(total * [1,.55,0,0,.4,.25,.7][index])});
  }
  game.status = states[index];
}
const opt = (name, ev, positive) => ({ name, ev, positive, samples: 142, standard_error: 0.36 });
const review = {
  ...base,
  key: "fixture",
  revision: 0,
  available: true,
  scores: [6, -6, 6, -6],
  hands: [bids.hand, ["D10"], ["H5", "DK", "C2"], ["D3", "CJ"]],
  events: [
    ...base.bids.map(([seat, action], i) => ({
      kind: "bid",
      label: "Bid " + (i + 1),
      round: "Bidding 1",
      seat,
      action,
      context: "Bidding",
      analysis: { best: action, actual: -2.1, preferred: -2.1, options: [opt(action, -2.1, 0.38)] },
    })),
    ...base.records.map(([seat, action], i) => ({
      kind: "card",
      label: "Trick " + (i < 4 ? 1 : 2),
      seat,
      action,
      context: "Follow suit",
      won: i < 3 ? [0, 0, 0, 0] : base.won,
      analysis: { best: action, actual: 1.6, preferred: 1.6, options: [opt(action, 1.6, 0.6)] },
    })),
    {
      kind: "card",
      seat: 0,
      action: "CQ",
      context: "Follow suit",
      label: "Trick 2",
      won: base.won,
      coaching: "Revisit",
      analysis_origin: {run: 17, model: "Rust A", clock: "30s", time: "2026-12-29 12:05:07 CET", policy: "reference-focus-v1", build: "synthetic"},
      fixed_origin: {run: 17, model: "Rust A", clock: "30s", time: "2026-12-29 12:05:37 CET", build: "synthetic"},
      fixed: {best:"CQ", actual:2.1, preferred:2.1, options:[opt("CQ",2.1,0.82),opt("C3",0.7,0.53)]},
      live: {
        origin: {model:"Rust A", clock:"2s", time:"2026-12-29 11:41:06 CET", build:"synthetic"},
        settings: {displayed:true, automatic:false, elapsed_ms:2011.53},
        options: [opt("C3",1.3,0.66),opt("CQ",0.8,0.53),opt("C6",0.6,0.48)],
      },
      analysis: {
        flag: true,
        paired: true,
        paired_se: 0.19,
        paired_samples: 142,
        unresolved: false,
        gap: 1.25,
        best: "C3",
        actual: 0.55,
        preferred: 1.8,
        repeat: { best: "C3", paired: true, paired_se: 0.17, paired_samples: 160, gap: 1.1 },
        options: [opt("C3", 1.8, 0.74), opt("C6", 1.47, 0.66),
          {...opt("CQ", 0.55, 0.47), paired:true, paired_gap:1.25, paired_samples:142, paired_se:0.19}],
      },
    },
    { kind: "card", seat: 1, action: "CK", label: "Trick 2", won: [0, 1, 1, 0] },
    { kind: "end", seat: null, label: "Result", action: base.contract, won: [3, 4, 3, 3] },
  ],
};
const marked = structuredClone(review);
marked.events[1].analysis = null;
marked.events[1].position = {state:"running"};
marked.events[4].coaching = "Unresolved";
marked.events[4].analysis.options.push({...opt("D9", 1.58, 0.6), paired:true, contender:true});
const exchanged = {
  ...review, key:"swapped", dealer:3, contract:"Miserie", side:[3], trump:null, target:0,
  exchange:["C3",0], available:false, source:"manual",
  hands:[["H3","H5","H7","HJ","HA","C6","CQ","D6","D9","DJ","S3","S7","SQ"],[],[],[]],
  bidding_hands:[bids.hand,[],[],[]],
  events:[
    {kind:"bid", label:"Bid 1", seat:0, action:"Pass", context:"Opening auction",
      analysis:{best:"Pass", actual:0, options:[opt("Pass",0,0.5),opt("Vraag",-1,0.3)]}},
    {kind:"bid", label:"Bid 2", seat:1, action:"Pass"},
    {kind:"bid", label:"Bid 3", seat:2, action:"Pass"},
    {kind:"bid", label:"Bid 4", seat:3, action:"Miserie"},
    {kind:"exchange", label:"Exchange", seat:0, action:"Swap"},
    {kind:"end", label:"Result", seat:null, action:"Miserie", won:[3,4,6,0]},
  ],
};

function checkReturn(render, parentElement, data) {
  const root = parentElement.querySelector("#archive");
  let place;
  const setTriggerValue = (_, click) => { place = click; };
  render({parentElement, data, setTriggerValue});
  const input = root.querySelector("input");
  input.value = "play";
  input.oninput();
  const list = root.querySelector(".cards");
  const card = list.children[18];
  list.scrollTop = card.offsetTop - 48;
  card.click();
  root.replaceChildren();
  render({parentElement, data:{...data, place, token:"back"}, setTriggerValue});
  const active = parentElement.activeElement;
  if (active?.dataset.key !== card.dataset.key || root.querySelector("input").value !== "play" ||
      Math.abs(active.offsetTop - root.querySelector(".cards").scrollTop - 48) > 1)
    throw Error("Lost library position on return");
  root.replaceChildren();
}

// Count actual DOM edits in WebKit, including changes below a retained button.
function checkUpdates(render, parentElement, data) {
  const root = parentElement.querySelector("#archive");
  root.replaceChildren();
  const games = Array.from({length: 240}, (_, i) => ({...data.games[i % data.games.length], key:"poll-" + i}));
  const clicks = [];
  const show = token => render({parentElement, data:{...data, games, token}, setTriggerValue:(_, v)=>clicks.push(v)});
  show("first");
  const list = root.querySelector(".cards");
  const input = root.querySelector("input");
  const tip = root.querySelector(".tip");
  const observer = new MutationObserver(() => {});
  observer.observe(list,{childList:true, subtree:true});
  const edits = () => {
    let buttons = 0, removed = 0, nodes = 0;
    for (const change of observer.takeRecords()) {
      for (const node of change.removedNodes) {
        if (node.matches?.(".deal")) removed++;
      }
      for (const node of change.addedNodes) {
        if (node.matches?.(".deal")) buttons++;
        nodes += 1 + (node.querySelectorAll?.("*").length ?? 0);
      }
    }
    return {buttons,removed,nodes};
  };
  const button = list.children[97];
  list.scrollTop = button.offsetTop - 48;
  const top = list.scrollTop;
  button.focus({preventScroll:true});
  list.onpointerover({pointerType:"mouse",target:button});
  show("first");
  const identical = edits();
  games[97].done++;
  show("first");
  const progress = edits();
  const focused = parentElement.activeElement === button;
  const help = !tip.hidden && tip.textContent === button.getAttribute("aria-description") &&
    tip.textContent.includes(games[97].done + " of " + games[97].total);
  const scroll = list.scrollTop === top;
  button.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",bubbles:true}));
  const dismissed = tip.hidden;
  input.focus({preventScroll:true});
  input.value = "play";
  input.oninput();
  const search = edits();
  input.value = "practice";
  input.oninput();
  const sameResults = edits();
  observer.disconnect();
  const filter = root.querySelector("select");
  filter.value = String(games[97].session_id);
  filter.onchange();
  show("next");
  list.scrollTop = button.offsetTop - 48;
  list.onpointerover({pointerType:"touch",target:button});
  const touch = tip.hidden;
  button.click();
  const selection = clicks.length === 1 && clicks[0].key === games[97].key &&
    clicks[0].token === "next" && clicks[0].search === "practice" &&
    clicks[0].session === String(games[97].session_id);
  const result = {identical,progress,focused,help,scroll,dismissed,search,sameResults,touch,selection};
  if (identical.nodes || identical.removed || progress.buttons || progress.removed || progress.nodes > 24 ||
      !focused || !help || !scroll || !dismissed || search.buttons || !search.removed ||
      sameResults.nodes || sameResults.removed || !touch || !selection) throw Error(JSON.stringify(result));
  return result;
}

function checkTableEcho(render, parentElement, data, root) {
  const show = changes => render({parentElement, data:{...data,...changes},
    setTriggerValue:()=>{throw Error("Unexpected table action")}});
  const suit = root.querySelector("[data-for] button");
  const control = suit || root.querySelector(".hand button");
  control.focus({preventScroll:true});
  for (const session_id of [data.session_id, null, data.session_id]) {
    show({session_id});
    const badge = root.querySelector(".wiezen-mode").textContent;
    if (parentElement.activeElement !== control || !control.getBoundingClientRect().width ||
        (suit && !root.querySelector('[aria-expanded="true"]')) ||
        badge !== (session_id ? "Play · Session " + session_id : "Play"))
      throw Error("Lost table choice, focus or session label");
  }
  show({token:"next-turn"});
  if (parentElement.activeElement || root.querySelector('[aria-expanded="true"]'))
    throw Error("Stale choice crossed turns");
  show({});
  root.querySelector("[data-open]")?.click();
}

function checkPicker(render, parentElement, data, root) {
  const rows = [...root.querySelectorAll(".suit-row")];
  if (rows.map(r => r.dataset.suit).join("") !== "HCDS") throw Error("Suit order");
  const narrow = root.clientWidth - 2 * parseFloat(getComputedStyle(root).paddingLeft) <= 470;
  for (const row of rows) {
    const cells = [...row.children].slice(1).map(c => c.getBoundingClientRect());
    if (cells.length !== 13) throw Error("Missing rank slot");
    for (const [i, cell] of cells.entries()) {
      if (narrow && (cell.width < 32 || cell.height < 44)) throw Error("Small touch target");
      if (narrow && i === 6) {
        if (cell.top <= cells[5].bottom || cell.left >= cells[0].left) throw Error("Wrap after 7");
      } else if (i && (cell.top !== cells[i-1].top || cell.left <= cells[i-1].right)) {
        throw Error("Rank order or overlap");
      }
    }
  }
  const button = root.querySelector(".record-cards button");
  const id = button.dataset.id;
  button.focus({preventScroll:true});
  const show = token => render({parentElement, data:{...data,token}, setTriggerValue:()=>{throw Error("Unexpected action")}});
  show(data.token);
  if (parentElement.activeElement?.dataset.id !== id) throw Error("Picker focus lost");
  show("another-turn");
  if (parentElement.activeElement) throw Error("Picker focus escaped its turn");
  show(data.token);
}

function checkReplayPoll(render, parentElement, data, root) {
  const index = root.view.i;
  const update = structuredClone(data);
  const poll = () => render({parentElement, data:update});
  const summary = root.querySelector(".at-play summary");
  summary.click();
  summary.focus({preventScroll:true});
  const reading = () => ({
    open:root.querySelector(".at-play details").open,
    focused:parentElement.activeElement === root.querySelector(".at-play summary"),
  });
  if (!reading().open || !reading().focused) throw Error("Could not focus recorded advice");
  const observer = new MutationObserver(() => {});
  observer.observe(root, {childList:true});
  const status = {state:"running", done:1, total:2, seconds:5};
  update.events[2].position = status;
  poll();
  const replaced = observer.takeRecords().length;
  observer.disconnect();
  const retained = reading();
  if (!retained.open) root.querySelector(".at-play summary").click();
  root.querySelector(".at-play summary").focus({preventScroll:true});
  update.events[index].position = status;
  poll();
  const refreshed = reading();
  if (!root.querySelector('[data-review-state="running"]')) throw Error("Missed progress update");
  if (replaced || !retained.open || !retained.focused || !refreshed.open || !refreshed.focused)
    throw Error(JSON.stringify({replaced,retained,refreshed}));
  root.querySelector('.moveset button[data-to="2"]').click();
  if (!root.querySelector('[data-review-state="running"]')) throw Error("Stale position after navigation");
  root.querySelector(`.moveset button[data-to="${index}"]`).click();
  if (root.querySelector(".at-play details").open) throw Error("Recorded advice leaked across moves");
  render({parentElement,data});
}

function checkHelpPoll(render, parentElement, data, root) {
  const index = root.view.i;
  const help = () => root.querySelector(".legend button");
  const poll = (snapshot) => render({parentElement, data:snapshot});
  const expect = (open) => {
    const button = help();
    if (root.view.i !== index || parentElement.activeElement !== button ||
        button.nextElementSibling.hidden === open || button.getAttribute("aria-expanded") !== String(open))
      throw Error("Lost replay focus or expected help state " + open);
  };
  // Another position progresses while the player reads this one.
  const update = structuredClone(data);
  const event = update.events[1];
  event.analysis = null;
  poll(update);
  const original = help();
  original.focus({preventScroll:true});
  expect(true);
  original.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",bubbles:true}));
  poll(update);
  if (help() !== original) throw Error("Identical poll replaced help");
  expect(false);
  event.position = {state:"running"};
  poll(update);
  expect(false);
  help().click();
  poll(data);
  expect(true);
  help().click();
  expect(false);

  help().blur();
  help().focus({preventScroll:true});
  poll(update);
  expect(true);
  help().click(); // Keyboard focus alone must not count as a tap pin.
  expect(true);
  update.events[index].analysis = null;
  poll(update);
  if (help() || root.querySelector(".help [aria-expanded=true]")) throw Error("Help outlived its control");
  poll(data);
  if (!help().nextElementSibling.hidden) throw Error("Stale pin");
  help().click();
  poll({...data,key:"another-game"});
  if (!help().nextElementSibling.hidden || parentElement.activeElement === help()) throw Error("Pin crossed games");
  poll(data);
  help().click();
}

function checkHelp(root) {
  const index = root.view.i;
  for (const button of root.querySelectorAll(".help button")) {
    const tip = button.nextElementSibling;
    const area = button.parentElement;
    if (!tip.hidden || tip.id !== button.getAttribute("aria-describedby")) throw Error("Help label");
    area.onpointerenter({pointerType:"mouse"});
    if (tip.hidden) throw Error("Hover missed");
    area.onpointerleave();
    button.focus({preventScroll:true});
    if (tip.hidden) throw Error("Focus missed");
    button.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",bubbles:true}));
    if (!tip.hidden) throw Error("Escape missed");
    button.click();
    const box = tip.getBoundingClientRect();
    const panel = root.getBoundingClientRect();
    if (!box.width || box.left < panel.left || box.right > panel.right ||
        box.top < panel.top || box.bottom > panel.bottom) throw Error("Help clipped");
    button.click();
    if (!tip.hidden || root.view.i !== index) throw Error("Help moved replay");
    button.blur();
  }
}

function checkRetry(root, preview, poll) {
  const index = root.view.i;
  root.querySelector("[data-try]").click();
  if (root.querySelector(".moveset,.graph,.at-play,.feedback,[data-position],.others,.best,.current") ||
      root.querySelectorAll(".hand button").length !== 3 || root.querySelectorAll(".played").length !== 2)
    throw Error("Unexpected retry information");
  const choice = root.querySelector('[aria-label="Q of Clubs"][data-id]');
  choice.focus({preventScroll:true});
  poll();
  if (root.getRootNode().activeElement !== choice) throw Error("Lost retry focus on poll");
  choice.blur();
  if (preview === "retry") return;
  choice.click();
  if (root.view.i !== index || !root.querySelector(".feedback").textContent.includes("Same as played") || !root.querySelector("aside").textContent.includes("142 shared deals"))
    throw Error("Lost the saved paired comparison");
}

// Two saved continuations of the same public history through our second play.
// Only the opponents' private cards, the last play and the outcome differ.
function checkRetryPair(render, parentElement, data, mode) {
  const root = parentElement.querySelector("#review");
  const prompts = [];
  let requests = 0;
  for (const last of ["CK", "C4"]) {
    const game = structuredClone(data);
    game.key = mode + "-" + last;
    game.hands[1] = ["H2","H4","H6","C5","C7",last,"D2","D4","D10","DQ","S2","S4","S5"];
    game.hands[2] = ["H5","H8","H9","C2","C8","CA","D5","D7","DK","S6","S8","S9","S10"];
    game.hands[3] = ["H10","HQ","HK","C9","C10","CJ",last === "CK" ? "C4" : "CK","D3","D8","DA","SJ","SK","SA"];
    const opening = game.events[4];
    opening.context = "Opening lead";
    opening.analysis.options = game.hands[0].map(name => ({name, ev:1.6}));
    const future = game.events.at(-2);
    Object.assign(future, {action:last, position:{state:"queued"}});
    if (last === "C4") {
      future.won = [1,0,1,0];
      game.events.at(-1).won = [4,4,3,2];
      game.scores = [12,-12,12,-12];
    }
    const poll = () => render({parentElement, data:game, setTriggerValue:()=>requests++});
    poll();
    root.querySelector('.moveset button.mine[data-to="4"]').click();
    root.querySelector(".legend button").click();
    root.querySelector('nav [data-try]').click();
    for (const [i, name] of ["6 of Diamonds", "Q of Clubs"].entries()) {
      const choice = root.querySelector(`button[aria-label="${name}"]`);
      if (!choice || root.querySelector(".help,.others,.graph,.moveset,.feedback,.best,.current,.at-play,[data-position]"))
        throw Error("Missing choice or spoiler in retry");
      if (root.querySelectorAll(".played").length !== 2 * i ||
          root.querySelectorAll(".hand button").length !== (i ? 3 : 13))
        throw Error("Wrong public prefix or retry menu");
      choice.focus({preventScroll:true});
      // Include titles, roles, labels, button order and IDs as well as visible text.
      const snapshot = () => JSON.stringify([root.innerText, root.innerHTML]);
      const before = snapshot();
      if (last === "CK") prompts.push(before);
      else if (before !== prompts[i]) throw Error("Hidden deal changed retry " + i);
      future.position.state = i ? "done" : "running";
      if (i) future.analysis = {best:last, options:[{name:last, ev:2}]};
      poll();
      if (snapshot() !== before || parentElement.activeElement !== choice)
        throw Error("Progress changed retry or focus");
      if (root.scrollWidth > root.clientWidth) throw Error("Retry overflow");
      audit(parentElement,mode);
      if (!i) {
        choice.click();
        root.querySelector(".feedback [data-try]").click();
      }
    }
    if (last === "CK") {
      root.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",bubbles:true}));
      if (!root.querySelector(".moveset") || root.querySelector(".help [aria-expanded=true]"))
        throw Error("Escape failed to restore replay with closed help");
    }
  }
  if (requests) throw Error("Retry requested work");
  return "Two matching retry prompts before and after progress";
}

function checkBiddingHand(root) {
  root.querySelector("[data-try]").click();
  if (!root.querySelector('.hand [aria-label="3 of Clubs"]') ||
      root.querySelector('.hand [aria-label="5 of Hearts"],.others,.graph,.feedback') ||
      root.textContent.includes("Swap")) throw Error("Exchanged ownership leaked into bidding");
}

function markup(name, id, data, preview = "") {
  const src = (ext) => (ext === "css" ? ["mode", "table", name] : ["table", name]).map((stem) => read(stem + "." + ext, "utf8")).join("\n");
  return `<section></section><script>(()=>{const parentElement=document.scripts[document.scripts.length-1].previousElementSibling.attachShadow({mode:'open'});
parentElement.innerHTML=${JSON.stringify("<style>" + src("css") + "</style><div id='" + id + "'></div>")};
${src("js").replace("export default function", "function render")}
const data = ${JSON.stringify(data)};
${preview === "poll" ? "checks.push(() => (" + checkUpdates.toString() + ")(render,parentElement,data)); return;" : ""}
${preview === "paired" ? "checks.push(mode => (" + checkRetryPair.toString() + ")(render,parentElement,data,mode)); return;" : ""}
${id === "archive" ? "(" + checkReturn.toString() + ")(render, parentElement, data);" : ""}
render({parentElement,data,setTriggerValue:()=>{throw Error("unexpected move")}});
const root=parentElement.querySelector("#${id}"); if(root.querySelector('[data-open]'))root.querySelector('[data-open]').click();
${id === "table" && !data.manual ? "(" + checkTableEcho.toString() + ")(render,parentElement,data,root);" : ""}
${id === "entry" || data.manual ? "(" + checkPicker.toString() + ")(render,parentElement,data,root);" : ""}
${id === "review" ? "(" + checkHelp.toString() + ")(root);" : ""}
${preview === "exchange" ? "(" + checkBiddingHand.toString() + ")(root);" : ""}
${preview.startsWith("retry") ? "(" + checkRetry.toString() + ")(root," + JSON.stringify(preview) + ",()=>render({parentElement,data:{...data,token:'poll'}}));" : ""}
let first=root.firstElementChild;
const index=root.view?.i;
checks.push(mode=>{if(root.firstElementChild!==first||root.view?.i!==index)throw Error("remounted");
${preview === "help" ? "(" + checkReplayPoll.toString() + ")(render,parentElement,data,root);" : ""}
${preview === "help" ? "(" + checkHelpPoll.toString() + ")(render,parentElement,data,root); first=root.firstElementChild;" : ""}
if(root.scrollWidth>root.clientWidth)throw Error(root.id+" overflow");
return [root.id,index,audit(parentElement,mode)];});
})()</script>`;
}
// Mirror the segmented control's public states and the specificity of the
// selected/hover styles in the pinned Streamlit app, without mounting a server.
function navigation() {
  const names = ["Play", "Review", "Assist"];
  const rows = names.map((selected) => names.map((name) =>
    `<button data-variant="segmented_control"${selected === name ? " data-selected data-hovered" : ""}>${name}</button>`
  ).join(""));
  return `<section class="st-key-practice_page"><style>
    ${read("mode.css", "utf8")}
    .st-key-practice_page div {display:flex;margin:14px}
    button {display:inline-flex;align-items:center;font:15px system-ui;padding:9px 16px;
      color:var(--st-text-color);background:var(--st-background-color);border:1px solid grey}
    button:first-child {border-radius:8px 0 0 8px} button:last-child {border-radius:0 8px 8px 0}
    [data-variant][data-selected]:is([data-hovered],[data-focus-visible]):not([data-disabled]) {
      background:light-dark(#ffe8e8, #431f23);color:light-dark(#9c2134, #ffb6bc);
    }
  </style>${rows.map((row) => "<div>" + row + "</div>").join("")}
  <script>checks.push(() => {
    for (const row of document.querySelectorAll("section div")) {
      for (const button of [row.firstElementChild, row.lastElementChild]) {
        const style = getComputedStyle(button);
        if (["rgb(156, 33, 52)", "rgb(255, 182, 188)"].includes(style.color) || getComputedStyle(button, "::before").maskImage === "none")
          throw Error("Missing mode color or icon");
      }
    }
    return "navigation";
  });</script></section>`;
}

const fixture = {
  navigation: navigation(),
  play: markup("practice", "table", base),
  assist: markup("entry", "entry", entry),
  manual: markup("practice", "table", manual),
  bids: markup("practice", "table", bids),
  archive: markup("archive", "archive", archive),
  poll: markup("archive", "archive", archive, "poll"),
  review: markup("review", "review", review),
  help: markup("review", "review", review, "help"),
  retry: markup("review", "review", review, "retry"),
  paired: markup("review", "review", review, "paired"),
  answer: markup("review", "review", review, "retry-answer"),
  exchange: markup("review", "review", exchanged, "exchange"),
  marks: markup("review", "review", marked),
};
for (const [file, views] of Object.entries({
  navigation: ["navigation"],
  play: ["play"],
  assist: ["assist"],
  manual: ["manual"],
  bids: ["bids"],
  review: ["review"],
  help: ["help"],
  retry: ["retry"],
  paired: ["paired"],
  answer: ["answer"],
  exchange: ["exchange"],
  marks: ["marks"],
  tables: ["play", "assist"],
  archive: ["archive"],
  poll: ["poll"],
})) {
  write(
    out + "/" + file + ".html",
    `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; script-src 'unsafe-inline';style-src 'unsafe-inline'">
 <style>body{margin:0;padding:12px;background:var(--st-background-color);display:grid;grid-template-columns:minmax(0,1fr);gap:12px;--st-background-color:#fff;--st-text-color:#31333f;color-scheme:light}body.dark{color-scheme:dark;--st-background-color:#0e1117;--st-text-color:#fafafa}</style><body><script>${audit.toString()}
const checks=[];
function check(mode) {
  if (checks.length !== ${views.length}) throw Error("missing component");
  document.body.className=mode;
  return JSON.stringify([mode,document.body.offsetHeight,checks.map(q=>q(mode))]);
}</script>` +
      views.map((v) => fixture[v]).join(""),
  );
}

function audit(parent, mode) {
  const style = parent.querySelector("style");
  if (!parent.querySelector(".qa")) {
    const mock = document.createElement("style");
    mock.className = "qa";
    mock.textContent = style.textContent
      .replaceAll(":hover", ".simulate-hover")
      .replaceAll(":focus-visible", ".simulate-focus");
    parent.append(mock);
  }
  function rgb(s) {
    const n = s.match(/[\d.]+/g).map(Number);
    return n.slice(0, 3).map((c) => (s.startsWith("color(") ? c : c / 255));
  }
  function L(c) {
    return (
      rgb(c)
        .map((n) => (n < 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4))
        .reduce((a, v, i) => a + v * [0.2126, 0.7152, 0.0722][i], 0) + 0.05
    );
  }
  function test(name, a, b, type, limit) {
    const val = Math.max(L(a), L(b)) / Math.min(L(a), L(b));
    if (val < limit) issues.push([name, type, a, b, val.toFixed(2)]);
    low[type] = Math.min(low[type] || 21, val);
    total++;
  }
  const issues = [],
    low = {};
  let total = 0;
  // Use the brightest part of the felt gradient for light text.
  function bg(el) {
    for (; el && el.nodeType === 1; el = el.parentElement) {
      if (el.classList.contains("felt")) return mode === "dark" ? "rgb(21,79,66)" : "rgb(29,98,78)";
      const color = getComputedStyle(el).backgroundColor;
      if (!color.startsWith("rgba(") && color !== "transparent") return color;
    }
    return getComputedStyle(document.body).backgroundColor;
  }
  for (const pseudo of ["", "simulate-hover", "simulate-focus"]) {
    const controls = Array.from(parent.querySelectorAll("button,input,select,summary"));
    if (pseudo) for (let c of controls) c.classList.add(pseudo);
    for (const el of parent.querySelectorAll("*")) {
      if (!el.getBoundingClientRect().width) continue;
      const c = getComputedStyle(el),
        b = bg(el),
        name = el.tagName + "." + el.className.toString().slice(0, 30);
      if (
        el.matches("input,select") ||
        Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim())
      ) {
        test(name, c.color, b, "text", 4.5);
      }
      if (pseudo === "simulate-focus" && controls.includes(el) && !el.disabled) {
        if (c.outlineStyle === "none") issues.push([name, "no focus"]);
        else test(name, c.outlineColor, bg(el.parentElement), "focus", 3);
      }
      if (el.matches(".dot,.series")) test(name, c.color, bg(el.parentElement), "chart", 3);
    }
    if (pseudo) for (let c of controls) c.classList.remove(pseudo);
  }
  if (issues.length || !total) throw Error(JSON.stringify(issues.slice(0, 4)));
  return [total, low];
}
