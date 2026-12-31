// Only the saved representative identifies interchangeable cards. Equal
// scores, adjacent ranks and older rows without this field prove nothing.
function optionGroups(e, result) {
  const groups = new Map();
  for (const o of result?.options ?? []) {
    const key = e.kind === "card" && o.representative ? o.representative : o.name;
    if (!groups.has(key)) groups.set(key, { row: o, actions: [] });
    const group = groups.get(key);
    if (o.name === key) group.row = o;
    group.actions.push(o.name);
  }
  for (const group of groups.values()) {
    if (group.actions.length > 1) group.actions.sort((a, b) => order(a) - order(b));
    group.chosen = group.actions.includes(e.action);
    group.top = group.actions.includes(result.best);
  }
  // Rank displayed estimates independently of the played move and search stage.
  const points = ({ row }) => Number.isFinite(row.ev) ? row.ev : -Infinity;
  return [...groups.values()].sort((a, b) => points(b) - points(a));
}

const marks = new Map([
  ["Revisit", "!"], ["Equivalent top choice", "="], ["Unresolved", "?"],
  ["Recheck preferred another move", "↔"],
]);

function moveMark(e, pending) {
  if (e.seat !== 0 || !e.context || e.forced) return;
  if (marks.has(e.coaching)) return [marks.get(e.coaching), e.coaching];
  if (!e.analysis?.options?.length && !Number.isFinite(e.analysis?.actual) &&
      (pending || ["running", "queued"].includes(e.position?.state))) return ["…", "Pending"];
}

function comparison(r, gap) {
  if (r.paired === false) return "Unpaired · No shared estimate of the gap";
  if (!r.paired) return `${pts(gap)} pts estimated gap`;
  if (r.paired_samples === 0) return `${pts(gap)} pts exact gap`;
  const se = Number.isFinite(r.paired_se) ? r.paired_se.toFixed(2) : "—";
  const stage = r.paired_stage === "confirm" ? " recheck" : r.paired_stage === "screen" ? " initial" : "";
  return `${pts(gap)} pts paired gap · SE ${se} · ${esc(r.paired_samples)} shared${stage} deals`;
}

function bidStage(o) {
  if (o.confirmation_samples > 0)
    return o.confirmed === false ? "Rechecked for comparison" : "Rechecked";
  if (o.confirmation_samples === 0) return o.initial_samples ? "Initial only" : "";
  return o.confirmed === true ? "Rechecked" : o.confirmed === false ? "Initial only" : "";
}

// Saved rows alone define the exercise. Neither ordering nor button IDs
// should hint at which option the search ranked first.
function retryMenu(e) {
  if (e.seat !== 0 || e.forced || !["card", "bid"].includes(e.kind)) return [];
  const actions = [...new Set(e.analysis?.options?.map(o => o.name) ?? [])];
  if (actions.length < 2 || !actions.includes(e.action) || !actions.includes(e.analysis.best)) return [];
  return actions.sort(e.kind === "card" ? (a, b) => order(a) - order(b) : undefined);
}

function help(id, label, text) {
  return `<span class="help"><button type="button" aria-label="${esc(label)}" aria-describedby="help-${id}" aria-expanded="false">?</button><span id="help-${id}" role="tooltip" hidden>${esc(text)}</span></span>`;
}

function bindHelp(root, previous) {
  let active, pinned;
  function close() {
    if (!active) return;
    active.nextElementSibling.hidden = true;
    active.setAttribute("aria-expanded", "false");
    active = pinned = null;
  }
  function show(button) {
    if (active === button) return;
    close();
    active = button;
    const tip = button.nextElementSibling;
    button.setAttribute("aria-expanded", "true");
    const box = root.getBoundingClientRect();
    const anchor = button.getBoundingClientRect();
    // Measure inside the panel so WebKit never reports a wider page mid-poll.
    tip.style.left = (box.left + 8 - anchor.left) + "px";
    tip.hidden = false;
    const x = Math.min(box.right - tip.offsetWidth - 8, Math.max(box.left + 8, anchor.left - tip.offsetWidth / 2));
    tip.style.left = (x - anchor.left) + "px";
    tip.classList.toggle("above", anchor.bottom + tip.offsetHeight > Math.min(innerHeight, box.bottom) &&
      anchor.top - tip.offsetHeight > box.top);
  }
  for (const button of root.querySelectorAll?.(".help button") ?? []) {
    const area = button.parentElement;
    area.onpointerenter = e => { if (e.pointerType === "mouse" && !pinned) show(button); };
    area.onpointerleave = () => { if (button === active && !pinned && !button.matches(":focus-visible")) close(); };
    button.onfocus = () => show(button);
    button.onblur = () => { if (button === active) close(); };
    button.onclick = e => {
      e.stopPropagation();
      if (pinned === button) return close();
      button.focus({preventScroll:true});
      show(button);
      pinned = button;
    };
    if (previous?.id === button.nextElementSibling.id) {
      show(button);
      if (previous.pinned) pinned = button;
    }
  }
  return {
    close,
    current: () => active && { id: active.nextElementSibling.id, pinned: active === pinned },
  };
}

// Replay stays entirely in the component. Only a new analysis changes the data.
export default function ({ parentElement, data, setTriggerValue }) {
  const root = parentElement.querySelector("#review");
  // A queue poll often has no new results. Leave focus and scroll alone.
  const snapshot = JSON.stringify(data);
  if (root.snapshot === snapshot && root.firstElementChild) return;
  const { events, names, scores } = data;
  const last = events.length - 1;
  const own = events.flatMap((e, i) => (e.seat === 0 && e.context ? [i] : []));
  const flagged = own.filter((i) => events[i].coaching === "Revisit");
  const storage = "wiezen-replay-" + data.key;
  let state = root.view;
  try {
    state = JSON.parse(sessionStorage.getItem(storage)) || state;
  } catch {
    /* Browser storage is optional. */
  }
  if (state?.key !== data.key || state.revision !== data.revision || !events[state.i]) {
    state = { key: data.key, revision: data.revision, i: flagged[0] ?? own[0] ?? 0, fixed: false };
  }
  root.view = state;
  // The replay projection supplies the original hands. A saved exchange
  // without a restored hand must never show later ownership in the auction.
  const biddingHands = data.exchange ? data.bidding_hands : data.hands;
  const menuFor = e => e.kind === "bid" && !biddingHands?.[0]?.length ? [] : retryMenu(e);
  const exercises = own.filter(i => menuFor(events[i]).length);
  if (root.retry?.key !== data.key || root.retry?.revision !== data.revision) root.retry = null;
  if (root.retry?.answer) {
    state.i = root.retry.i;
    state.fixed = false;
  }
  if (!data.available) state.fixed = false;
  if (root.request && (root.request.token !== data.token || !events[root.request.index]?.position?.requestable && !root.request.deeper))
    root.request = null;
  const pct = (n) => (Number.isFinite(n) ? (100 * n).toFixed(1) + "%" : "—");
  const estimate = (e) => (state.fixed ? e.fixed : e.analysis);
  const picked = (e) => estimate(e)?.options?.find((o) => o.name === e.action);
  const next = (ids, i) => ids.find((j) => j > i) ?? ids[0];
  const go = (i, label, title, css = "") =>
    `<button data-to="${i}" class="${css}" title="${esc(title)}" aria-label="${esc(title)}" ${i === state.i ? 'aria-current="step"' : ""} ${i < 0 || i > last ? "disabled" : ""}>${label}</button>`;

  // Rust groups joins and matched declarations into the same round.
  // Stop before the replay cursor, including the current bid only after reveal.
  function displaced(event, end) {
    if (!event || !(event.round || event.kind === "declare")) return false;
    const latest = events.slice(0, end).findLast(t => t.round && t.action !== "Pass");
    return !!latest && latest.round !== event.round;
  }

  function table(e, i, top, retry) {
    const playing = e.kind === "card" || e.kind === "end";
    const hands = playing ? data.hands.slice() : biddingHands;
    const trick = new Map(),
      calls = new Map(), superseded = new Set();
    for (let j = 0; j < (retry ? i : i + 1); j++) {
      const t = events[j];
      if (t.kind === "card") {
        if (j < i) hands[t.seat] = hands[t.seat].filter((c) => c !== t.action);
        if (t.label === e.label) trick.set(t.seat, t.action);
      } else if (t.seat != null) {
        calls.set(t.seat, t.action);
        if (displaced(t, retry ? i : i + 1)) superseded.add(t.seat);
        else superseded.delete(t.seat);
      }
    }
    // On the fourth play e.won already contains the result of this trick.
    const before = events[i - 1]?.won ?? Array(4).fill(data.read_only ? null : 0);
    let html = felt(data, {
      actor: e.seat,
      current: e.seat,
      calls, superseded,
      trick: [...trick],
      won: playing ? retry ? before : e.won : null,
      scores: e.kind === "end" ? scores : null,
      label: e.kind === "end" ? "Final score" : e.label,
      action: retry ? "Your turn" : e.action,
      caption: !playing
        ? "Dealer · " + names[data.dealer]
        : retry || e.winner == null
          ? null
          : "Trick · " + trickWinner(data, e.winner),
    });
    if (playing) html += exchangeHistory(data);
    if (e.kind === "end") return html;
    const actor = e.context ? e.seat : 0;
    if (!hands) return html + "<p>Original hand unavailable for this turn.</p>";
    const label = actor === 0 ? "Your hand" : names[actor] + " · hand";
    const unavailable = p => `<p>${esc(names[p])} · Original hand unavailable</p>`;
    html += !playing && !hands[actor].length ? unavailable(actor) : holding(label + " before the move", hands[actor], {
      legal: retry && playing ? new Map(retry.map((name, id) => [name, id])) : null,
      current: !retry && e.kind === "card" && e.seat === actor ? e.action : null,
      best: e.kind === "card" ? top?.actions : [],
    });
    for (let p = 0; p < 4; p++) {
      if (p === actor || !((!retry && state.fixed) || (playing && data.exposed.includes(p)))) continue;
      html += !playing && !hands[p].length ? unavailable(p) : otherHand(names[p], hands[p]);
    }
    return html;
  }

  function chart(i) {
    const points = own.map((j) => [j, estimate(events[j])?.actual, picked(events[j])?.positive]);
    if (!points.some(([, value]) => Number.isFinite(value))) return "";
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
    return `<section class="graph">${strip("Expected pts", 1, (v) => v / max, pts)}${strip("Gain points", 2, (v) => 2 * v - 1, pct)}
      <small>Your decisions ${help("chart", "About the graph", "The graph only tracks your choices. Select a dot to jump to that decision. Gaps mark missing estimates.")}</small></section>`;
  }

  function sourceLine(title, origin) {
    if (!origin) return "";
    const id = origin.run ? " #" + origin.run : "";
    const info = [origin.policy, origin.build && "Build " + origin.build,
      origin.checkpoint && "Checkpoint " + origin.checkpoint].filter(Boolean).join("\n");
    return `<small class="origin" title="${esc(info)}"><b>${esc(title + id)}</b> · ${esc(origin.model)} · ${esc(origin.clock)}
      <br>${esc(origin.time)}</small>`;
  }

  function atPlay(e) {
    if (state.fixed || !["bid", "card"].includes(e.kind)) return "";
    const live = e.live;
    if (!live) return '<small class="at-play">At play · Estimate unavailable</small>';
    const settings = live.settings;
    const groups = optionGroups(e, live);
    const chosen = groups.find((g) => g.chosen)?.row;
    const value = chosen?.ev ?? live.expected_score;
    const gain = chosen?.positive ?? live.positive_probability;
    const single = groups.length === 1 && chosen?.samples === 1;
    const estimate = single ? "One sample · Estimate unavailable"
      : Number.isFinite(value) ? `${pts(value)} pts expected${Number.isFinite(gain) ? " · " + pct(gain) + " gain" : ""}`
      : "Estimate unavailable for this move";
    const label = e.seat ? "At play · Bot" : settings.displayed === false
      ? "At play · Completed before display" : settings.displayed ? "At play · Advice shown" : "At play · Advice";
    const details = [
      settings.checkpoint && "Checkpoint " + settings.checkpoint.slice(0, 12),
      settings.automatic === true ? "Automatic" : settings.automatic === false ? "On demand" : "",
      Number.isFinite(settings.elapsed_ms) && Math.round(settings.elapsed_ms) + " ms elapsed",
      settings.tree_visits != null && settings.tree_visits + " visits",
    ].filter(Boolean);
    const rows = groups.map(({actions, row, chosen}) =>
      `<tr class="${chosen ? "chosen" : ""}"><td>${actions.map(move).join(" ")}${chosen ? " · Played" : ""}</td>
       <td>${pts(row.ev)}</td><td>${pct(row.positive)}</td><td>${esc(row.samples ?? "—")}</td></tr>`).join("");
    const table = rows && !single ? `<table><thead><tr><th>Move</th><th>Pts</th><th>Gain</th><th>Samples</th></tr></thead><tbody>${rows}</tbody></table>` : "";
    return `<div class="at-play">${sourceLine(label, live.origin)}<b>${estimate}</b>
      ${details.length || table ? `<details><summary>Recorded at play</summary><small>${esc(details.join(" · "))}</small>${table}</details>` : ""}</div>`;
  }

  function positionControl(e, i) {
    const p = e.position;
    if (!p) return "";
    const saved = p.saved && !(state.fixed ? e.fixed_origin : e.analysis_origin) ? `<small data-review-state="done">Saved analysis · ${p.saved}s per view${p.saved_model ? " · " + esc(p.saved_model) : ""}</small>` : "";
    const model = p.model ? " · " + esc(p.model) : "";
    if (data.read_only) return saved;
    const viewName = field => field === "fixed" ? "Actual deal only" : "Player view only";
    if (p.state === "queued" || p.state === "running") {
      const current = p.state === "running" && p.stage && Number.isFinite(p.elapsed);
      const clock = current ? Math.min(p.elapsed, p.seconds) : 0;
      const label = current ? esc(p.stage) + " · " + clock + "s / " + p.seconds + "s" : "";
      const bar = `<progress aria-label="Analysis time for this stage" max="${p.seconds}" ${current ? 'value="' + clock + '"' : ""}></progress>`;
      const scope = p.target ? viewName(p.target) : `${p.done}/${p.total ?? 2} views`;
      return saved + `<p role="status" data-review-state="${p.state}">${p.state === "queued" ? "Queued" : "Running"} · ${scope} · ${p.seconds}s${p.target ? "" : " per view"}${model}</p>${bar}<small>${label}</small>`;
    }
    const failed = p.state?.startsWith("error");
    const retry = p.error ? `<p role="status" data-review-state="${failed ? "error" : "paused"}">${failed ? "Error" : "Paused"} · ${esc(p.error)}</p>` : "";
    const waiting = root.request?.index === i;
    const views = p.total === 1 ? "Player view only" : "Player view and actual deal";
    const field = state.fixed ? "fixed" : "analysis";
    const deeper = p.deeper?.[field];
    const request = (label, seconds, engine, attribute = "") =>
      `<p>Just this ${e.kind} · ${attribute ? viewName(field) : views}${engine} · up to <b>${seconds}s${attribute ? "" : " per view"}</b></p>
       <button data-position="${i}" ${attribute} data-token="${data.token}" ${root.request ? "disabled" : ""}>${waiting ? "Requesting…" : label}</button>`;
    let html = saved + retry;
    if (deeper) {
      html += request("Deeper analysis", deeper.seconds, " · " + esc(deeper.label), `data-deeper="${field}"`);
    }
    if (p.requestable && !(deeper && deeper.seconds === p.seconds && deeper.label === p.model)) {
      html += request(p.reuse ? "Show saved position" : "Analyze this position", p.seconds, model);
    }
    return html;
  }

  function coaching(e, i, groups, top) {
    if (e.kind === "end") {
      const total = scores[0];
      return `<h2>${pts(total, 0)} points</h2><small>Final settlement</small>${contractResult(data, e.won)}
        <table><thead><tr><th>Seat</th><th>Tricks</th><th>Points</th></tr></thead><tbody>${names.map((name, p) => `<tr><td>${esc(name)}</td><td>${e.won[p] ?? "—"}</td><td>${pts(scores[p], 0)}</td></tr>`).join("")}</tbody></table>`;
    }
    let html = `<small>${esc(e.label)} · ${esc(names[e.seat])}</small><h2>${move(e.action)}</h2>`;
    html += state.fixed ? sourceLine("Hindsight", e.fixed_origin) : sourceLine("Review", e.analysis_origin);
    if (e.kind === "exchange") {
      html += `<p>${esc(names[data.dealer])} is the dealer. Turned card · ${move(data.turned)}.</p>`;
      if (e.forced) html += "<p>Compulsory swap. Only another Miserie declarer can refuse.</p>";
      else if (e.context) html += "<p>Options use the acting seat’s expected points. The search assumes co-declarers refuse and the dealer keeps after a refusal. A new request is reviewed separately.</p>";
    }
    if (!e.context) {
      html += `<p>${e.kind === "exchange" ? (e.forced ? "Both destinations are now public." : "This recording has no estimate for that exchange.") : e.kind === "declare" ? "This declaration precedes the bidding." : "This archive does not contain the cards needed to review this seat."}</p>`;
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
    const match = top?.chosen;
    const contender = (o) => o.contender && o.paired !== false;
    const challengers = groups.filter((g) => !g.top && contender(g.row));
    let status = data.read_only ? "Read-only" : "Not reviewed";
    if (!state.fixed && e.coaching) status = e.coaching;
    else if (e.forced) status = "Forced";
    else if (groups.length || Number.isFinite(r?.actual)) status = state.fixed ? "Hindsight" : "Saved estimate";
    let badge = `<span class="badge ${status === "Revisit" ? "warn" : ""}">${esc(status)}</span>`;
    if (!groups.length && !e.forced) {
      const hasNotice = e.position?.error || ["queued", "running"].includes(e.position?.state);
      badge = hasNotice ? "" : `<span data-review-state="none">${esc(status)}</span>`;
    }
    html += `<div class="summary">${badge} ${esc(e.context)}</div>`;
    if (e.seat !== 0 && groups.length)
      html += `<small>Estimates for <b>${player}</b></small>`;
    html += positionControl(e, i);
    if (!groups.length) {
      if (Number.isFinite(r?.actual)) return html + `<p>${pts(r.actual)} pts expected · Saved summary</p>`;
      if (e.position && !data.read_only && !e.analysis && !e.fixed) return html;
      return html + "<p>No estimate saved for this turn in this view.</p>";
    }

    const policy = !state.fixed && e.kind === "bid" && r.options?.find(
      o => Number.isFinite(o.meegaan_probability) || Number.isFinite(o.vraag_probability)
    );
    if (policy) {
      const joining = Number.isFinite(policy.meegaan_probability);
      const rate = joining ? policy.meegaan_probability : policy.vraag_probability;
      html += `<p><b>Trained bidder · ${move(policy.name)}</b><br><small>${joining ? "Meegaan" : "Vraag"} selection probability ${pct(rate)}. This review samples one choice. Grades use expected points.</small></p>`;
    }
    const chosen = picked(e);
    const gain = (o) => r.initial ? "" : `<small>${pct(o?.positive)} chance of gaining points</small>`;
    const groupLabel = (actions) => actions.map((name) =>
      actions.length > 1 && name === e.action ? card(name, "mini current") : move(name)
    ).join(" ");
    if (match || e.forced) {
      html += `<p><b>${pts(r.actual)} pts expected</b>${gain(chosen)}</p>`;
    } else {
      if (r.initial)
        html += "<p><b>Initial comparison</b> · The chosen bid missed the shortlist. Both point estimates below use the original samples.</p>";
      html += `<div class="compare"><div>${e.seat === 0 ? "Your choice" : "Chosen move"}<b>${move(e.action)}</b>${pts(r.actual)} pts expected${gain(chosen)}</div><div>${policy ? "Points benchmark" : "Engine choice"}<b>${groupLabel(top?.actions ?? [r.best])}</b>${pts(r.preferred)} pts expected${gain(top?.row)}</div></div>`;
      const note = state.fixed ? "" : e.note;
      html += `<p><b>${comparison(r, r.gap)}</b>${note ? " · " + esc(note) : ""}</p>`;
      if (!r.initial && !r.unresolved && r.paired !== false && chosen?.positive > top?.row.positive && r.gap > 0)
        html += "<p>The chosen move gained points more often in these samples. The engine favours the higher average payout.</p>";
      if (r.repeat && !state.fixed)
        html += `<small>Independent recheck · ${move(r.repeat.best)} · ${comparison(r.repeat, r.repeat.gap)}</small>`;
    }
    if (challengers.length) {
      const more = challengers.length > 3 ? ` · ${challengers.length - 3} more below` : "";
      html += `<p><b>Still in contention</b> · ${challengers.slice(0, 3).map((g) => groupLabel(g.actions)).join(" · ")}${more}</p>`;
    }
    if (groups.some((g) => (g.top || g.chosen) && g.row.samples === 1))
      html += "<p>Only one sample. The estimate can change substantially with more draws.</p>";
    const grouped = groups.some((g) => g.actions.length > 1);
    html += `<div class="legend">${grouped ? "Grouped options" : "Estimates"} ${help("estimates", "How to read estimates",
      (grouped ? "Private cards of one suit with no live rank between them share one estimate. Ranks played in completed tricks no longer separate them. " : "") +
      "Options are sorted by average payout (Pts), highest first. Gain is the chance of scoring above zero. Each option has its own sample count. Paired gaps use shared deals only. SE measures sampling error in points and excludes model bias. A dash means unavailable.")}</div>`;
    const options = groups.map(({ row: o, actions, chosen, top }) => {
      const stage = e.kind === "bid" ? bidStage(o) : o.pruned_early ? "Stopped early" : "";
      const leader = o.ev === groups[0].row.ev ? "Top" : policy ? "Points benchmark" : "Engine choice";
      const labels = [chosen && (e.kind === "card" ? "Played" : "Chosen"), top ? leader : contender(o) && "Contender", stage].filter(Boolean).join(" · ");
      const error = !o.exact && o.samples !== 1 && Number.isFinite(o.standard_error)
        ? o.standard_error.toFixed(2)
        : "—";
      const samples = o.exact ? "Exact" : esc(o.samples ?? "—");
      const style = chosen ? "chosen" : top ? "leading" : "";
      let row = `<tr class="${style}"><td>${groupLabel(actions)}<small>${labels}</small></td>
        <td>${pts(o.ev)}</td><td>${pct(o.positive)}</td><td>${error}</td><td>${samples}</td></tr>`;
      const detail = [];
      if (!top && o.paired != null) detail.push(comparison(o, o.paired_gap));
      if (e.kind === "bid") {
        if (o.confirmation_samples > 0) {
          if (o.initial_samples) detail.push(`${esc(o.initial_samples)} initial draws`);
          detail.push(`${esc(o.confirmation_samples)} recheck draws`);
        }
        if ((o.confirmed || o.confirmation_samples > 0) && Number.isFinite(o.initial))
          detail.push(`Initial ${pts(o.initial)} pts`);
        if (Number.isFinite(o.stands)) detail.push(`Stands ${pct(o.stands)}`);
        if (Number.isFinite(o.success)) detail.push(`If it stands, ${pct(o.success)} success and ${pts(o.standing_points)} pts on average`);
      }
      if (detail.length) row += `<tr class="conditional ${style}"><td colspan="5">${detail.join(" · ")}</td></tr>`;
      return row;
    }).join("");
    return html + `<div class="options" tabindex="0" role="region" aria-label="Estimates for ${player}"><table><thead><tr><th>Option (${groups.length})</th><th>Pts</th><th>Gain</th><th>SE</th><th>Samples</th></tr></thead><tbody>${options}</tbody></table></div>`;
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
            const mark = !state.fixed && moveMark(e, data.pending);
            return go(
              first + k,
              `<small>${esc(name)}</small> ${bidText(e.action, first + k <= state.i && displaced(e, state.i+1))}${mark ? `<span aria-hidden="true" class="${mark[0] === "!" ? "warning" : "mark"}">${mark[0]}</span>` : ""}`,
              e.label + " · " + name + " " + e.action + (mark ? " · " + mark[1] : ""),
              e.seat === 0 && e.context ? "mine" : "",
            );
          })
          .join("");
        return `<div class="round${active ? " selected" : ""}" role="group" aria-label="${esc(label)}" data-to="${first}">${jump}${actions}</div>`;
      })
      .join("");
  }

  // Progress elsewhere can change the snapshot without changing this screen.
  // Keep the new navigation handlers, but leave the mounted controls alone.
  function mount(html, reuse) {
    if (reuse && root.markup === html && root.firstElementChild) return false;
    root.innerHTML = html;
    root.markup = html;
    return true;
  }

  function question(i) {
    const e = events[i];
    const menu = menuFor(e);
    const bids = e.kind === "bid";
    const prior = events.slice(0, i);
    const opening = prior.find(t => t.kind === "card")?.action;
    const choices = bids ? `<div class="retry-bids">${menu.map((name, id) =>
      `<button data-id="${id}">${move(name)}</button>`).join("")}</div>` : "";
    const log = rounds.filter(r => r.first < i).map(r =>
      `<div class="prior"><small>${esc(r.label)}</small>${r.moves.slice(0, i - r.first).map(t =>
        `<span>${esc(names[t.seat])} ${bidText(t.action, displaced(t, i))}</span>`).join("")}</div>`).join("");
    const prompt = menu.length ? bids ? "Choose a bid" : "Choose a card" : "No saved alternatives in this version";
    const html = `<header><div><h1>${modeTag(data.source === "manual", data.session_id, data.game_no)}
      ${bids ? "Bidding" : esc(data.contract)}</h1>${dealInfo(data, bids, opening)}</div>
      <button data-exit>Back to replay</button></header>
      <div class="workspace"><main>${table(e, i, null, menu)}</main>
      <aside aria-live="polite"><small>Try again · ${esc(e.label)}</small><h2>${prompt}</h2>${choices}
      ${log ? `<section class="prior-log" aria-label="Earlier moves">${log}</section>` : ""}</aside></div>`;
    mount(html, true);
  }

  function feedback(e, groups, top) {
    const answer = root.retry.answer;
    const picked = groups.find(g => g.actions.includes(answer));
    const row = picked?.row;
    const best = top?.actions.map(move).join(" ") ?? "—";
    let status;
    if (!row || !top) status = "Comparison unavailable";
    else if (answer === e.action && e.coaching) status = e.coaching;
    else if (picked === top) status = top.actions.length > 1 ? "Equivalent top choice" : "Top estimate";
    else if (!row.paired || !Number.isFinite(row.paired_gap)) status = "No paired comparison saved";
    else status = row.unresolved ? "Unresolved" : "Saved comparison";
    const gap = picked !== top && row?.paired && Number.isFinite(row.paired_gap) ? comparison(row, row.paired_gap) : "";
    return `<div class="feedback" role="status"><b>Your retry · ${move(answer)}</b> · ${esc(status)}
      ${picked?.chosen ? `<div>${answer === e.action ? "Same as played" : "Equivalent to the card played"}</div>` :
        `<div>${pts(row?.ev)} pts expected · ${pct(row?.positive)} gain</div>
        ${picked !== top ? `<div>Top · ${best} · ${pts(top?.row.ev)} pts expected</div>` : ""}
        ${gap ? `<b>${gap}</b>` : ""}`}
      ${exercises.length > 1 ? `<button data-try="${next(exercises, state.i)}">Try next decision</button>` : ""}
      </div>`;
  }

  function paint(remember = true) {
    if (root.retry && !root.retry.answer) {
      root.help = null;
      return question(root.retry.i);
    }
    const i = state.i,
      e = events[i];
    const groups = optionGroups(e, estimate(e));
    const top = groups.find((g) => g.top);
    const sameMove = root.lastKey === data.key && root.lastRevision === data.revision &&
      root.lastIndex === i && root.lastMode === state.fixed;
    const helpState = sameMove && root.help?.current();
    // Detached nodes lose scroll offsets. Read these before replacing the DOM.
    const previous = sameMove && root.querySelector?.(".options");
    const scrollTop = previous?.scrollTop;
    const scrollLeft = previous?.scrollLeft;
    const recorded = sameMove && root.querySelector?.(".at-play details");
    const recordedLeft = recorded?.scrollLeft;
    const listTop = sameMove ? root.querySelector?.(".moveset")?.scrollTop : null;
    const focus = root.getRootNode?.().activeElement;
    const inside = focus && root.contains(focus);
    const focusArea = inside && focus.closest(".moveset, .graph, nav, .switch, .options");
    const focusIndex = focusArea ? [...focusArea.querySelectorAll("button")].indexOf(focus) : -1;
    try {
      if (remember && !root.retry) sessionStorage.setItem(storage, JSON.stringify(state));
    } catch {}
    const switches = `<div class="switch"><button data-mode="personal" aria-pressed="${!state.fixed}">Player view</button><button data-mode="fixed" aria-pressed="${state.fixed}" ${data.available ? "" : "disabled"}>Actual deal</button>${help("view", "How review views differ", "Player view uses the acting player’s hand and public information at that turn. Actual deal uses all hands and simulates future moves. Only player view contributes to coaching.")}</div>`;
    const note = !data.available
      ? "Actual deal unavailable · not all four hands were recorded."
      : state.fixed
        ? "Hindsight only · All hands revealed"
        : "";
    const html = `<header><div><h1>${modeTag(data.source === "manual", data.session_id, data.game_no)} ${esc(data.contract)} <span>Your result ${pts(scores[0], 0)} pts</span></h1>${dealInfo(data, e.kind === "bid" || e.kind === "declare", events.find((t) => t.kind === "card")?.action)}${state.fixed ? "" : " · " + flagged.length + (flagged.length === 1 ? " choice" : " choices") + " to revisit"}</div>${switches}</header>
      ${note ? `<p class="note">${note}</p>` : ""}
      <div class="workspace"><main>${table(e, i, top)}
      <nav>${go(0, "⇤", "First move")}${go(i - 1, "←", "Previous move")}<strong>${i + 1} / ${last + 1}</strong>${go(i + 1, "→", "Next move")}${go(last, "⇥", "Final score")}
      ${own.length ? go(next(own, i), "My turn", "Next personal decision") : ""}
      ${!state.fixed && exercises.length ? exercises.includes(i) ? `<button data-try="${i}">Try again</button>`
        : `<button data-try="${next(exercises, i)}">Try next decision</button>` : ""}
      ${flagged.length && !state.fixed ? go(next(flagged, i), "Revisit !", "Jump to flagged choice", "warn") : ""}</nav>
      </main><aside aria-live="polite">${root.retry ? feedback(e, groups, top) : ""}${coaching(e, i, groups, top)}${atPlay(e)}</aside>${chart(i)}</div>
      <section class="moves"><small>Move list ${help("moves", "Move list and coaching", "Select a move or use ← and →. ! means two paired player-view searches confirmed a better choice. = means equivalent top choices. ? means unresolved. ↔ means the recheck preferred another move. … means pending. Forced moves are excluded. Gaps overlap and cannot be added.")}</small><div class="moveset">${history()}</div></section>`;
    if (!mount(html, sameMove)) return;
    const details = recorded && root.querySelector(".at-play details");
    if (details && recorded.open) {
      details.open = true;
      details.scrollLeft = recordedLeft;
    }
    const active = root.querySelector?.(".moveset [aria-current]");
    if (active) {
      const list = active.closest(".moveset");
      list.scrollTop =
        listTop ?? active.offsetTop - list.clientHeight / 2 + active.offsetHeight / 2;
    }
    const options = root.querySelector?.(".options");
    if (options && previous) {
      options.scrollTop = scrollTop;
      options.scrollLeft = scrollLeft;
    }
    root.lastKey = data.key;
    root.lastRevision = data.revision;
    root.lastIndex = i;
    root.lastMode = state.fixed;
    if (inside) {
      let destination = root;
      if (focus.closest(".help")) destination = sameMove && root.querySelector(`[aria-describedby="${focus.getAttribute("aria-describedby")}"]`);
      else if (focus === recorded?.firstElementChild) destination = details?.querySelector("summary");
      else if (sameMove && focus.hasAttribute?.("data-position")) destination = root.querySelector("[data-position]");
      else if (focusArea?.matches("nav, .switch, .moveset")) {
        const selector = focusArea.matches("nav") ? "nav" : "." + focusArea.className;
        destination = root.querySelectorAll(selector + " button")[focusIndex];
      } else if (focusArea?.matches(".options")) destination = options;
      else if (focusArea?.matches(".graph")) {
        const series = focus.closest(".series");
        const index = [...focusArea.querySelectorAll(".series")].indexOf(series);
        destination = root.querySelectorAll(".series")[index]?.querySelector(`button[data-to="${focus.dataset.to}"]`);
      }
      (destination && !destination.disabled ? destination : root).focus({ preventScroll: true });
    }
    // Restoring focus must not reopen help dismissed with Escape.
    root.help = bindHelp(root, helpState);
  }
  root.tabIndex = 0;
  function retryAction(button) {
    if (button.dataset.try != null && !state.fixed) {
      const i = Number(button.dataset.try);
      if (!exercises.includes(i)) return;
      root.retry = { key:data.key, revision:data.revision, i };
    } else if (root.retry && !root.retry.answer) {
      if (button.dataset.exit != null) root.retry = null;
      else {
        const i = root.retry.i;
        const answer = menuFor(events[i])[Number(button.dataset.id)];
        if (!answer) return;
        root.retry.answer = answer;
        state.i = i;
      }
    } else return;
    paint(false);
    root.focus?.({preventScroll:true});
    root.scrollIntoView?.({block:"start"});
  }
  root.onclick = (event) => {
    const button = event.target.closest("button, .round");
    if (!button || button.disabled || (root.contains && !root.contains(button))) return;
    if (button.dataset.try != null || (root.retry && !root.retry.answer)) return retryAction(button);
    if (button.dataset.id != null || button.dataset.exit != null) return;
    if (button.dataset.position != null) {
      const index = Number(button.dataset.position);
      const p = events[index]?.position;
      const field = button.dataset.deeper;
      const allowed = field ? field === (state.fixed ? "fixed" : "analysis") && p?.deeper?.[field] : p?.requestable;
      if (root.request || root.view !== state || index !== state.i || !allowed ||
          !data.token || data.token !== button.dataset.token || data.read_only) return;
      root.request = { token: data.token, index };
      if (field) root.request.deeper = field;
      button.disabled = true;
      button.textContent = "Requesting…";
      setTriggerValue("position", root.request);
      return;
    }
    const jump = button.closest?.(".moveset, .graph");
    root.retry = null;
    if (button.dataset.mode) state.fixed = button.dataset.mode === "fixed" && data.available;
    else state.i = Number(button.dataset.to);
    paint();
    if (jump) {
      const workspace = root.querySelector(".workspace");
      if (workspace.getBoundingClientRect().top < 65) workspace.scrollIntoView({ block: "start" });
    }
  };
  root.onkeydown = (event) => {
    if (root.retry && !root.retry.answer) {
      if (event.key === "Escape") retryAction({dataset:{exit:""}});
      return;
    }
    if (event.key === "Escape") return root.help.close();
    if (event.altKey || event.ctrlKey || event.metaKey || event.target?.closest(".options")) return;
    const destination = { ArrowRight: state.i + 1, ArrowLeft: state.i - 1, Home: 0, End: last }[event.key];
    if (destination == null) return;
    event.preventDefault();
    root.retry = null;
    state.i = Math.min(last, Math.max(0, destination));
    paint();
  };
  paint();
  root.snapshot = snapshot;
}
