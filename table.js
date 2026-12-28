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

function card(c, style = "", id) {
  const rank = esc(c.slice(1)),
    s = c[0];
  const tag = id == null ? "span" : "button";
  const action = id == null ? "" : ` type="button" data-id="${id}"`;
  return `<${tag} class="card ${"HD".includes(s) ? "red" : ""} ${style}" aria-label="${rank} of ${suits[s]}"${action}><b>${rank}</b><i>${glyph[s]}</i></${tag}>`;
}

function move(name) {
  if (/^[HCDS](10|[2-9JQKA])$/.test(name)) return card(name, "mini");
  return esc(name).replace(/ (H|C|D|S|NT)$/, (_, s) => " " + (glyph[s] || "· no trump"));
}

function holding(label, cards, { legal, current, best } = {}) {
  const sorted = [...cards].sort((a, b) => order(a) - order(b));
  const html = sorted
    .map((c, i) => {
      const gap = i && sorted[i - 1][0] !== c[0] ? "suit-start " : "";
      const style = c === current ? "current" : c === best ? "best" : "";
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
function felt(data, { actor, trick, calls, won, scores, current, label, action, caption }) {
  const seat = (name, p) => {
    const show = scores
      ? pts(scores[p], 0) + " pts"
      : won
        ? won[p] + (won[p] === 1 ? " trick" : " tricks")
        : move(calls.get(p) ?? "—");
    return `<span class="seat p${p} ${p === actor ? "active" : ""}"><b title="${esc(name)}">${esc(name)}${data.dealer === p ? '<sup title="Dealer">D</sup>' : ""}</b><span>${show}</span></span>`;
  };
  const center = trick.length
    ? trick
        .map(([p, c]) => `<div class="played p${p}">${card(c, p === current ? "current" : "")}</div>`)
        .join("")
    : `<div class="call">${esc(label)}<strong>${move(action)}</strong></div>`;
  if (!caption && data.side?.length) {
    const trump = data.trump
      ? suits[data.trump]
      : data.contract === "Troel"
        ? "Trump set by opening lead"
        : "No trump";
    caption = [data.side.map((p) => data.names[p]).join(" + "), data.contract, trump].join(" · ");
  }
  return `<div class="felt"><div class="layout">${data.names.map(seat).join("")}${center}</div><div class="caption">${esc(caption || "Dealer · " + data.names[data.dealer])}</div></div>`;
}
