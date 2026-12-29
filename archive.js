// Keep search and scrolling in the component. Only selecting a deal
// crosses the Streamlit boundary, so typing never reloads a replay.
const fold = (text) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/ß/g, "ss");

function gameCard(g, selected, previous) {
  const current = g.key === selected;
  const signature = JSON.stringify([g, current]);
  if (previous?.signature === signature) return previous;
  const manual = g.source === "manual";
  const source = manual ? "Assist" : "Play";
  const session = g.session_id == null ? "Unassigned" : "Session " + g.session_id;
  const stamp = typeof g.date === "string" ? g.date.slice(0, 16).replace("T", " ") : "";
  const number = g.game_no ?? g.number;
  const title = g.game_no != null ? "Game " + number : "Deal #" + number;
  const untouched = !manual && g.scope == null && !g.total && !g.status;
  const seat = g.scope === "position" ? "Individual moves" : g.all_seats ? "All seats" : "Your decisions";
  const views = g.fixed_available ? "player view and actual deal" : "player view";
  const score = pts(g.score, 0);
  const suit = Object.hasOwn(suits, g.trump) ? g.trump : null;
  const goal = g.target == null ? "" : g.target + (g.target === 1 ? " trick" : " tricks");
  const bots = !manual && Array.isArray(g.opponents) ? g.opponents.map((seat) => seat?.[0]).filter(Boolean) : [];
  const seats = bots.length === 3 ? [g.players[0] || "You", ...bots] : g.players;
  const players = !manual && seats.length === 4 && new Set(seats.slice(1)).size === 1
    ? `${seats[0]} · 3 × ${seats[1]}` : seats.join(" · ");
  const status = g.status.split(":")[0];
  const state = untouched ? "none" : ["queued", "running", "paused", "error"].includes(status)
    ? status : g.done === g.total ? "done" : "incomplete";
  const label = { none: "No review requested", done: "Complete", incomplete: "Incomplete",
    queued: "Queued", running: "Running", paused: "Paused", error: "Error" }[state];
  const coverage = untouched ? "Open this deal to review a move, your decisions or everyone." :
    `${seat} · ${g.done} of ${g.total} decisions saved with ${views}.`;
  const details = [session, stamp, g.number && g.game_no != null ? "#" + g.number : ""].filter(Boolean).join(" · ");
  const tip = [players, details, goal, coverage].filter(Boolean).join("\n");
  const search = fold([source, manual ? "manual" : "practice bot", players, g.contract,
    suit ? [suit, suits[suit], glyph[suit]].join(" ") : ["Troel", "Troela", "Redeal"].includes(g.contract) ? "" : "NT no trump",
    goal, details, title, stamp.replace(/[-:]/g, " "), "game " + number, "#" + number, label, score, seat].join(" "));
  const matches = (term) => {
    if (term === "complete" || term === "incomplete") return term === label.toLowerCase();
    if (term === "play" || term === "practice") return !manual;
    if (term === "assist" || term === "manual") return manual;
    if (/^game=\d+$/.test(term)) return Number(term.slice(5)) === number;
    if (/^session=\d+$/.test(term)) return Number(term.slice(8)) === g.session_id;
    if (/^#\d+$/.test(term)) return [g.number, g.game_no].includes(Number(term.slice(1)));
    if (/^\d+$/.test(term)) return search.split(/\D+/).includes(term);
    return search.includes(term);
  };
  function fill(button) {
    button.type = "button";
    button.className = "deal";
    button.dataset.wiezen = manual ? "manual" : "practice";
    button.dataset.key = g.key;
    if (current) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
    button.setAttribute("aria-description", tip);
    button.innerHTML = `
      <span class="line"><span>${modeTag(manual)} · ${esc(title)}</span><strong>${score} pts</strong></span>
      <span class="contract">${esc(g.contract)}${suit ? ` <span data-suit="${suit}">${glyph[suit]} ${suits[suit]}</span>` : ""}</span>
      <span class="stamp">${esc(session)}${stamp ? " · " + esc(stamp.slice(0, 10)) : ""}</span>
      <span class="line progress" data-review-state="${state}">
        <span>${label}</span>${untouched ? "" : `<span class="track"><span style="width:${g.total ? 100*g.done/g.total : 0}%"></span></span><span>${g.done}/${g.total}</span>`}
      </span>`;
    return button;
  }
  return {
    key: g.key, session: String(g.session_id ?? "old"), source, signature, matches, fill,
    button: previous?.button && fill(previous.button),
  };
}

export default function ({parentElement, data, setTriggerValue}) {
  const root = parentElement.querySelector("#archive");
  const snapshot = JSON.stringify(data);
  if (root.snapshot === snapshot && root.firstElementChild) return;
  const opening = !root.firstElementChild;
  const place = data.place;
  if (opening) {
    root.innerHTML = `<header><div class="title"><h2>Games</h2><span role="status"></span></div>
      <div class="find"><input type="search" aria-label="Search games" placeholder="Player, contract, game, date…" />
      <select aria-label="Filter by session"></select>
      <button type="button" data-do="clear">Clear</button></div></header>
      <div class="cards" role="group" aria-label="Saved games"></div>
      <div class="tip" aria-hidden="true" hidden></div>`;
  }
  const input = root.querySelector("input");
  const filter = root.querySelector("select");
  const list = root.querySelector(".cards");
  const tip = root.querySelector(".tip");
  // Keep the search terms and any mounted button for each saved ID. Replacing
  // the map drops deleted games, including cards detached by the last search.
  const cards = data.games.map(game => gameCard(game, place.key, list.cards?.get(game.key)));
  list.cards = new Map(cards.map(c => [c.key, c]));
  const sessions = new Map(cards.map(({session, source}) => [
    session, session === "old" ? "Unassigned" : source + " · Session " + session,
  ]));
  const choices = '<option value="">All sessions</option>' +
    [...sessions].map(([id, name]) => `<option value="${esc(id)}">${esc(name)}</option>`).join("");
  if (opening || filter.innerHTML !== choices) {
    const saved = opening ? place.session : filter.value;
    filter.innerHTML = choices;
    filter.value = sessions.has(saved) ? saved : "";
  }
  if (opening) input.value = place.search || "";

  // A single tooltip stays outside the scrolling grid so edge cards can show
  // extra detail. The same description is available to screen readers.
  const hide = () => { tip.hidden = true; tip.anchor = null; };
  function details(button) {
    if (!button || !list.contains(button)) return hide();
    tip.anchor = button;
    tip.textContent = button.getAttribute("aria-description");
    tip.hidden = false;
    const rect = button.getBoundingClientRect();
    const box = root.getBoundingClientRect();
    const x = rect.left - box.left + (rect.width - tip.offsetWidth) / 2;
    tip.style.left = Math.max(4, Math.min(x, box.width - tip.offsetWidth - 8)) + "px";
    tip.style.top = (rect.bottom + tip.offsetHeight > box.bottom
      ? rect.top - tip.offsetHeight : rect.bottom) - box.top + "px";
  }
  list.onpointerover = (e) => { if (e.pointerType === "mouse") details(e.target.closest(".deal")); };
  list.onfocusin = e => details(e.target.matches(":focus-visible") && e.target.closest(".deal"));
  list.onfocusout = list.onpointerleave = list.onscroll = hide;
  root.onkeydown = (e) => { if (e.key === "Escape") hide(); };

  function paint(reset = false) {
    if (root.onclick !== select) return;
    if (reset) hide();
    const terms = fold(input.value).trim().replace(/\b(game|session)\s+#?(\d+)\b/g, "$1=$2").split(/\s+/);
    const matches = cards.filter((c) => (!filter.value || c.session === filter.value) && terms.every(c.matches));
    const focus = root.getRootNode?.().activeElement;
    const key = !reset && (opening ? place.key : focus?.dataset?.key);
    const top = list.scrollTop;
    // Detach filtered cards before inserting any new matches. The retained
    // buttons stay mounted, including the keyboard focus and hover target.
    const visible = new Set(matches.map(c => c.key));
    for (const child of [...list.children]) {
      if (!matches.length && !child.dataset.key) continue; // existing empty message
      if (!visible.has(child.dataset.key)) child.remove();
    }
    matches.forEach((card, i) => {
      card.button ??= card.fill(list.ownerDocument.createElement("button"));
      if (card.button !== list.children[i]) list.insertBefore(card.button, list.children[i] ?? null);
    });
    if (!matches.length && !list.children.length)
      list.innerHTML = "<p>No matching games. Try another name, contract or date.</p>";
    const count = root.querySelector('[role="status"]');
    if (count.textContent !== String(matches.length)) count.textContent = String(matches.length);
    root.querySelector('[data-do="clear"]').disabled = !input.value && !filter.value;
    list.scrollTop = reset ? 0 : top;
    if (key) {
      const card = visible.has(key) && list.cards.get(key).button;
      if (card && opening) list.scrollTop = card.offsetTop - (Number(place.offset) || 0);
      if (card !== focus) (card || input).focus({preventScroll:true});
    }
    if (tip.anchor) details(tip.anchor);
  }
  input.oninput = filter.onchange = () => paint(true);
  function select(event) {
    const button = event.target.closest("button");
    if (!button || button.disabled || root.onclick !== select || !root.contains(button)) return;
    if (button.dataset.do === "clear") {
      filter.value = input.value = "";
      paint(true);
      input.focus();
    } else if (button.dataset.key) {
      setTriggerValue("select", {token:data.token, key:button.dataset.key, search:input.value,
        session:filter.value, offset:button.offsetTop - list.scrollTop});
    }
  }
  root.onclick = select;
  paint();
  root.snapshot = snapshot;
}
