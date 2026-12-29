import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

test("the filtered download preserves adjacent unsigned 64-bit deal seeds", async () => {
  const page = readFileSync(new URL("../experiments/ordered_report.html", import.meta.url), "utf8");
  const script = page.split("<script>")[1].split("</script>")[0];
  const seeds = [0n, 1n].map(i => String((0xd981n << 48n) + i));
  const data = {
    panels: { natural: { stages: [] } },
    cases: seeds.map((seed, i) => ({
      seed, id: "deal" + i, cohort: "natural", phase: "bid", stages: ["later"],
      contract: "Auction", actor: 2, A: {}, B: {},
    })),
  };
  const elements = { panel: { value: "natural" } };
  const document = {
    getElementById: id => (elements[id] ??= { value: "" }),
    querySelectorAll: () => [],
    createElement: () => ({ click() {} }),
  };
  let file;
  const URLMock = { createObjectURL(blob) { file = blob; } };
  runInNewContext(script.replace("__DATA__", JSON.stringify(data)), {
    document, URL: URLMock, Blob, setTimeout() {},
  });
  elements.download.onclick();
  assert.deepEqual(JSON.parse(await file.text()).map(r => r.seed), seeds);
  elements.query.value = seeds[1];
  elements.query.oninput();
  elements.download.onclick();
  assert.deepEqual(JSON.parse(await file.text()).map(r => r.seed), seeds.slice(1));
});
