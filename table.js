// Shared by the live table and replay. Only render the supplied public view.
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const pts = (n, digits = 2) => (Number.isFinite(n) ? (n > 0 ? "+" : "") + n.toFixed(digits) : "—");
const glyph = { H: "♥", C: "♣", D: "♦", S: "♠" };
const suits = { H: "Hearts", C: "Clubs", D: "Diamonds", S: "Spades" };
const ranks = "23456789TJQKA";
const order = (c) => Object.keys(suits).indexOf(c[0]) * 13 + ranks.indexOf(c.slice(1).replace("10", "T"));

function modeTag(manual, session, game) {
  const title = [manual ? "Assist" : "Play"];
  if (session === null) title.push("Unassigned");
  if (Number.isInteger(session)) title.push("Session " + session);
  if (Number.isInteger(game)) title.push("Game " + game);
  return `<span class="wiezen-mode" data-wiezen="${manual ? "manual" : "practice"}">${title.join(" · ")}</span>`;
}

function card(c, style = "", id) {
  const rank = esc(c.slice(1)),
    s = c[0];
  const tag = id == null ? "span" : "button";
  const action = id == null ? "" : ` type="button" data-id="${id}"`;
  return `<${tag} class="card ${style}" data-suit="${s}" aria-label="${rank} of ${suits[s]}"${action}><b>${rank}</b><i>${glyph[s]}</i></${tag}>`;
}

function suitMark(s) {
  return `<span class="suit" data-suit="${s}">${glyph[s]} ${suits[s]}</span>`;
}

function dealInfo(data, bidding, opening) {
  const forced = !bidding && ["Troel", "Troela"].includes(data.contract);
  const suit = bidding ? data.turned?.[0] : data.trump;
  let trump = suit ? suitMark(suit) : "";
  if (bidding && !data.turned) trump = "Unknown";
  else if (forced && opening) trump = card(opening, "mini") + " " + suits[opening[0]];
  else if (forced && !suit) trump = "Set on lead";
  else if (!bidding && data.contract === "Redeal") trump = "—";
  const label = bidding ? "Default trump" : trump ? "Trump" : "";
  let goal = "";
  if (!bidding && Number.isInteger(data.target)) {
    const n = data.target;
    const target = n === 0 ? "No tricks" : n === 1 ? "Exactly 1 trick" : n === 13 ? "All 13 tricks" : `At least ${n} tricks`;
    const side = data.side?.length > 1 && data.independent != null ? (data.independent ? " each" : " together") : "";
    goal = `<span>Declarer goal <b>${target}${side}</b></span>`;
  }
  const turned = data.turned ? card(data.turned, "mini") : "card not recorded";
  return `<span class="deal-info"><span>Turned ${turned}</span><span>${label} <b>${trump || "No trump"}</b></span>${goal}</span>`;
}

// Simultaneous zero- and one-trick bidders play for individual payouts.
function team(data, p) {
  if (!data.side?.length) return "";
  const i = data.side.indexOf(p);
  if (i < 0) return "defense";
  const separate = data.side.length > 1 && data.independent;
  return separate ? "solo" + i : "declarers";
}

// Plain text for both the live board and the replay caption.
function trickWinner(data, winner) {
  const who = data.names[winner] + " won";
  if (!data.side?.length || data.independent == null) return who;
  const declaring = data.side.includes(winner);
  if (data.independent && declaring) return who + " · Individual declarer";
  if (declaring && data.side.length === 1) return who + " · Declarer";
  const members = data.names.filter((_, p) => data.side.includes(p) === declaring);
  return who + (declaring ? " · Declaring team · " : " · Defense · ") + members.join(" + ");
}

// Show the public goal next to the recorded points. Never infer whether
// an individual contract succeeded from a seat's combined payout.
function contractResult(data, won) {
  const { contract, target, side, independent } = data;
  if (!contract || contract === "Redeal") return "";
  const title = `<strong>${esc(contract)}</strong>`;
  if (!side?.length || independent == null || !Number.isInteger(target) ||
      won?.length !== 4 || !won.every(Number.isInteger)) return `<p>${title}</p>`;
  const played = won.reduce((a, b) => a + b, 0);
  const groups = independent ? side.map(p => [p]) : [side];
  const lines = groups.map(seats => {
    const names = seats.map(p => esc(data.names[p])).join(" + ");
    const taken = seats.reduce((sum, p) => sum + won[p], 0);
    const extra = taken - target;
    const made = independent ? extra === 0 : extra >= 0;
    const count = taken + (taken === 1 ? " trick" : " tricks");
    let detail = independent ? `goal exactly ${target}` : `target ${target}`;
    if (!independent && extra > 0) detail += ` · ${extra} overtrick${extra === 1 ? "" : "s"}`;
    if (!independent && extra < 0 && played === 13) detail += ` · ${-extra} short`;
    return `<div>${names} · <b>${made ? "Made" : "Failed"}</b><br>${count} · ${detail}</div>`;
  });
  const early = played < 13 ? `<small>Settled after ${played} of 13 tricks</small>` : "";
  return `<div class="contract-result">${title}${lines.join("")}${early}</div>`;
}

function move(name) {
  if (/^[HCDS](10|[2-9JQKA])$/.test(name)) return card(name, "mini");
  return esc(name).replace(/ (H|C|D|S|NT)$/, (_, s) => " " + (glyph[s] || "· no trump"));
}

function holding(label, cards, { legal, current, best = [] } = {}) {
  const sorted = [...cards].sort((a, b) => order(a) - order(b));
  const html = sorted
    .map((c, i) => {
      const gap = i && sorted[i - 1][0] !== c[0] ? "suit-start " : "";
      const style = legal && !legal.has(c) ? "unavailable" : c === current ? "current" : best.includes(c) ? "best" : "";
      return card(c, gap + style, legal?.get(c));
    })
    .join("");
  return `<div class="holding"><small>${esc(label)}</small><div class="hand">${html}</div></div>`;
}

function otherHand(name, cards) {
  const hand = [...cards].sort((a, b) => order(a) - order(b));
  return `<div class="others"><b>${esc(name)}</b> ${hand.map((c) => card(c, "mini")).join("") || "—"}</div>`;
}

// Seat numbers remain fixed even when a different player leads the trick.
function bidText(name, superseded) {
  return superseded ? `<s title="Superseded bid" aria-label="${esc(name)} · superseded">${move(name)}</s>` : move(name);
}

function exchangeHistory(data) {
  const who = (p) => esc(data.names[p]);
  const facts = (data.refused || []).map(([c, p]) => `${who(p)} refused and kept ${move(c)}.`);
  if (data.exchange) {
    const [card, owner] = data.exchange;
    facts.push(`${who(data.dealer)} received ${move(card)}. ${who(owner)} received ${move(data.turned)}.`);
  }
  return facts.length ? `<p class="note">${facts.join(" ")}</p>` : "";
}

function felt(data, { actor, trick, calls, superseded, won, scores, current, label, action, caption }) {
  const seat = (name, p) => {
    const show = scores
      ? pts(scores[p], 0) + " pts"
      : won
        ? won[p] == null ? "—" : won[p] + (won[p] === 1 ? " trick" : " tricks")
        : bidText(calls.get(p) ?? "—", superseded?.has(p));
    return `<span class="seat p${p} ${p === actor ? "active" : ""}" data-team="${won || scores ? team(data, p) : ""}"><b title="${esc(name)}">${esc(name)}${data.dealer === p ? '<sup title="Dealer">D</sup>' : ""}</b><span>${show}</span></span>`;
  };
  const center = trick.length
    ? trick
        .map(([p, c]) => `<div class="played p${p}">${card(c, p === current ? "current" : "")}</div>`)
        .join("")
    : `<div class="call">${esc(label)}<strong>${move(action)}</strong></div>`;
  let footer = `<div class="caption">${esc(caption || "Dealer · " + data.names[data.dealer])}</div>`;
  if ((won || scores) && data.side?.length) {
    const separate = team(data, data.side[0]) !== "declarers";
    const names = data.side.map((p) =>
      separate ? `<span data-team="${team(data, p)}">${esc(data.names[p])}</span>` : esc(data.names[p]),
    );
    const title = separate ? "Playing separately" : data.side.length === 1 ? "Declarer" : data.independent == null ? "Declarers" : "Declaring team";
    const legend = `<span data-team="${separate ? "" : "declarers"}">${title} · ${names.join(data.independent === false ? " + " : ", ")}</span><span data-team="defense">Defense</span>`;
    footer = `<div class="teams">${legend}</div>` + (caption ? footer : "");
  }
  return `<div class="felt"><div class="layout">${data.names.map(seat).join("")}${center}</div>${footer}</div>`;
}

// A server echo replaces the buttons. Keep focus only on the same picker.
function pickerFocus(root, token) {
  const active = root.pickerToken === token && root.getRootNode().activeElement;
  const id = active && root.contains(active) && active.dataset.id;
  root.pickerToken = token;
  return (target = id) => {
    if (target) root.querySelector(`.record-cards button[data-id="${target}"]`)?.focus({preventScroll:true});
  };
}

// Keep rank positions fixed while unavailable cards disappear.
function cardRows(actions, { picked = new Set(), locked, held } = {}) {
  return '<div class="record-cards">' + Object.keys(suits).map((s) => {
    const cells = [...ranks].map((r) => {
      const c = s + (r === "T" ? "10" : r);
      if (!actions.has(c)) {
        return held?.has(c) ? card(c, "unavailable") : '<span class="space"></span>';
      }
      const selected = picked.has(c);
      return card(c, selected ? "selected" : "", c === locked ? undefined : actions.get(c));
    });
    return `<div class="suit-row" data-suit="${s}" role="group" aria-label="${suits[s]}"><b class="suit" aria-hidden="true">${glyph[s]}</b>${cells.join("")}</div>`;
  }).join("") + "</div>";
}
