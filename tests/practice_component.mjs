// Exercise the component's rendering and event protocol without a browser.
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";

const source = ["table", "practice"]
  .map((name) => readFileSync(new URL(`../${name}.js`, import.meta.url), "utf8"))
  .join("\n");
const { default: render } = await import(
  "data:text/javascript;base64," + Buffer.from(source).toString("base64")
);

function fixture(values) {
  const root = {},
    events = [];
  const data = {
    token: "table-1",
    actor: 0,
    phase: "Auction",
    number: 1,
    turned: "H7",
    dealer: 3,
    names: ["You", "Left", "Across", "Right"],
    totals: [0, 0, 0, 0],
    picks: Array(3).fill(["Rust · full rollouts", 250, 1500]),
    hand: ["H3", "HA", "C8", "D10", "S2"],
    menu: [],
    records: [],
    bids: [],
    refused: [],
    won: [0, 0, 0, 0],
    ...values,
  };
  render({
    parentElement: { querySelector: () => root },
    data,
    setTriggerValue: (key, value) => events.push([key, value]),
  });
  return { root, data, events, html: root.innerHTML };
}

test("unchanged tables keep their controls but use the latest trigger and allow rejected moves to retry", () => {
  for (const manual of [false, true]) {
    const { root, events, data } = fixture({ manual, menu: [[52, "Pass", null]] });
    root.firstElementChild = {};
    const latest = [];
    const echo = (changes = {}) => render({
      parentElement: { querySelector: () => root },
      data: { ...structuredClone(data), ...changes },
      setTriggerValue: (key, value) => latest.push([key, value]),
    });
    let markup = root.innerHTML, replacements = 0;
    Object.defineProperty(root, "innerHTML", {
      get: () => markup,
      set(value) { markup = value; replacements++; },
    });
    echo();
    assert.equal(replacements, 0);
    const button = { dataset: { id: "52" }, classList: { add() {} } };
    const click = () => root.onclick({ target: { closest: () => button } });
    click();
    click();
    assert.deepEqual(events, []);
    assert.deepEqual(latest, [["move", { token: "table-1", action: "52" }]]);
    echo();
    click();
    assert.equal(latest.length, 2);
    echo();
    echo({ menu: [[53, "Vraag", "H"]] });
    assert.match(root.innerHTML, /data-id="53"/);
    assert.doesNotMatch(root.innerHTML, /data-id="52"/);
  }
});

test("suit order and actual legal bid options", () => {
  const { html } = fixture({
    menu: [
      [52, "Pass", null],
      [53, "Vraag", "H"],
      [56, "Abondance 9", "H"],
      [57, "Abondance 9", "C"],
    ],
  });
  assert.match(html, /Abondance 9 ▾/);
  assert.match(html, /data-id="53"/);
  assert.doesNotMatch(html, /Piccolo|data-id="58"/);
  assert.match(html, /3 of Hearts.*A of Hearts.*8 of Clubs.*10 of Diamonds.*2 of Spades/);
});

test("only legal cards produce moves and a double click sends one event", () => {
  const { root, events, html } = fixture({
    phase: "Play",
    contract: "Vraag + meegaan",
    independent: false,
    side: [1, 3],
    trump: "H",
    records: [[3, "C7"]],
    menu: [[19, "C8", null]],
  });
  assert.equal((html.match(/<button /g) || []).length, 1);
  assert.match(html, /<button [^>]*aria-label="8 of Clubs"[^>]*data-id="19"/);
  const event = { target: { closest: () => ({ dataset: { id: "19" }, classList: { add() {} } }) } };
  root.onclick(event);
  root.onclick(event);
  assert.deepEqual(events, [["move", { token: "table-1", action: "19" }]]);
});

test("show the final trick and apply the score exactly once", () => {
  const { html } = fixture({
    phase: "Done",
    actor: null,
    contract: "Solo",
    records: [
      [3, "C7"],
      [0, "C8"],
      [1, "C9"],
      [2, "C10"],
    ],
    leader: 2,
    scores: [-60, 20, 20, 20],
  });
  assert.match(html, /Final trick.*Across/);
  assert.match(html, /You scored -60 this deal/);
  assert.match(html, /Next deal/);
});

test("manual play uses the same legal menu and escapes names", () => {
  const { html } = fixture({
    manual: true,
    actor: 2,
    picks: null,
    names: ["A", "B", "<b>Ace</b>", "D"],
    menu: [
      [52, "Pass", null],
      [53, "Vraag", "H"],
    ],
  });
  assert.match(html, /Record &lt;b&gt;Ace&lt;\/b&gt;’s bid/);
  assert.match(html, /data-id="53"/);
  assert.doesNotMatch(html, /<b>Ace<\/b>|thinking…/);
});

test("the seats stay fixed when the right player leads", () => {
  const { html } = fixture({
    actor: 2,
    phase: "Play",
    leader: 3,
    contract: "Piccolo",
    side: [1],
    records: [
      [3, "C7"],
      [0, "C8"],
      [1, "C9"],
    ],
  });
  assert.match(html, /class="seat p2 active"/);
  assert.match(html, /class="played p3".*7 of Clubs/);
  assert.match(html, /class="played p0".*8 of Clubs/);
  assert.match(html, /class="played p1".*9 of Clubs/);
  assert.doesNotMatch(html, /class="played p2"|data-id=/);
});

test("show public hands, the previous trick and both unjoined options", () => {
  const { html } = fixture({
    phase: "Play",
    contract: "Miserie op tafel",
    side: [1],
    leader: 0,
    open: { 1: ["DA", "H5"] },
    records: [
      [0, "C8"],
      [1, "C2"],
      [2, "C3"],
      [3, "C4"],
    ],
    menu: [[8, "S2", null]],
  });
  assert.match(html, /Last trick · You won/);
  assert.match(html, /class="others".*5 of Hearts.*A of Diamonds/);
  assert.doesNotMatch(html, /class="played p/);
  const alone = fixture({
    phase: "Alone",
    menu: [
      [80, "Play alone", null],
      [81, "Pass & redeal", null],
    ],
  });
  assert.match(alone.html, /data-id="80".*data-id="81"/);
});

test("exchange requests are separate from the human hand", () => {
  const { html } = fixture({
    phase: "Exchange",
    menu: [
      [4, "H6", null],
      [82, "Keep turned card", null],
    ],
  });
  assert.match(html, /Request a card.*6 of Hearts.*data-id="4"/);
  assert.doesNotMatch(html.split("</main>")[0], /data-id=/);
});

test("teams, suit marks and trump stay visible without a live move list", () => {
  const { html } = fixture({
    phase: "Play",
    contract: "Vraag + meegaan",
    independent: false,
    side: [1, 3],
    trump: "H",
    actor: 2,
    won: [3, 0, 1, 1],
    leader: 1,
    records: [
      [0, "C3"],
      [1, "CK"],
      [2, "C2"],
      [3, "C4"],
      [1, "S5"],
    ],
  });
  assert.match(html, /Turned .*7 of Hearts.*Trump .*♥ Hearts/);
  assert.match(html, /Trick 6 of 13/);
  assert.match(html, /Last trick · Left won/);
  assert.match(html, /Declaring team · Left \+ Right/);
  assert.match(html, /seat p1 [^"]*" data-team="declarers"/);
  assert.match(html, /seat p2 active" data-team="defense"/);
  for (const suit of "HCDS") assert.ok(html.includes('data-suit="' + suit + '"'));
  assert.doesNotMatch(html, /Move list|moveset/);
  assert.doesNotMatch(fixture({}).html, /Move list|moveset|Declaring team/);
});

test("offline records keep their saved goal without guessing how declarers scored", () => {
  const { html } = fixture({ phase: "Play", contract: "Piccolo", target: 1, independent: null, side: [0, 2] });
  assert.match(html, /Exactly 1 trick/);
  assert.match(html, /Declarers · You, Across/);
  assert.doesNotMatch(html, /Declaring team|Playing separately| each| together|data-team="solo/);
});

test("independent bidders are distinct and Troel retains the trump-setting card", () => {
  const { html } = fixture({ phase: "Play", contract: "Piccolo", independent: true, side: [0, 2] });
  assert.match(html, /Playing separately · .*You.*, .*Across/);
  assert.match(html, /data-team="solo0"/);
  assert.match(html, /data-team="solo1"/);
  assert.match(html, /No trump/);
  const troel = { phase: "Play", contract: "Troel", side: [1, 2] };
  assert.match(fixture(troel).html, /Set on lead/);
  assert.match(fixture({ ...troel, trump: "D", trump_card: "DA" }).html, /Trump .*A of Diamonds.*Diamonds/);
});

test("following suit keeps the full hand visible and only enables legal cards", () => {
  const { html } = fixture({
    phase: "Play", contract: "Miserie", records: [[3, "C7"]], menu: [[19, "C8", null]],
  });
  assert.match(html, /unavailable.*3 of Hearts/);
  assert.match(html, /data-id="19"/);
  assert.doesNotMatch(html, /View all|record-cards/);
  assert.equal((html.match(/data-id=/g) || []).length, 1);
});

test("only manual opponent entry offers a picker and sends a single public choice", () => {
  const state = {
    phase: "Play", contract: "Miserie", actor: 2,
    menu: [[34, "D10", null], [22, "CJ", null], [13, "C2", null]],
  };
  assert.doesNotMatch(fixture(state).html, /record-cards|data-id=/);
  const { html, root, events } = fixture({ ...state, manual: true });
  assert.match(html, /record-cards.*2 of Clubs.*J of Clubs.*10 of Diamonds/s);
  assert.doesNotMatch(html.split("</main>")[0], /data-id=/);
  assert.equal((html.match(/data-id=/g) || []).length, 3);
  const event = { target: { closest: () => ({ dataset: { id: "13" }, classList: { add() {} } }) } };
  root.onclick(event);
  root.onclick(event);
  assert.deepEqual(events, [["move", { token: "table-1", action: "13" }]]);
});

test("the public contract goal distinguishes separate and combined targets and stays out of bidding", () => {
  const values = { side: [1, 2], target: 1, independent: true, contract: "Piccolo" };
  assert.doesNotMatch(fixture(values).html, /Declarer goal/);
  assert.match(fixture({ ...values, phase: "Play" }).html, /Exactly 1 trick each/);
  const partnership = { ...values, phase: "Play", target: 8, independent: false, contract: "Troel" };
  assert.match(fixture(partnership).html, /At least 8 tricks together/);
});

test("Assist shows every actor's remaining choices in suit rows and separates known cards", () => {
  const {html} = fixture({
    manual: true, phase: "Play", actor: 0, contract: "Miserie",
    menu: [[8,"H10",null],[0,"H2",null]], hand:["C5","H10","H2"],
    known: [[],["CJ"],[],["SA"]], left:[3,3,3,3]
  });
  const grid = html.split('class="record-cards"')[1];
  assert.equal((grid.match(/class="suit-row"/g) || []).length,4);
  assert.match(grid, /2 of Hearts.*10 of Hearts/);
  assert.match(grid, /<span class="card unavailable"[^>]+5 of Clubs/);
  assert.doesNotMatch(grid, /J of Clubs|A of Spades/);
  assert.equal((html.match(/data-id=/g) || []).length, 2);
  assert.match(html,/Left · 1 of 3 known.*J of Clubs/);
  assert.match(html,/Right · 1 of 3 known.*A of Spades/);
});

test("both live tables keep the high card selectable when two ranks share a search", () => {
  for (const manual of [true, false]) {
    const { html, root, events } = fixture({
      manual, phase: "Play", contract: "Piccolo",
      hand: ["H3", "H5", "CA"], menu: [[1, "H3", null], [3, "H5", null]],
      records: [[1, "C6"], [2, "C3"], [3, "H4"], [0, "C4"], [1, "H6"], [2, "H7"], [3, "H9"]],
    });
    assert.match(html, /3 of Hearts"[^>]*data-id="1".*5 of Hearts"[^>]*data-id="3"/s);
    assert.match(html, /unavailable[^>]*A of Clubs/);
    const button = { dataset: { id: "3" }, classList: { add() {} } };
    root.onclick({ target: { closest: () => button } });
    assert.deepEqual(events, [["move", { token: "table-1", action: "3" }]]);
  }
});

test("the live badge names the table and keeps session identity separate from the deal", () => {
  const play = fixture({ session_id: 12, number: 2 });
  assert.match(play.html, /data-wiezen="practice">Play · Session 12</);
  assert.match(play.html, /Deal 2/);
  const assist = fixture({ manual: true, session_id: 14, number: 2 });
  assert.match(assist.html, /data-wiezen="manual">Assist · Session 14</);
});

test("the trick taker and the declaring partnership can be on opposite teams", () => {
  const values = {
    phase: "Done", actor: null, contract: "Vraag + meegaan",
    independent: false, target: 8, side: [0, 2], leader: 1,
    records: [[0,"C3"], [1,"CA"], [2,"C4"], [3,"C5"]],
    scores: [4,-4,4,-4], won: [6,2,4,1],
  };
  const { html } = fixture(values);
  assert.match(html, /Final trick · Left won · Defense · Left \+ Right/);
  assert.match(html, /Vraag \+ meegaan<\/strong><div>You \+ Across · <b>Made/);
  assert.match(html, /10 tricks · target 8 · 2 overtricks/);
  assert.match(html, /You scored \+4 this deal/);
  const lost = fixture({ ...values, leader: 2, won: [4,4,2,3], scores: [-8,8,-8,8] }).html;
  assert.match(lost, /Across won · Declaring team · You \+ Across/);
  assert.match(lost, /Failed.*6 tricks · target 8 · 2 short/);
  assert.doesNotMatch(lost, /overtrick/);
  const live = fixture({ ...values, phase:"Play", actor: 2, leader: 2, scores:null, won:[0,0,1,0] }).html;
  assert.match(live, /Last trick · Across won · Declaring team · You \+ Across/);
  assert.doesNotMatch(live, /contract-result/);
});

test("show actual tricks only for early settlement and separate exact goals", () => {
  const done = { phase: "Done", actor:null, scores:[3,-1,-1,-1], side:[0], independent:false };
  const alone = fixture({ ...done, contract:"Vraag alleen", target:5, won:[6,2,2,3] }).html;
  assert.match(alone, /6 tricks · target 5 · 1 overtrick</);
  const early = fixture({ ...done, contract:"Abondance 9", target:9, won:[9,0,0,1] }).html;
  assert.match(early, /Made.*9 tricks · target 9.*Settled after 10 of 13/);
  const exact = fixture({
    ...done, contract:"Piccolo", side:[0,1], independent:true, target:1,
    won:[1,2,7,3], scores:[16,-16,0,0],
  }).html;
  assert.match(exact, /You · <b>Made<\/b><br>1 trick · goal exactly 1/);
  assert.match(exact, /Left · <b>Failed<\/b><br>2 tricks · goal exactly 1/);
  assert.doesNotMatch(exact, /overtrick|together/);
  assert.doesNotMatch(fixture({ ...done, contract:"Redeal", side:[],scores:[0,0,0,0] }).html, /contract-result/);
});

test("only displaced bids are crossed out on either live table", () => {
  for (const manual of [true,false]) {
    const { html } = fixture({manual, bids:[[1,"Vraag"],[2,"Pass"],[3,"Piccolo"],[0,"Piccolo"]],standing:[3,0]});
    assert.match(html, /<s title="Superseded bid"[^>]*>Vraag<\/s>/);
    assert.match(html, /aria-label="Pass · superseded"/);
    assert.doesNotMatch(html, /aria-label="Piccolo · superseded"/);
    const joined = fixture({manual,bids:[[1,"Vraag"],[2,"Meegaan"]],standing:[1,2]});
    assert.doesNotMatch(joined.html, /Superseded bid/);
  }
});

test("passes expire at the start of the standing group, even after re-entry", () => {
  for (const manual of [true, false]) {
    const table = (bids, standing) => fixture({ manual, bids, standing }).html;
    const pass = /aria-label="Pass · superseded"/g;
    const bids = [[0, "Pass"], [1, "Vraag"], [2, "Pass"], [3, "Meegaan"]];
    assert.doesNotMatch(table(bids.slice(0, 1), []), pass);
    assert.equal(table(bids.slice(0, 2), [1]).match(pass).length, 1);
    assert.equal(table(bids, [1, 3]).match(pass).length, 1);
    // Seat 0 now raises. Its opening pass is no longer on the table.
    bids.push([0, "Piccolo"]);
    const raised = table(bids, [0]);
    assert.equal(raised.match(pass).length, 1);
    assert.match(raised, /Vraag · superseded/);
    assert.match(raised, /Meegaan · superseded/);
    assert.doesNotMatch(table([[0, "Piccolo"], [1, "Pass"], [2, "Piccolo"]], [0, 2]), pass);
  }
});

test("show both public destinations and refused ownership", () => {
  const {html} = fixture({phase:"Play",refused:[["D4",1]],exchange:["C3",2],contract:"Miserie"});
  assert.match(html,/Left refused and kept/);
  assert.match(html,/Right received/);
  assert.match(html,/Across received/);
});
