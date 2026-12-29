export default function ({parentElement, data, setTriggerValue}) {
  const root = parentElement.querySelector("#entry");
  const restoreFocus = pickerFocus(root, data.token);
  // A fast sequence of clicks can outrun a server round trip. Every event
  // carries the whole selection and newer local clicks win over late echoes.
  const pending = root.pending;
  let revision = data.revision;
  let selected = data.selected;
  if (pending?.token === data.token && pending.revision > revision) {
    selected = pending.cards;
    revision = pending.revision;
  }
  const picked = new Set(selected);
  function paint() {
    const full = picked.size >= data.limit && data.limit > 1;
    const actions = new Map((full ? [...picked] : data.available).map((c) => [c,c]));
    for (const c of picked) actions.set(c,c);
    const count = `${picked.size} / ${data.limit}`;
    const known = data.known.map((cards,p) => {
      if (!cards.length || (p === data.seat && data.limit === 13)) return "";
      return otherHand(`${data.names[p]} · ${cards.length} known`,cards);
    }).join("");
    root.innerHTML = `<header><h2>${modeTag(true)} ${esc(data.title)}</h2><strong aria-live="polite">${count}</strong></header>
      <p class="note">${data.limit === 1 ? "Select a card or replace your choice." : "Select cards to add them. Select again to remove."}${data.locked ? " The dealer keeps the turned card." : ""}</p>
      ${cardRows(actions, { picked, locked: data.locked })}
      ${known ? '<div class="known">' + known + "</div>" : ""}`;
    for (const button of root.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(picked.has(button.dataset.id)));
    }
  }
  paint();
  restoreFocus();
  root.onclick = (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    const c = button.dataset.id;
    if (c === data.locked) return;
    if (picked.has(c)) picked.delete(c);
    else {
      if (!data.available.includes(c)) return;
      if (data.limit === 1) picked.clear();
      if (picked.size >= data.limit) return;
      picked.add(c);
    }
    const cards = [...picked].sort((a,b) => order(a)-order(b));
    root.pending = {token: data.token, revision: ++revision, cards};
    paint();
    restoreFocus(c);
    setTriggerValue("edit", root.pending);
  };
}
