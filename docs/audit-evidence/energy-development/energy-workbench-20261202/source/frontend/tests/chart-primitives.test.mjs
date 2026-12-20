import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { dirname } from "node:path";
import Module from "node:module";
import { build } from "esbuild";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

async function chartModule(plugins = [], external = ["react", "react-dom/server"]) {
  const bundled = await build({ entryPoints: [fileURLToPath(new URL("../src/chartPrimitives.jsx", import.meta.url))],
    bundle: true, write: false, platform: "node", format: "cjs", jsx: "automatic", external, plugins });
  const filename = fileURLToPath(new URL("./chart-render.cjs", import.meta.url));
  const compiled = new Module(filename); compiled.paths = Module._nodeModulePaths(dirname(filename));
  compiled._compile(bundled.outputFiles[0].text, filename);
  return compiled.exports;
}

test("shared bar chart retains existing default order, colors, and missing-value filtering", async () => {
  const { StatBarChart } = await chartModule();
  const html = renderToStaticMarkup(React.createElement(StatBarChart, { color: "green", valueKey: "energy", unit: "kWh", rows: [
    { day: "2026-11-10", energy: 2 }, { day: "2026-11-09", energy: 1 }, { day: "2026-11-08", energy: null },
  ] }));
  assert.match(html, /class="bar-chart green"/);
  assert.ok(html.indexOf("09\/11") < html.indexOf("10\/11"));
  assert.doesNotMatch(html, /08\/11/);
  assert.equal((html.match(/class="bar-hitbox"/g) || []).length, 2);
});

test("opt-in monthly chart keeps missing slots separate from measured zero and marks estimates", async () => {
  const { StatBarChart } = await chartModule();
  const html = renderToStaticMarkup(React.createElement(StatBarChart, { valueKey: "amount", unit: "kWh", preserveMissing: true,
    labelFormatter: (row) => row.month, rows: [
      { day: "2026-03-01", month: "2026-03", amount: null, title: "March: Nincs adat" },
      { day: "2026-02-01", month: "2026-02", amount: 0, title: "February: 0 kWh" },
      { day: "2026-01-01", month: "2026-01", amount: 10, estimated: true, title: "January: ≈ 10 kWh" },
    ] }));
  assert.equal((html.match(/class="bar-hitbox"/g) || []).length, 3);
  assert.equal((html.match(/<rect class="(?:estimated)?"/g) || []).length, 2);
  assert.match(html, /class="estimated"/);
  assert.match(html, /height="0\.0"/);
  assert.match(html, /March: Nincs adat/);
  assert.ok(html.indexOf('>2026-01</text>') < html.indexOf('>2026-03</text>'));
});

test("chart details work by keyboard and touch for zero and missing values", async () => {
  let hover = null;
  const original = globalThis.__chartHooks;
  globalThis.__chartHooks = { useState: () => [hover, (value) => { hover = value; }] };
  try {
    const { StatBarChart } = await chartModule([{ name: "chart-state", setup(builder) {
      builder.onResolve({ filter: /^react$/ }, () => ({ path: "react", namespace: "hooks" }));
      builder.onLoad({ filter: /.*/, namespace: "hooks" }, () => ({ contents: "export const {useState}=globalThis.__chartHooks;" }));
    } }], ["react/jsx-runtime"]);
    const props = { valueKey: "amount", preserveMissing: true, renderTooltip: (row) => React.createElement("span", null, row.title), rows: [
      { day: "2026-03-01", amount: null, title: "Nincs adat" },
      { day: "2026-02-01", amount: 0, title: "0 kWh" },
      { day: "2026-01-01", amount: 10, title: "10 kWh" },
    ] };
    const find = (predicate, node) => {
      if (Array.isArray(node)) { for (const child of node) { const result = find(predicate, child); if (result) return result; } }
      else if (node && typeof node === "object") { if (predicate(node)) return node; return find(predicate, node.props?.children); }
      return null;
    };
    let tree = StatBarChart(props);
    find((node) => node.props?.["aria-label"] === "Nincs adat", tree).props.onFocus();
    tree = StatBarChart(props);
    assert.equal(find((node) => node.props?.className === "chart-tooltip pinned", tree).props.children.props.children, "Nincs adat");
    find((node) => node.type === "svg", tree).props.onPointerDown({ clientX: 373, currentTarget: { getBoundingClientRect: () => ({ left: 0, width: 720 }) } });
    tree = StatBarChart(props);
    assert.equal(find((node) => node.props?.className === "chart-tooltip pinned", tree).props.children.props.children, "0 kWh");
  } finally { globalThis.__chartHooks = original; }
});

test("meter chart uses elapsed time and breaks communication gaps without changing sensor defaults", async () => {
  const { StatNormalizedMultiLineChart: Chart } = await chartModule();
  const props = { rows: [
    {ts:'2026-12-01T10:00:00Z',power:0},
    {ts:'2026-12-01T10:01:00Z',power:30},
    {ts:'2026-12-01T10:10:00Z',power:0}],
    series:[{key:'power',label:'W',color:'yellow'}] };
  const meter=renderToStaticMarkup(React.createElement(Chart,{...props,timeScale:true,maxGapMs:180000}));
  assert.match(meter,/d="M 46\.0 [\d.]+ L 111\.2 [\d.]+ M 698\.0/);
  const sensor=renderToStaticMarkup(React.createElement(Chart,props));
  assert.match(sensor,/d="M 46\.0 [\d.]+ L 372\.0 [\d.]+ L 698\.0/);
  assert.doesNotMatch(meter,/NaN|Infinity/);
});
