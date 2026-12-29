// Keep filtering and pagination in the component. Only selecting a deal
// crosses the Streamlit boundary, so typing never reloads a replay.
const fold = (text) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/ß/g, "ss");

function gameCard(g, selected) {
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
  const players = seats.join(" · ");
  const sameBots = !manual && seats.length === 4 && new Set(seats.slice(1)).size === 1;
  const roster = sameBots ? `${seats[0]} · 3 × ${seats[1]}` : players;
  const status = g.status.split(":")[0];
  const label = untouched ? "No review requested" : { queued: "Queued", running: "Running", paused: "Paused", error: "Error" }[status] ??
    (g.done === g.total ? "Complete" : "Incomplete");
  const coverage = untouched ? "Open this deal to review a move, your decisions or everyone." :
    `${seat} · ${g.done} of ${g.total} decisions saved with ${views}.`;
  const tip = [players, coverage].filter(Boolean).join("\n");
  const current = g.key === selected;
  const details = [session, stamp, g.number && g.game_no != null ? "#" + g.number : ""].filter(Boolean).join(" · ");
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
  return { key: g.key, session: String(g.session_id ?? "old"), source, matches, html: () =>
    `<button type="button" class="deal" data-key="${esc(g.key)}" ${current ? 'aria-current="true"' : ""} title="${esc(tip)}">
      <span class="line"><span>${current ? '<span aria-hidden="true">✓ </span>' : ""}${source} · ${esc(title)}</span><strong>${score} pts</strong></span>
      <span class="contract">${esc(g.contract)}${suit ? ` <span data-suit="${suit}">${glyph[suit]} ${suits[suit]}</span>` : ""}</span>
      <span class="people">${esc(roster || (manual ? "Manual table" : "You · Three bots"))}</span>
      <span class="stamp">${esc(details)}</span>
      ${untouched ? '<span class="line progress">No review requested</span><span class="scope">Open to choose moves</span>' :
      `<span class="line progress ${label === "Error" || label === "Paused" ? "attention" : ""}">
        <span>${label}</span><span class="track"><span style="width:${g.total ? 100*g.done/g.total : 0}%"></span></span><span>${g.done}/${g.total}</span>
      </span>
      <span class="scope">${esc(seat) + (g.fixed_available ? " · Both views" : " · Player view")}</span>`}
    </button>` };
}

export default function ({parentElement, data, setTriggerValue}) {
  const root = parentElement.querySelector("#archive");
  const size = 3;
  const snapshot = JSON.stringify(data);
  if (root.snapshot === snapshot && root.firstElementChild) return;
  if (!root.firstElementChild) {
    root.innerHTML = `<header><h2>Saved deals</h2>
      <select aria-label="Filter by session"></select>
      <div class="find"><input type="search" aria-label="Search saved deals" placeholder="Player, contract, game, date…" />
      <button type="button" data-do="clear">Clear</button></div></header>
      <div class="cards"></div>
      <nav aria-label="Saved deals"><button type="button" data-do="selected">Show selected</button>
      <span role="status"></span>
      <button type="button" data-do="prev" aria-label="Previous deals">←</button>
      <button type="button" data-do="next" aria-label="Next deals">→</button></nav>`;
    root.page = 0;
  }
  const input = root.querySelector("input");
  const filter = root.querySelector("select");
  const list = root.querySelector(".cards");
  const control = (name) => root.querySelector(`[data-do="${name}"]`);
  const cards = data.games.map((game) => gameCard(game, data.selected));
  const sessions = new Map(cards.map(({session, source}) => [
    session, session === "old" ? "Unassigned" : source + " · Session " + session,
  ]));
  const choices = '<option value="">All sessions</option>' +
    [...sessions].map(([id, name]) => `<option value="${esc(id)}">${esc(name)}</option>`).join("");
  if (filter.innerHTML !== choices) {
    const saved = filter.value;
    filter.innerHTML = choices;
    filter.value = sessions.has(saved) ? saved : "";
  }
  function paint(showSelected = false) {
    const terms = fold(input.value).trim().replace(/\b(game|session)\s+#?(\d+)\b/g, "$1=$2").split(/\s+/);
    let matches = cards.filter((c) => (!filter.value || c.session === filter.value) && terms.every(c.matches));
    if (showSelected) {
      if (!matches.some((c) => c.key === data.selected)) {
        filter.value = input.value = "";
        matches = cards;
      }
      root.page = Math.floor(matches.findIndex((c) => c.key === data.selected) / size);
    }
    root.page = Math.max(0, Math.min(root.page, Math.ceil(matches.length / size) - 1));
    const first = root.page * size;
    const visible = matches.slice(first, first + size);
    const focus = root.getRootNode?.().activeElement;
    const restore = focus?.dataset?.key && list.contains(focus);
    list.innerHTML = visible.map((c) => c.html()).join("") || "<p>No matching deals. Try another name, contract or date.</p>";
    root.querySelector('[role="status"]').textContent = matches.length ?
      `${first + 1}–${first + visible.length} of ${matches.length}` : "0 deals";
    control("clear").disabled = !input.value && !filter.value;
    control("prev").disabled = first === 0;
    control("next").disabled = first + size >= matches.length;
    control("selected").hidden = visible.some((c) => c.key === data.selected);
    if (restore) ([...list.children].find((c) => c.dataset.key === focus.dataset.key) || input).focus({preventScroll:true});
  }
  input.oninput = () => { root.page = 0; paint(); };
  filter.onchange = input.oninput;
  root.onclick = (event) => {
    const button = event.target.closest("button");
    if (!button || button.disabled || root.snapshot !== snapshot) return;
    const action = button.dataset.do;
    if (action === "clear") {
      filter.value = input.value = "";
      input.oninput();
      input.focus();
    } else if (action === "selected") {
      paint(true);
      list.querySelector("[aria-current]")?.focus({preventScroll:true});
    } else if (action === "prev" || action === "next") {
      root.page += action === "prev" ? -1 : 1;
      paint();
      if (button.disabled) list.firstElementChild?.focus({preventScroll:true});
    } else if (button.dataset.key && button.dataset.key !== data.selected) {
      setTriggerValue("select", {token:data.token, key:button.dataset.key});
    }
  };
  paint(root.selected !== data.selected || root.revision !== data.revision);
  root.selected = data.selected;
  root.revision = data.revision;
  root.snapshot = snapshot;
}
