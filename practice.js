export default function ({ parentElement, data, setTriggerValue }) {
  const root = parentElement.querySelector("#table");
  // Changing a clock can assign the first session ID without changing the turn.
  // Leave the focused card, open bid picker or exchange request in place.
  const { session_id, ...g } = data;
  const snapshot = JSON.stringify(g);
  const badge = modeTag(g.manual, session_id ?? undefined);
  root.trigger = setTriggerValue;
  if (root.snapshot === snapshot && root.firstElementChild) {
    if (root.badge !== badge) {
      root.querySelector(".wiezen-mode").outerHTML = badge;
      root.badge = badge;
    }
    return;
  }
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
    ? `Trick ${1 + g.won.reduce((a, b) => a + b, 0)} of 13`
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
    const superseded = new Set();
    if (g.standing?.length && (bidding || g.phase === "Alone")) {
      // The first current bidder opens the round. Joins and matches keep its passes.
      const latest = new Map(g.bids.map(([seat], i) => [seat, i]));
      const start = Math.min(...g.standing.map(seat => latest.get(seat)));
      for (const seat of calls.keys()) {
        if ((latest.get(seat) ?? -1) < start) superseded.add(seat);
      }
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
      calls, superseded,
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
    if (!g.manual || !choosing) {
      const limited = choosing && legal.size < g.hand.length;
      const label = limited ? "Your hand · Select a highlighted card" : "Your hand";
      html += holding(g.manual ? label + " · " + g.hand.length + " left" : label, g.hand, {
        legal: choosing ? legal : null,
      });
    }
    for (const [p, cards] of Object.entries(g.known ?? g.open ?? {})) {
      if (p === "0") continue;
      if (g.known) {
        if (cards.length) html += otherHand(`${g.names[p]} · ${cards.length} of ${g.left[p]} known`, cards);
      } else html += otherHand(g.names[p], cards);
    }
    if (completed) {
      const previous = g.records.slice(completed - 4, completed);
      const winner = trick.length ? trick[0][0] : g.leader;
      html += `<div class="last"><small>Last trick · ${esc(trickWinner(g, winner))}</small>${previous
        .map(([p, c]) => `<span data-team="${team(g, p)}">${names[p]} ${card(c, "mini")}</span>`)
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
          .map(([id, , s]) => button(id, s ? suitMark(s) : "No trump"))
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
      html = `<small>Final settlement</small><h2>${result}</h2>${contractResult(g, g.won)}`;
      if (trick.length) html += `<p>Final trick · ${esc(trickWinner(g, g.leader))}</p>`;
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
        prompt = g.manual ? `Record ${player}’s ${playing ? "card" : g.phase === "Alone" ? "decision" : "bid"}` : `${player} is thinking…`;
      html = `<div class="summary" aria-live="polite"><span class="badge">${yourTurn ? "Your turn" : player}</span> ${stage}</div><h2>${prompt}</h2>`;
      if (g.pending)
        html += `<p>${names[g.dealer]} offers ${move(g.turned)} for your ${move(g.pending)}.</p>`;
      else if (g.phase === "Exchange" && yourTurn)
        html += `<p>Closed Miserie · keep ${move(g.turned)} or offer it for any card outside your hand. Only a co-declarer can refuse.</p>`;
      if (g.phase === "Exchange" && g.pending)
        html += "<p>You can refuse because you also declared Miserie. Your card then becomes public.</p>";
      if (g.phase === "Exchange" && yourTurn && !g.pending && g.refused?.length)
        html += "<p>Choose another card, keep the turned card or withdraw. The other declarers continue.</p>";
      if (playing && yourTurn && legal.size === 1) html += "<p>Only one legal card.</p>";
      if (playing && g.manual) {
        const label = yourTurn ? "legal" : "possible";
        html += `<p class="note">${legal.size} ${label} · ${g.left?.[g.actor] ?? 13} left in hand</p>`;
        html += cardRows(legal, { held: yourTurn ? new Set(g.hand) : null });
      }
      html += controls();
    }
    html += exchangeHistory(g);
    html += `<table><thead><tr><th>Seat</th><th>Tricks</th>${done ? "<th>Deal</th>" : ""}<th>Total</th></tr></thead><tbody>`;
    html += names
      .map((name, p) => {
        const delta = g.scores?.[p] ?? 0;
        const player = g.picks?.[p - 1];
        const details = player
          ? `<small title="${esc(player[0])}">${esc(player[0].split(" · ").slice(0, 2).join(" · "))} · ${player[1] / 1000}s card · ${player[2] / 1000}s bid</small>`
          : "";
        return `<tr class="${g.actor === p ? "chosen" : ""}"><td data-team="${team(g, p)}">${name}${details}</td><td>${g.won[p]}</td>${done ? `<td>${pts(delta, 0)}</td>` : ""}<td>${pts(g.totals[p] + delta, 0)}</td></tr>`;
      })
      .join("");
    return html + "</tbody></table>";
  }

  const restoreFocus = g.manual && playing ? pickerFocus(root, g.token) : null;
  root.innerHTML = `<header><div><h1>${esc(title)} <span>Deal ${g.number}</span></h1>${dealInfo(g, bidding || g.phase === "Alone", g.trump_card)}</div>
    ${badge}</header>
    <p class="note">${playing && trick.length ? "Led by " + names[trick[0][0]] + " · " + suits[trick[0][1][0]] : done ? "Final settlement" : g.actor === 0 ? "Your turn" : names[g.actor] + " to act"}</p>
    <div class="workspace"><main>${surface()}</main><aside>${panel()}</aside></div>`;
  restoreFocus?.();
  root.snapshot = snapshot;
  root.badge = badge;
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
    root.snapshot = null; // A rejected move can return the same position for retry.
    button.classList.add("picked");
    root.trigger("move", { token: g.token, action: button.dataset.id });
  };
}
