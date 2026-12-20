import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { dirname } from "node:path";
import Module from "node:module";
import { build } from "esbuild";
import React from "react";
import { historyRows, readingDraft } from "../src/features/utility/utilityModel.mjs";

async function harness() {
  const report = { start: "2026-01-01", end: "2027-01-01", value: 0, daily_average: 0, covered_days: 1, missing_days: 0, monthly: [] };
  const data = { ok: true, today: "2026-11-10", meters: [
    { id: 1, name: "Villanyóra", kind: "electricity", dual_register: true, register: "Vételezés", serial: "", unit: "kWh",
      billing_month: 8, billing_day: 28, reminder_enabled: false, reminder: { due: false }, report, export_report: report,
      readings: [{ id: 11, meter_id: 1, read_on: "2026-11-01", value: "100", export_value: "200", is_replacement: false }], intervals: [] },
    { id: 2, name: "Gázóra", kind: "gas", dual_register: false, register: "", serial: "", unit: "m³",
      billing_month: 1, billing_day: 1, reminder_enabled: true, reminder: { due: false, next_on: "2026-12-09" }, report,
      readings: [{ id: 21, meter_id: 2, read_on: "2026-10-21", value: "100", is_replacement: false }], intervals: [] },
  ] };
  const slots = [], effects = [], requests = [];
  let cursor = 0, dirty = false, tree;
  const original = Object.fromEntries(["window", "__utilityReact", "__utilityHooks", "__utilityApi"].map((key) => [key, globalThis[key]]));
  globalThis.__utilityReact = React;
  globalThis.window = { dispatchEvent() {} };
  globalThis.__utilityHooks = {
    useState(initial) { const index = cursor++; if (!slots[index]) slots[index] = { value: typeof initial === "function" ? initial() : initial };
      return [slots[index].value, (value) => { slots[index].value = typeof value === "function" ? value(slots[index].value) : value; dirty = true; }]; },
    useRef(initial) { const index = cursor++; if (!slots[index]) slots[index] = { current: initial }; return slots[index]; },
    useEffect(callback, deps) { const index = cursor++; if (!slots[index] || deps.some((value, at) => !Object.is(value, slots[index].deps[at]))) {
      effects.push(() => { slots[index]?.cleanup?.(); slots[index] = { deps, cleanup: callback() }; });
    } },
  };
  globalThis.__utilityApi = async (path, options = {}) => {
    requests.push({ path, options });
    if (!options.method) return structuredClone(data);
    const match = path.match(/\/meters\/(\d+)\/readings(?:\/(\d+))?$/);
    assert.ok(match, path);
    const meter = data.meters.find((item) => item.id === Number(match[1]));
    if (options.method === "POST") {
      meter.readings.push({ ...JSON.parse(options.body), id: 22, meter_id: meter.id });
    } else if (options.method === "DELETE") {
      meter.readings = meter.readings.filter((row) => row.id !== Number(match[2]));
    } else { throw new Error("Unexpected mutation: " + options.method); }
    return { ok: true, id: 22 };
  };
  const bundled = await build({ entryPoints: [fileURLToPath(new URL("../src/features/utility/Utility.jsx", import.meta.url))],
    bundle: true, write: false, platform: "node", format: "cjs", jsx: "automatic", external: ["react/jsx-runtime", "lucide-react"],
    plugins: [{ name: "utility-hooks", setup(builder) {
      // Energy, live P1 and Growatt components have their own tests; this harness exercises manual meter state.
      builder.onResolve({ filter: /(?:EnergyHistory|P1LiveChart|P1PhaseStats|ElectricitySaldo|GrowattProductionTile)$/ }, () => ({ path: "energy", namespace: "child" }));
      builder.onLoad({ filter: /.*/, namespace: "child" }, () => ({ contents: "export default function EnergyHistory(){return null;}" }));
      builder.onResolve({ filter: /^react$/ }, () => ({ path: "react", namespace: "hooks" }));
      builder.onLoad({ filter: /.*/, namespace: "hooks" }, () => ({ contents: "export default globalThis.__utilityReact; export const {useState,useEffect,useRef}=globalThis.__utilityHooks;" }));
      builder.onResolve({ filter: /apiClient$/ }, () => ({ path: "api", namespace: "api" }));
      builder.onLoad({ filter: /.*/, namespace: "api" }, () => ({ contents: "export const api=(...args)=>globalThis.__utilityApi(...args);" }));
    } }] });
  const filename = fileURLToPath(new URL("./utility-history-render.cjs", import.meta.url));
  const compiled = new Module(filename); compiled.paths = Module._nodeModulePaths(dirname(filename));
  compiled._compile(bundled.outputFiles[0].text, filename);
  function render() { do { dirty = false; cursor = 0; tree = compiled.exports.default({}); while (effects.length) effects.shift()(); } while (dirty); }
  async function settle() { for (let index = 0; index < 16; index++) { await Promise.resolve(); if (dirty) render(); } }
  function find(predicate, node) {
    if (Array.isArray(node)) { for (const child of node) { const found = find(predicate, child); if (found) return found; } }
    else if (node && typeof node === "object") { if (predicate(node)) return node; return find(predicate, node.props?.children); }
    return null;
  }
  render(); await settle();
  return { requests, component: (name, kind) => find((node) => node.type?.name === name && (!kind || node.props?.meters?.[0]?.kind === kind), tree),
    manualPanel: () => find((node) => node.props?.className === "panel utility-electricity-manual", tree),
    selectedName: () => find((node) => node.props?.id === "utility-gas-readings-title", tree).props.children[0],
    async act(callback) { callback(); if (dirty) render(); await settle(); },
    close() { for (const slot of slots) slot?.cleanup?.(); for (const [key, value] of Object.entries(original)) globalThis[key] = value; },
  };
}

test("saving gas preserves separate gas and electricity histories", async () => {
  const h = await harness();
  try {
    assert.equal(h.selectedName(), "Gázóra");
    const electricity = h.component("ReadingHistory", "electricity").props;
    assert.deepEqual(historyRows(electricity.meters, electricity.visibleKinds).map((row) => row.id), ["1:11"]);
    await h.act(() => h.component("ReadingHistory", "electricity").props.onToggle("electricity", false));
    const gas = h.component("ReadingForms", "gas").props.meters[0];
    await h.act(() => h.component("ReadingForms", "gas").props.onSave(gas, { ...readingDraft("2026-11-10"), value: "125" }, null));
    assert.equal(h.selectedName(), "Gázóra");
    assert.equal(h.component("ReadingHistory", "electricity").props.visibleKinds.electricity, false);
    assert.equal(h.requests.find((request) => request.options.method === "POST").path, "/api/utility/meters/2/readings");
    const history = h.component("ReadingHistory", "gas").props;
    assert.deepEqual(historyRows(history.meters, history.visibleKinds).map((row) => row.id), ["2:22", "2:21"]);
  } finally { h.close(); }
});

test("gas deletion uses its own endpoint and confirmation, preserving electricity readings", async () => {
  const h = await harness();
  try {
    const history = h.component("ReadingHistory", "gas").props;
    const gas = historyRows(history.meters, history.visibleKinds)[0];
    await h.act(() => h.component("ReadingHistory", "gas").props.onDelete(gas));
    assert.equal(h.component("ReadingHistory", "gas").props.pendingDelete.meter.id, 2);
    assert.equal(h.component("ReadingHistory", "electricity").props.pendingDelete, null);
    await h.act(() => h.component("ReadingHistory", "gas").props.onConfirmDelete());
    assert.equal(h.requests.find((request) => request.options.method === "DELETE").path, "/api/utility/meters/2/readings/21");
    assert.equal(h.component("ReadingHistory", "gas").props.meters[0].readings.length, 0);
    assert.equal(h.component("ReadingHistory", "electricity").props.meters[0].readings[0].id, 11);
  } finally { h.close(); }
});

test("manual electricity starts collapsed while gas forms and chart remain separate", async () => {
  const h = await harness();
  try {
    assert.equal(h.manualPanel().type, "details");
    assert.equal(h.manualPanel().props.open, undefined);
    assert.equal(h.component("GasConsumptionChart").props.meter.id, 2);
    assert.equal(h.component("ReadingForms", "gas").props.meters.length, 1);
    assert.equal(h.component("ReadingForms", "electricity").props.meters.length, 1);
    await h.act(() => h.component("ReadingHistory", "gas").props.onToggle("gas", false));
    assert.equal(h.component("GasConsumptionChart").props.meter.kind, "gas");
    assert.equal(h.component("ReadingHistory", "electricity").props.visibleKinds.electricity, true);
  } finally { h.close(); }
});
