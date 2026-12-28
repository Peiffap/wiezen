// Replay stays entirely in the component. Only a new analysis changes the data.
export default function ({ parentElement, data }) {
  const root = parentElement.querySelector("#review");
  // A queue poll often has no new results. Leave focus and scroll alone.
  const snapshot = JSON.stringify(data);
  if (root.snapshot === snapshot && root.firstElementChild) return;
  const { events, names, scores } = data;
  const last = events.length - 1;
  const own = events.flatMap((e, i) => (e.seat === 0 && e.context ? [i] : []));
  const flagged = own.filter((i) => events[i].analysis?.flag);
  const target = own.find((i) => events[i].label === data.focus);
  const storage = "wiezen-replay-" + data.key;
  let state = root.view;
  try {
    state = JSON.parse(sessionStorage.getItem(storage)) || state;
  } catch {
    /* Browser storage is optional. */
  }
  if (state?.key !== data.key || state.revision !== data.revision || !events[state.i]) {
    state = { key: data.key, revision: data.revision, i: target ?? flagged[0] ?? own[0] ?? 0, fixed: false };
  }
  root.view = state;
  const pct = (n) => (Number.isFinite(n) ? (100 * n).toFixed(1) + "%" : "—");
  const estimate = (e) => (state.fixed ? e.fixed : e.analysis);
  const picked = (e) => estimate(e)?.options?.find((o) => o.name === e.action);
  const next = (ids, i) => ids.find((j) => j > i) ?? ids[0];
  const go = (i, label, title, css = "") =>
    `<button data-to="${i}" class="${css}" title="${esc(title)}" aria-label="${esc(title)}" ${i === state.i ? 'aria-current="step"' : ""} ${i < 0 || i > last ? "disabled" : ""}>${label}</button>`;

  function table(e, i) {
    const playing = e.kind === "card" || e.kind === "end";
    const hands = data.hands.map((cards) => cards.slice());
    if (!playing && data.exchange) {
      // The stored cards are post-exchange. Bidding uses the original hands.
      const [requested, owner] = data.exchange;
      for (const [seat, remove, add] of [
        [data.dealer, requested, data.turned],
        [owner, data.turned, requested],
      ]) {
        hands[seat] = hands[seat].filter((c) => c !== remove);
        hands[seat].push(add);
        hands[seat].sort((a, b) => order(a) - order(b));
      }
    }
    const trick = new Map(),
      calls = new Map();
    for (let j = 0; j <= i; j++) {
      const t = events[j];
      if (t.kind === "card") {
        if (j < i) hands[t.seat] = hands[t.seat].filter((c) => c !== t.action);
        if (t.label === e.label) trick.set(t.seat, t.action);
      } else if (t.seat != null) calls.set(t.seat, t.action);
    }
    let html = felt(data, {
      actor: e.seat,
      current: e.seat,
      calls,
      trick: [...trick],
      won: playing ? e.won : null,
      scores: e.kind === "end" ? scores : null,
      label: e.kind === "end" ? "Final score" : e.label,
      action: e.action,
      caption: !playing
        ? "Dealer · " + names[data.dealer]
        : e.winner == null
          ? null
          : names[e.winner] + (e.winner === 0 ? " take" : " takes") + " the trick",
    });
    if (e.kind === "end") return html;
    const actor = e.context ? e.seat : 0;
    const label = actor === 0 ? "Your hand" : names[actor] + " · hand";
    html += holding(label + " before the move", hands[actor], {
      current: e.kind === "card" && e.seat === actor ? e.action : null,
      best: estimate(e)?.best,
    });
    for (let p = 0; p < 4; p++) {
      if (p === actor || !(state.fixed || (playing && data.exposed.includes(p)))) continue;
      html += otherHand(names[p], hands[p]);
    }
    return html;
  }

  function chart(i) {
    const points = own.map((j) => [j, estimate(events[j])?.actual, picked(events[j])?.positive]);
    const max = Math.max(1, ...points.map(([, v]) => Math.ceil(Math.abs(v || 0))));
    const x = (j) => (100 * j) / last;
    function strip(label, field, value, fmt) {
      let line = "",
        dots = "",
        start = true;
      for (const row of points) {
        const j = row[0];
        if (!Number.isFinite(row[field])) {
          start = true;
          continue;
        }
        const y = 50 - 42 * value(row[field]);
        line += (start ? "M" : "L") + x(j) + " " + y;
        start = false;
        const tip = events[j].label + " · " + fmt(row[field]);
        dots += `<button data-to="${j}" aria-label="${esc(tip)}" title="${esc(tip)}" class="dot ${!state.fixed && flagged.includes(j) ? "flag" : ""}" style="left:${x(j)}%;top:${y}%" ${j === i ? 'aria-current="step"' : ""}></button>`;
      }
      return `<div class="series"><div>${label}<b>${fmt(points.find((row) => row[0] === i)?.[field])}</b></div>
        <div class="plot"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path vector-effect="non-scaling-stroke" d="${line}"/></svg>
        <div class="cursor" style="left:${x(i)}%"></div>${dots}</div>
        <small>${field === 1 ? "+" + max + "<br>0<br>−" + max : "100%<br>50%<br>0%"}</small></div>`;
    }
    return `<section class="graph">${strip("Expected pts", 1, (v) => v / max, pts)}${strip("Win chance", 2, (v) => 2 * v - 1, pct)}
      <small>Your choices only · Win chance means scoring above zero. Select any dot to jump to that decision.</small></section>`;
  }

  function coaching(e, i) {
    if (e.kind === "end") {
      const total = scores[0];
      return `<h2>${pts(total, 0)} points</h2><p>${esc(data.contract)} · Final settlement</p>
        <table><thead><tr><th>Seat</th><th>Tricks</th><th>Points</th></tr></thead><tbody>${names.map((name, p) => `<tr><td>${esc(name)}</td><td>${e.won[p]}</td><td>${pts(scores[p], 0)}</td></tr>`).join("")}</tbody></table>`;
    }
    let html = `<small>${esc(e.label)} · ${esc(names[e.seat])}</small><h2>${move(e.action)}</h2>`;
    if (!e.context) {
      html += `<p>${e.kind === "exchange" ? "Exchanges change card ownership. They are not graded." : e.kind === "declare" ? "This declaration precedes the bidding." : "This archive does not contain the cards needed to review this seat."}</p>`;
      const j = own.find((j) => j > i);
      return (
        html +
        (j != null
          ? go(j, "Next personal turn →", "Jump to your next decision")
          : go(last, "See result →", "Jump to final settlement"))
      );
    }
    const r = estimate(e);
    const player = esc(names[e.seat]);
    const status = e.forced
      ? "Forced"
      : state.fixed
        ? "Actual deal"
        : r?.flag
          ? "Revisit"
          : !r?.options?.length
            ? "Pending"
            : r.best === e.action
              ? "Match"
              : e.seat === 0
                ? "Close or uncertain"
                : "Alternative";
    html += `<div class="summary"><span class="badge ${status === "Revisit" ? "warn" : ""}">${status}</span> ${esc(e.context)}</div>`;
    if (e.seat !== 0)
      html += `<p>Points and win chances below are for <b>${player}</b>. The graph tracks your own choices.</p>`;
    if (e.forced) html += "<p>Only one legal action. Excluded from coaching.</p>";
    if (!r?.options?.length) return html + "<p>No estimate saved for this turn yet.</p>";
    if (!e.forced) {
      const chance = (name) => {
        const p = r.options.find((o) => o.name === name)?.positive;
        return r.initial || p == null ? "" : `<small>${pct(p)} win chance</small>`;
      };
      html += `<div class="compare"><div>${e.seat === 0 ? "Your choice" : "Chosen move"}<b>${move(e.action)}</b>${pts(r.actual)} pts${chance(e.action)}</div><div>Top estimate<b>${move(r.best)}</b>${pts(r.preferred)} pts${chance(r.best)}</div></div>`;
      html += `<p><b>${pts(r.gap)} pts difference</b> · ${state.fixed ? "These estimates use all four hands. They show how the choice fares on this deal." : esc(e.note || "Estimates can vary between searches.")}</p>`;
      if (r.initial)
        html +=
          "<small>Both estimates above use the initial deals because the chosen bid missed the shortlist.</small>";
      if (r.repeat)
        html += `<small>Independent recheck · ${move(r.repeat.best)} · ${pts(r.repeat.gap)} pts</small>`;
    }
    const bids = e.kind === "bid";
    const shared = !bids && r.options.some((o) => o.representative && o.name !== o.representative);
    if (shared)
      html += "<p>Consecutive private cards in the same suit share one estimate. Any card in the top group counts as a match.</p>";
    const options = r.options
      .map(
        (o) => `<tr class="${o.name === e.action ? "chosen" : ""}">
      <td>${move(o.name)}${o.name === e.action ? " · " + player : ""}</td><td>${pts(o.ev)}</td><td>${pct(o.positive)}</td>
      ${bids ? `<td>${pct(o.stands)}</td><td>${pts(o.initial)}</td>` : ""}<td>${o.representative && o.name !== o.representative ? "= " + move(o.representative) : o.exact ? "Exact" : (o.samples ?? "—")}</td></tr>`,
      )
      .join("");
    return (
      html +
      `<div class="options"><table><thead><tr><th>Option</th><th>EV</th><th>Win</th>${bids ? "<th>Stands</th><th>Initial EV</th>" : ""}<th>Samples</th></tr></thead><tbody>${options}</tbody></table></div>`
    );
  }

  // The auction FSM groups responses with the bid that reopened bidding.
  const rounds = [];
  events.forEach((e, j) => {
    const label = e.round ?? e.label;
    const prev = rounds.at(-1);
    if (!prev || prev.label !== label) {
      rounds.push({ label, first: j, moves: [] });
    }
    rounds.at(-1).moves.push(e);
  });

  function history() {
    return rounds
      .map(({ label, first, moves }) => {
        const active = state.i >= first && state.i < first + moves.length;
        const title = "Jump to " + label;
        const jump = `<button class="jump" data-to="${first}" aria-label="${esc(title)}" title="${esc(title)}">${esc(label)}</button>`;
        const actions = moves
          .map((e, k) => {
            const name = e.seat === null ? "" : names[e.seat];
            const mark =
              !state.fixed && e.analysis?.flag ? '<span aria-label="Revisit" class="warning">!</span>' : "";
            return go(
              first + k,
              `<small>${esc(name)}</small> ${move(e.action)}${mark}`,
              e.label + " · " + name + " " + e.action,
              e.seat === 0 && e.context ? "mine" : "",
            );
          })
          .join("");
        return `<div class="round${active ? " selected" : ""}" role="group" aria-label="${esc(label)}" data-to="${first}">${jump}${actions}</div>`;
      })
      .join("");
  }

  function paint() {
    const i = state.i,
      e = events[i];
    const focus = root.contains?.(parentElement.activeElement) && parentElement.activeElement.dataset;
    const previous = root.querySelector?.(".options");
    const previousList = root.querySelector?.(".moveset");
    const sameMove = root.lastKey === data.key && root.lastIndex === i;
    try {
      sessionStorage.setItem(storage, JSON.stringify(state));
    } catch {}
    const switches = `<div class="switch"><button data-mode="personal" aria-pressed="${!state.fixed}">Player view</button><button data-mode="fixed" aria-pressed="${state.fixed}" ${data.available ? "" : "disabled"}>Actual deal</button></div>`;
    const note = !data.available
      ? "Actual deal unavailable · not all four hands were recorded."
      : state.fixed
        ? "All four hands revealed · analysis still simulates how the deal might continue."
        : "Each estimate uses the acting player’s hand and what was public at the time.";
    root.innerHTML = `<header><div><h1>${esc(data.contract)} <span>${pts(scores[0], 0)} pts</span></h1>${dealInfo(data, e.kind === "bid" || e.kind === "declare", events.find((t) => t.kind === "card")?.action)} · ${flagged.length} ${flagged.length === 1 ? "choice" : "choices"} to revisit</div>${switches}</header>
      <p class="note">${note}</p>
      <div class="workspace"><main>${table(e, i)}
      <nav>${go(0, "⇤", "First move")}${go(i - 1, "←", "Previous move")}<strong>${i + 1} / ${last + 1}</strong>${go(i + 1, "→", "Next move")}${go(last, "⇥", "Final score")}
      ${own.length ? go(next(own, i), "My turn", "Next personal decision") : ""}
      ${flagged.length && !state.fixed ? go(next(flagged, i), "Revisit !", "Jump to flagged choice", "warn") : ""}</nav>
      ${chart(i)}</main><aside aria-live="polite">${coaching(e, i)}</aside></div>
      <section class="moves"><small>Move list · select a round or move, or use ← and →</small><div class="moveset">${history()}</div></section>`;
    const active = root.querySelector?.(".moveset [aria-current]");
    if (active) {
      const list = active.closest(".moveset");
      list.scrollTop =
        sameMove && previousList
          ? previousList.scrollTop
          : active.offsetTop - list.clientHeight / 2 + active.offsetHeight / 2;
    }
    const options = root.querySelector?.(".options");
    if (options && previous && sameMove) {
      options.scrollTop = previous.scrollTop;
      options.scrollLeft = previous.scrollLeft;
    }
    root.lastKey = data.key;
    root.lastIndex = i;
    const destination = focus?.mode ? root.querySelector(`[data-mode="${focus.mode}"]`) : root;
    if (focus) destination?.focus?.({ preventScroll: true });
  }
  root.tabIndex = 0;
  root.onclick = (event) => {
    const button = event.target.closest("button, .round");
    if (!button || button.disabled) return;
    const jump = button.closest?.(".moveset");
    if (button.dataset.mode) state.fixed = button.dataset.mode === "fixed" && data.available;
    else state.i = Number(button.dataset.to);
    paint();
    if (jump) {
      const workspace = root.querySelector(".workspace");
      if (workspace.getBoundingClientRect().top < 0) workspace.scrollIntoView({ block: "start" });
    }
  };
  root.onkeydown = (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const destination = { ArrowRight: state.i + 1, ArrowLeft: state.i - 1, Home: 0, End: last }[event.key];
    if (destination == null) return;
    event.preventDefault();
    state.i = Math.min(last, Math.max(0, destination));
    paint();
  };
  paint();
  root.snapshot = snapshot;
}
