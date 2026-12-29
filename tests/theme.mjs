// The same color-scheme inherited from Streamlit applies in all component roots.
// Check the actual CSS palette in both schemes, including adjacent control fills.
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";

const css = ["mode", "table", "archive"]
  .map(name => readFileSync(new URL(`../${name}.css`, import.meta.url), "utf8")).join("\n");
const rgb = (hex) =>
  hex
    .slice(1)
    .match(/../g)
    .map((c) => parseInt(c, 16) / 255);
function luminance(color) {
  const values = color.map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2];
}
function ratio(a, b) {
  const values = [a, b].map((c) => luminance(rgb(c)) + 0.05);
  return Math.max(...values) / Math.min(...values);
}

for (const dark of [false, true]) {
  test(`shared ${dark ? "dark" : "light"} palette keeps suits, actions, teams and focus legible`, () => {
    const theme = css.replace(
      /light-dark\((#[\da-f]{6}), (#[\da-f]{6}|var\(--team\))\)/g,
      (_, light, night) => (dark ? night : light),
    );
    const colors = Object.fromEntries(
      [...theme.matchAll(/--([\w-]+): (#[\da-f]{6});/g)].map(([, k, v]) => [k, v]),
    );
    function check(front, back, min = 4.5) {
      const contrast = ratio(colors[front] ?? front, colors[back] ?? back);
      assert.ok(contrast >= min, `${front} on ${back}: ${contrast.toFixed(2)} < ${min}`);
    }
    const surfaces = dark ? ["#0e1117", "#1d2b31", "#152126"] : ["#ffffff", "#f4f5ef"];
    for (const bg of [...surfaces, "tint", "highlight", "chosen", "hover"]) {
      check("muted", bg);
      check("jade", bg);
      check("focus", bg, 3);
      check("edge", bg, 3);
    }
    const statuses = [...theme.matchAll(/--status: (#[\da-f]+);/g)];
    assert.equal(new Set(statuses.map(([,ink]) => ink)).size, 6);
    for (const [,ink] of statuses) {
      for (const bg of [...surfaces, "hover", "highlight", "tint"]) check(ink,bg);
      check(ink, "track", 3);
    }
    const modes = [...theme.matchAll(/--mode-ink: (#[\da-f]+);\s+--mode-fill: (#[\da-f]+);/g)];
    assert.equal(new Set(modes.map(([,ink]) => ink)).size, 2);
    for (const [,ink,fill] of modes) {
      for (const bg of [...surfaces, fill, "hover"]) check(ink, bg);
      check("muted", fill);
      check("jade", fill);
      for (const [,status] of statuses) check(status,fill);
      for (const [,suit] of theme.matchAll(/--suit: (#[\da-f]+);/g)) check(suit, fill);
    }
    check("on-jade", "jade");
    check("on-jade", "accent-hover");
    check("warning", "warn-bg");
    const suits = [...theme.matchAll(/--suit: (#[\da-f]+);\s+--wash: (#[\da-f]+);/g)];
    assert.equal(suits.length, 4);
    for (const [, suit, wash] of suits) {
      for (const bg of [wash, "chosen", "highlight", "hover", ...surfaces]) check(suit, bg);
      check(dark ? "#07141c" : "#ffffff", suit);
    }
    const teams = [...theme.matchAll(/--team: (#[\da-f]+);\s+--panel: (#[\da-f]+);\s+--marker: ([^;]+);/g)];
    assert.equal(teams.length, 4);
    for (const [, label, panel, marker] of teams) {
      check(label, panel);
      check("#ffffff", panel);
      check(label, dark ? "#154f42" : "#1d624e", 3);
      for (const bg of [...surfaces, "chosen"]) check(dark ? label : marker, bg, 3);
    }
  });
}
