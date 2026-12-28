export default function ({ parentElement, data: g, setTriggerValue }) {
  const root = parentElement.querySelector("#table");
  const glyph = { H: "♥", C: "♣", D: "♦", S: "♠" };
  const suits = { H: "Hearts", C: "Clubs", D: "Diamonds", S: "Spades" };
  const order = Object.keys(suits);
  const esc = (text) =>
    String(text)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  const pts = (n) => (n > 0 ? "+" + n : String(n));
  const icon = (s) => (s ? '<b class="suit ' + s + '">' + glyph[s] + "</b>" : "");
  const mini = (c) => '<span class="mini">' + c.slice(1) + icon(c[0]) + "</span>";
  const bid = (label, s) => label + (s ? " " + icon(s) : label === "Solo" ? " · no trump" : "");
  const names = g.names.map(esc);
  const turn = g.actor === 0;
  const done = g.phase === "Done";
  const playing = g.phase === "Play";
  const bidding = g.phase === "Auction";
  const trick = g.records.length % 4;
  const completed = g.records.length - trick;
  const move = (id, name, style = "") =>
    '<button type="button" class="' + style + '" data-id="' + id + '">' + name + "</button>";
  function card(c, id) {
    const s = c[0],
      rank = c.slice(1),
      content = "<strong>" + rank + "</strong>" + icon(s);
    const label = rank + " of " + suits[s];
    return id === undefined
      ? '<span aria-label="' + label + '" class="card ' + s + '">' + content + "</span>"
      : '<button type="button" aria-label="' +
          label +
          '" class="card ' +
          s +
          '" data-id="' +
          id +
          '">' +
          content +
          "</button>";
  }
  function hand(cards, ids = new Map()) {
    return (
      '<div class="hand">' +
      order
        .map((s) => {
          const group = cards.filter((c) => c[0] === s);
          if (!group.length) return "";
          return (
            '<div class="group"><div class="suitlabel">' +
            icon(s) +
            suits[s] +
            '</div><div class="cards">' +
            group.map((c) => card(c, ids.get(c))).join("") +
            "</div></div>"
          );
        })
        .join("") +
      "</div>"
    );
  }
  const shortName = (p) => {
    if (g.manual) return ["You","Left","Across","Right"][p];
    if (!p) return "South";
    const [label, ms, bms] = g.picks[p - 1];
    const short = label.startsWith("Net") ? label.split(" · ").slice(0, 2).join(" · ") : label;
    return (
      '<span title="' +
      esc(label) +
      '">' +
      esc(short) +
      "</span><small>" +
      ms / 1000 +
      "s / " +
      bms / 1000 +
      "s</small>"
    );
  };
  const last = g.bids.filter(([, a]) => a !== "Pass").at(-1);
  let title = bidding
    ? "Bidding"
    : g.phase === "Alone"
      ? "Unjoined Vraag"
      : g.phase === "Exchange"
        ? "Card exchange"
        : done
          ? g.contract === "Redeal"
            ? "Redeal"
            : "Deal complete"
          : "Trick " + (1 + completed / 4) + ' <span class="muted">/ 13</span>';
  const context = [];
  if (g.declaration && !g.side) context.push(g.declaration[0] + " · " + names[g.declaration[1]]);
  if (bidding && last) context.push("Standing · " + bid(last[1], last[2]) + " (" + names[last[0]] + ")");
  if (g.side && g.phase !== "Alone") {
    context.push(g.contract + " · " + g.side.map((i) => names[i]).join(" + "));
    context.push(g.trump ? "Trump " + icon(g.trump) : ["Troel","Troela"].includes(g.contract) ? "Trump set by opening lead" : "No trump");
  }
  for (const [c, p] of g.refused) context.push(names[p] + " refused " + mini(c));
  if (g.exchange)
    context.push(names[g.dealer] + " received " + mini(g.exchange[0]) + " from " + names[g.exchange[1]]);
  let out =
    '<header><div><div class="eyebrow">WIEZEN &nbsp; / &nbsp; ' + (g.manual ? "ASSISTANT" : "PRACTICE") + ' &nbsp; / &nbsp; DEAL ' +
    g.number +
    "</div><h1>" +
    title +
    '</h1></div><div class="turned">Turned card ' +
    mini(g.turned) +
    "</div></header>";
  out +=
    '<section class="felt"><div class="seats">' +
    names
      .map((name, p) => {
        const score = g.totals[p] + (g.scores?.[p] || 0);
        const delta = done ? ' <span class="delta">(' + pts(g.scores[p]) + ")</span>" : "";
        return (
          '<div class="seat ' +
          (p === g.actor ? "active" : "") +
          '"><div class="line"><strong>' +
          name +
          (g.dealer === p ? ' <span class="dealer" title="Dealer">D</span>' : "") +
          "</strong><em>" +
          pts(score) +
          delta +
          '</em></div><div class="agent">' +
          shortName(p) +
          "</div>" +
          (playing || done ? "<small>" + g.won[p] + " tricks</small>" : "") +
          "</div>"
        );
      })
      .join("") +
    "</div>";
  if (context.length)
    out += '<div class="context">' + context.map((t) => "<span>" + t + "</span>").join("") + "</div>";
  if (playing || (done && completed)) {
    const show = done ? g.records.slice(-4) : g.records.slice(completed);
    out +=
      '<div class="trick">' +
      [0, 1, 2, 3]
        .map((i) => {
          const play = show[i],
            seat = play?.[0] ?? (g.leader + i) % 4;
          return (
            '<div class="place">' +
            (play ? card(play[1]) : '<span class="slot">' + (i === trick && !done ? "•" : "") + "</span>") +
            "<small>" +
            names[seat] +
            "</small></div>"
          );
        })
        .join("") +
      "</div>";
    if (completed) {
      const winner = trick ? g.records[completed][0] : g.leader;
      const previous = g.records.slice(completed - 4, completed);
      const played = previous.map(([p, c]) => "<span>" + names[p] + " " + mini(c) + "</span>").join(" ");
      out +=
        '<div class="last">' +
        (done ? "Final trick" : "Last trick &nbsp; " + played) +
        " &nbsp; → &nbsp; " +
        names[winner] +
        "</div>";
    }
  } else {
    out +=
      '<div class="history">' +
      (g.bids.length
        ? g.bids
            .map(([p, label, s]) => "<span>" + names[p] + " <b>" + bid(label, s) + "</b></span>")
            .join("")
        : "Opening bid &nbsp; · &nbsp; " + names[(g.dealer + 1) % 4] + " first") +
      "</div>";
  }
  out += "</section>";
  if (g.open)
    for (const [p, cards] of Object.entries(g.open)) {
      out +=
        '<div class="open">' + names[p] + " · Open hand &nbsp; " + cards.map(mini).join(" ") + "</div>";
    }
  if (done) {
    out +=
      '<div class="status">' +
      (g.contract === "Redeal" ? "No points this deal" : "You scored " + pts(g.scores[0]) + " this deal") +
      move("next", "Next deal →", "primary") +
      "</div>";
  } else {
    let prompt = {
      Auction: "Choose a bid",
      Alone: "Play alone or pass?",
      Exchange: "Keep the turned card or request a replacement",
      Play: trick ? "Play a card" : "Lead a card",
    }[g.phase];
    if (g.phase === "Auction" && g.menu.length === 2 && g.menu.some(([, name]) => name === "Meegaan")) {
      prompt = "Join this Vraag or pass";
    }
    if (g.pending) prompt = names[g.dealer] + " offers " + mini(g.turned) + " for your " + mini(g.pending);
    out +=
      '<div class="status" aria-live="polite">' +
      (turn
        ? "<span><i></i>Your turn &nbsp; · &nbsp; " + prompt + "</span>"
        : g.manual ? "<span>Record " + names[g.actor] + (bidding ? "’s bid" : "’s card") + "</span>"
        : '<span class="thinking"><i></i>' + names[g.actor] + " is thinking…</span>") +
      "</div>";
    const legalCards = new Map(g.menu.filter(([id]) => id < 52).map(([id, c]) => [c, id]));
    const actions = g.menu.filter(([id]) => id >= 52);
    if (actions.length) {
      const groups = new Map();
      for (const a of actions) {
        if (!groups.has(a[1])) groups.set(a[1], []);
        groups.get(a[1]).push(a);
      }
      out += '<div class="menu">';
      let pickers = "";
      for (const [name, opts] of groups) {
        if (opts.length === 1) {
          const [id, label, s] = opts[0];
          out += move(id, bid(label, s), ["Vraag", "Meegaan", "Play alone"].includes(label) ? "primary" : "");
        } else {
          out +=
            '<button type="button" data-open="' + name + '" aria-expanded="false">' + name + " ▾</button>";
          opts.sort((a, b) => (a[2] ? order.indexOf(a[2]) : 4) - (b[2] ? order.indexOf(b[2]) : 4));
          pickers +=
            '<div hidden class="picker" data-for="' +
            name +
            '"><strong>' +
            name +
            "</strong>" +
            opts.map(([id, , s]) => move(id, s ? icon(s) + " " + suits[s] : "No trump")).join("") +
            "</div>";
        }
      }
      out += "</div>" + pickers;
    }
    if (turn && g.phase === "Exchange" && !g.pending) {
      out +=
        "<details><summary>Request a card</summary>" +
        hand([...legalCards.keys()], legalCards) +
        "</details>";
    }
    const limited = turn && playing && legalCards.size < g.hand.length;
    const visible = limited ? g.hand.filter((c) => legalCards.has(c)) : g.hand;
    out +=
      '<div class="sectionlabel">' +
      (limited ? "Legal cards" : "Your hand") +
      " · " +
      visible.length +
      "</div>" +
      hand(visible, playing ? legalCards : new Map());
    if (limited)
      out += "<details><summary>View all " + g.hand.length + " cards</summary>" + hand(g.hand) + "</details>";
  }
  if (playing || done)
    out +=
      '<details><summary>Auction history</summary><div class="history">' +
      g.bids.map(([p, label, s]) => "<span>" + names[p] + " <b>" + bid(label, s) + "</b></span>").join("") +
      "</div></details>";
  root.innerHTML = out;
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
