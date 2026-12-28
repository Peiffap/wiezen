import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

test("the bid slider keeps stopped samples separate from fresh rechecks", () => {
  const page = readFileSync(new URL("../experiments/search_profile.html", import.meta.url), "utf8");
  const script = page.split("<script>")[1].split("</script>")[0];
  const elements = {};
  const document = { getElementById: (id) => (elements[id] ??= { selectedIndex: 0, add() {} }) };
  const labels = ["Solo H", "Solo C", "Pass"];
  const samples = (...counts) => counts.map((n) => [n, n, 0, null, n, n]);
  const row = {
    hand: [], turned: "D8", title: "Test", phase: "bid", selected: "Pass",
    ms: 100, elapsed_ms: 100, visits: 40, actor: 3, labels,
    declaration: ["Troel", 1], public_bids: [[2, "Pass"]],
    options: labels.map((name) => ({ name, later_ms: 0, ms: 12 })),
    frames: [[50, false, samples(3, 10, 10)], [100, true, samples(0, 7, 7)]],
  };
  runInNewContext(script.replace("__DATA__", JSON.stringify([row])), { document, Option: class {} });
  const { grid, time, families } = elements;
  assert.match(elements.context.innerHTML, /Troel · Seat 2.*Seat 3 · Pass.*Acting · Seat 4/);
  const counts = (a, b, total) =>
    grid.innerHTML.replace(/>\s+</g, "><").includes(`<td>${a}</td><td>${b}</td><td>${total}</td>`);
  assert.ok(counts(3, 0, 3));
  assert.ok(counts(10, 7, 17));
  families.checked = true;
  families.onchange();
  assert.ok(counts(13, 7, 20));
  time.value = 0;
  time.oninput();
  assert.ok(counts(13, "—", 13));
});
