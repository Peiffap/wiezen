export default function ({ parentElement, data: g, setTriggerValue }) {
  const root = parentElement.querySelector("#table");
  const done = g.phase === "Done";
  const playing = g.phase === "Play";
  const bidding = g.phase === "Auction";
  const yourTurn = g.actor === 0;
  const names = g.names.map(esc);
  const completed = g.records.length - (g.records.length % 4);
  const trick = g.records.slice(done ? -4 : completed);
  const legal = new Map(g.menu.filter(([id]) => id < 52).map(([id, c]) => [c, id]));
  const button = (id, name, style = "") =>
    `<button type="button" class="${style}" data-id="${id}">${name}</button>`;
  const bid = (name, suit) => (suit ? name + " " + suit : name === "Solo" ? "Solo NT" : name);
  const last = g.bids.filter(([, name]) => name !== "Pass").at(-1);
  const title =
    { Auction: "Bidding", Alone: "Unjoined Vraag", Exchange: "Card exchange" }[g.phase] ?? g.contract;
  const stage = playing
    ? `Trick ${1 + completed / 4} of 13`
    : done
      ? "Deal complete"
      : bidding
        ? `Bid ${g.bids.length + 1}`
        : title;

  function surface() {
    const calls = new Map(g.bids.map(([p, name, suit]) => [p, bid(name, suit)]));
    if (g.declaration) {
      const [kind, p] = g.declaration;
      if (!calls.has(p)) calls.set(p, kind);
    }
    let label = "Opening bid",
      action = g.names[g.actor],
      caption;
    if (playing) {
      label = "On lead";
    } else if (done) {
      label = "Final score";
      action = g.contract;
    } else if (g.phase === "Exchange") {
      label = "Card exchange";
      action = g.pending || g.turned;
    } else if (g.phase === "Alone") {
      label = "Unjoined Vraag";
      caption = "Three passes · play alone or redeal";
    } else if (last || g.declaration) {
      label = last ? "Standing bid" : "Declaration";
      action = last ? bid(last[1], last[2]) : g.declaration[0];
      if (g.declaration) caption = g.names[g.declaration[1]] + " · " + g.declaration[0];
    }
    let html = felt(g, {
      actor: g.actor,
      calls,
      trick,
      current: trick.at(-1)?.[0],
      won: playing ? g.won : null,
      scores: g.scores,
      label,
      action,
      caption,
    });
    if (done) return html;
    const choosing = playing && yourTurn;
    const visible = choosing ? g.hand.filter((c) => legal.has(c)) : g.hand;
    const limited = visible.length < g.hand.length;
    html += holding(limited ? "Your legal cards" : "Your hand", visible, { legal: choosing ? legal : null });
    if (limited)
      html += `<details><summary>View all ${g.hand.length} cards</summary>${holding("Your hand", g.hand)}</details>`;
    for (const [p, cards] of Object.entries(g.open ?? {})) {
      if (p !== "0") html += otherHand(g.names[p], cards);
    }
    if (completed) {
      const previous = g.records.slice(completed - 4, completed);
      const winner = trick.length ? trick[0][0] : g.leader;
      html += `<div class="last"><small>Last trick · ${names[winner]} won</small>${previous
        .map(([p, c]) => `<span>${names[p]} ${card(c, "mini")}</span>`)
        .join("")}</div>`;
    }
    return html;
  }

  function controls() {
    const groups = new Map();
    for (const item of g.menu) {
      const [id, name] = item;
      if (id < 52) continue;
      if (!groups.has(name)) groups.set(name, []);
      groups.get(name).push(item);
    }
    let menu = "",
      pickers = "";
    for (const [name, opts] of groups) {
      if (opts.length === 1) {
        const [id, label, suit] = opts[0];
        menu += button(
          id,
          move(bid(label, suit)),
          ["Vraag", "Meegaan", "Play alone"].includes(label) ? "primary" : "",
        );
      } else {
        const suitIndex = (s) => (s ? Object.keys(suits).indexOf(s) : 4);
        const key = esc(name);
        menu += `<button type="button" data-open="${key}" aria-expanded="false">${key} ▾</button>`;
        opts.sort((a, b) => suitIndex(a[2]) - suitIndex(b[2]));
        pickers += `<div hidden class="picker" data-for="${key}"><strong>${key}</strong>${opts
          .map(([id, , s]) => button(id, s ? glyph[s] + " " + suits[s] : "No trump"))
          .join("")}</div>`;
      }
    }
    let html = menu ? `<div class="menu">${menu}</div>${pickers}` : "";
    if (g.phase === "Exchange" && legal.size)
      html += `<details class="request"><summary>Request a card</summary>${holding("Available requests", legal.keys(), { legal })}</details>`;
    return html;
  }

  function panel() {
    let html;
    if (done) {
      const result =
        g.contract === "Redeal" ? "No points this deal" : "You scored " + pts(g.scores[0], 0) + " this deal";
      html = `<small>Final settlement</small><h2>${result}</h2>`;
      if (trick.length) html += `<p>Final trick · ${names[g.leader]} won</p>`;
      html += button("next", "Next deal →", "primary");
    } else {
      const player = names[g.actor];
      let prompt = {
        Auction: "Choose a bid",
        Alone: "Play alone or pass?",
        Exchange: "Keep or exchange?",
        Play: trick.length ? "Play a card" : "Lead a card",
      }[g.phase];
      if (g.pending) prompt = "Accept the exchange?";
      if (!yourTurn)
        prompt = g.manual ? `Record ${player}’s ${playing ? "card" : "bid"}` : `${player} is thinking…`;
      html = `<div class="summary" aria-live="polite"><span class="badge">${yourTurn ? "Your turn" : player}</span> ${stage}</div><h2>${prompt}</h2>`;
      if (g.pending)
        html += `<p>${names[g.dealer]} offers ${move(g.turned)} for your ${move(g.pending)}.</p>`;
      if (playing && yourTurn)
        html += `<p>${legal.size === 1 ? "Only one legal card." : "Select a legal card from your hand."}</p>`;
      if (playing && g.manual && !yourTurn) html += "<p>Enter the card below the table.</p>";
      html += controls();
    }
    html += `<table><thead><tr><th>Seat</th><th>Tricks</th>${done ? "<th>Deal</th>" : ""}<th>Total</th></tr></thead><tbody>`;
    html += names
      .map((name, p) => {
        const delta = g.scores?.[p] ?? 0;
        const player = g.picks?.[p - 1];
        const details = player
          ? `<small title="${esc(player[0])}">${esc(player[0].split(" · ").slice(0, 2).join(" · "))} · ${player[1] / 1000}s / ${player[2] / 1000}s</small>`
          : "";
        return `<tr class="${g.actor === p ? "chosen" : ""}"><td>${name}${details}</td><td>${g.won[p]}</td>${done ? `<td>${pts(delta, 0)}</td>` : ""}<td>${pts(g.totals[p] + delta, 0)}</td></tr>`;
      })
      .join("");
    return html + "</tbody></table>";
  }

  function history() {
    const entry = (p, action) =>
      `<span class="entry ${p === 0 ? "mine" : ""}"><small>${names[p]}</small> ${move(action)}</span>`;
    let html = "<strong>Bidding</strong>";
    if (g.declaration) html += entry(g.declaration[1], g.declaration[0]);
    for (const [p, name, suit] of g.bids) html += entry(p, bid(name, suit));
    if (g.bids.length === 0) html += `<small>${names[(g.dealer + 1) % 4]} opens</small>`;
    if (g.refused.length || g.exchange) html += "<strong>Exchange</strong>";
    for (const [c, p] of g.refused) html += entry(p, "Refused " + c);
    if (g.exchange) html += entry(g.dealer, "Received " + g.exchange[0] + " from " + g.names[g.exchange[1]]);
    g.records.forEach(([p, c], i) => {
      if (i % 4 === 0) html += `<strong>Trick ${1 + i / 4}</strong>`;
      html += entry(p, c);
    });
    return `<section class="moves"><small>Move list</small><div class="moveset">${html}</div></section>`;
  }

  root.innerHTML = `<header><div><h1>${esc(title)} <span>Deal ${g.number}</span></h1>Turned ${card(g.turned, "mini")}</div>
    <span class="badge">${g.manual ? "Assistant" : "Practice"}</span></header>
    <p class="note">${playing && trick.length ? "Led by " + names[trick[0][0]] + " · " + suits[trick[0][1][0]] : done ? "Final settlement" : g.actor === 0 ? "Your turn" : names[g.actor] + " to act"}</p>
    <div class="workspace"><main>${surface()}</main><aside>${panel()}</aside></div>${history()}`;
  const list = root.querySelector?.(".moveset");
  if (list) list.scrollTop = list.scrollHeight;
  let sent = false;
  root.onclick = (e) => {
    const button = e.target.closest("button");
    if (!button || sent) return;
    if (button.dataset.open) {
      const opened = button.getAttribute("aria-expanded") !== "true";
      root
        .querySelectorAll("[data-open]")
        .forEach((b) => b.setAttribute("aria-expanded", String(b === button && opened)));
      root
        .querySelectorAll("[data-for]")
        .forEach((p) => (p.hidden = !opened || p.dataset.for !== button.dataset.open));
      return;
    }
    sent = true;
    button.classList.add("picked");
    setTriggerValue("move", { token: g.token, action: button.dataset.id });
  };
}
