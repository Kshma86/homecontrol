import assert from "node:assert/strict";
import { test } from "node:test";
import { readFile } from "node:fs/promises";
import { budapestToday, historyRows, quantity, readingDraft } from "../src/features/utility/utilityModel.mjs";
import { build } from "esbuild";
import Module from "node:module";
import { fileURLToPath } from "node:url";
import { dirname } from "node:path";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

async function components() {
  const bundled = await build({ entryPoints: [fileURLToPath(new URL("../src/features/utility/Utility.jsx", import.meta.url))],
    bundle: true, write: false, platform: "node", format: "cjs", jsx: "automatic", external: ["react", "react-dom/server", "lucide-react"] });
  const filename = fileURLToPath(new URL("./utility-render.cjs", import.meta.url));
  const compiled = new Module(filename);
  compiled.paths = Module._nodeModulePaths(dirname(filename));
  compiled._compile(bundled.outputFiles[0].text, filename);
  return compiled.exports;
}

test("reading date uses Budapest's calendar day across UTC midnight and DST", () => {
  assert.equal(budapestToday(new Date("2026-11-09T23:30:00Z")), "2026-11-10");
  assert.equal(budapestToday(new Date("2026-07-09T22:30:00Z")), "2026-07-10");
});

test("unknown consumption remains distinct from a measured zero", () => {
  assert.equal(quantity(null, "kWh"), "Nincs adat");
  assert.equal(quantity(0, "kWh"), "0 kWh");
  assert.equal(quantity("12.345", "m³"), "12,345 m³");
  assert.equal(readingDraft("2026-11-10").value, "");
});

test("Utility follows Climate in shared desktop, mobile and tablet navigation", async () => {
  const main = await readFile(new URL("../src/main.jsx", import.meta.url), "utf8");
  assert.match(main, /id: "climate"[^\n]*\n\s*\{ id: "utility"/);
  assert.match(main, /<main>\s*<UtilityReminders/);
});

test("actual rendered forms preserve zero, replacement closing values and date limits", async () => {
  const { ReadingForm, MeterForm } = await components();
  const meter = { name: "Villanyóra", kind: "electricity", unit: "kWh", readings: [{ value: "100", read_on: "2026-01-01" }] };
  const editing = { value: "0", read_on: "2026-02-01", note: "Óracsere", is_replacement: true, previous_final_value: "150" };
  const html = renderToStaticMarkup(React.createElement(ReadingForm, { meter, today: "2026-11-10", editing, busy: false }));
  assert.match(html, /max="2026-11-10"/);
  assert.match(html, /value="0"/);
  assert.match(html, /value="150"/);
  assert.match(html, /Régi mérő záró állása/);
  assert.match(html, /Új mérő induló állása/);
  const settings = renderToStaticMarkup(React.createElement(MeterForm, { meter: { ...meter, register: "Vételezés", serial: "", billing_month: 1, billing_day: 1, reminder_day: 15, reminder_enabled: true } }));
  assert.match(settings, /<select disabled=""/);
  assert.match(settings, /Havi emlékeztető napja/);
});

test("rendered chart explicitly distinguishes estimates, zero and missing months", async () => {
  const { ConsumptionChart } = await components();
  const html = renderToStaticMarkup(React.createElement(ConsumptionChart, { unit: "kWh", rows: [
    { month: "2026-01", value: 10, estimated: true, covered_days: 31 },
    { month: "2026-02", value: 0, estimated: false, covered_days: 28 },
    { month: "2026-03", value: null, estimated: false, covered_days: 0 },
  ] }));
  assert.match(html, /≈ 10 kWh/);
  assert.match(html, /class="estimated"/);
  assert.match(html, /0 kWh/);
  assert.match(html, /Nincs adat/);
  assert.match(html, /class="bar-chart green"/);
  assert.ok(html.indexOf(">03/26</text>") < html.indexOf(">01/26</text>"));
});

test("electricity form places 1.8.0, 2.8.0 and date together and keeps both zero values", async () => {
  const { ReadingForm } = await components();
  const meter = { kind: "electricity", dual_register: true, name: "Villanyóra", unit: "kWh", readings: [] };
  const html = renderToStaticMarkup(React.createElement(ReadingForm, { meter, today: "2026-11-10",
    editing: { value: "0", export_value: "0", read_on: "2026-11-10", note: "", is_replacement: false } }));
  assert.match(html, /utility-electricity-row/);
  assert.match(html, /1\.8\.0 – Vételezés/);
  assert.match(html, /2\.8\.0 – Visszatáplálás/);
  const exportInput = html.match(/<input[^>]*name="export_value"[^>]*>/)?.[0];
  assert.match(exportInput, /required=""/);
  assert.match(exportInput, /value="0"/);
  assert.ok(html.indexOf('name="value"') < html.indexOf('name="export_value"'));
  assert.ok(html.indexOf('name="export_value"') < html.indexOf('name="read_on"'));
  assert.equal((html.match(/type="submit"/g) || []).length, 1);
});

test("electricity replacement renders both old closing registers", async () => {
  const { ReadingForm } = await components();
  const html = renderToStaticMarkup(React.createElement(ReadingForm, {
    meter: { kind: "electricity", dual_register: true, name: "Villanyóra", unit: "kWh", readings: [] }, today: "2026-11-10",
    editing: { value: "1", export_value: "2", read_on: "2026-11-10", note: "", is_replacement: true,
      previous_final_value: "100", previous_final_export_value: "300" },
  }));
  assert.match(html, /Régi mérő záró állása – 1\.8\.0/);
  assert.match(html, /Régi mérő záró állása – 2\.8\.0/);
  assert.match(html, /value="300"/);
});

test("gas retains a single reading field", async () => {
  const { ReadingForm } = await components();
  const html = renderToStaticMarkup(React.createElement(ReadingForm, {
    meter: { kind: "gas", name: "Gázóra", unit: "m³", readings: [] }, today: "2026-11-10",
  }));
  assert.doesNotMatch(html, /name="export_value"|utility-electricity-row/);
  assert.match(html, /Óraállás \(m³\)/);
});

const electricityMeter = { id: 1, kind: "electricity", dual_register: true, name: "Villanyóra", unit: "kWh", readings: [] };
const gasMeter = { id: 2, kind: "gas", dual_register: false, name: "Gázóra", unit: "m³", readings: [] };

test("both reading forms are visible with gas immediately below electricity", async () => {
  const { ReadingForms } = await components();
  const html = renderToStaticMarkup(React.createElement(ReadingForms, {
    meters: [gasMeter, electricityMeter], today: "2026-11-10", onSave() {},
  }));
  const forms = html.match(/<form\b[\s\S]*?<\/form>/g);
  assert.equal(forms.length, 2);
  assert.match(forms[0], /Villanyóra rögzítése/);
  assert.match(forms[0], /name="export_value"/);
  assert.match(forms[1], /Gázóra rögzítése/);
  assert.match(forms[1], /Óraállás \(m³\)/);
  assert.match(forms[1], /name="value"/);
  assert.match(forms[1], /name="read_on"/);
  assert.doesNotMatch(forms[1], /name="export_value"/);
});

test("gas saves to its own meter and only its own historical reading is edited", async () => {
  const { ReadingForms } = await components();
  const saved = [];
  const editing = { id: 42, meter_id: 2, value: "123", read_on: "2026-11-09" };
  const root = ReadingForms({ meters: [electricityMeter, gasMeter], today: "2026-11-10", editing,
    onSave: (meter, draft, edited) => saved.push({ meter: meter.id, draft, editing: edited?.id }),
  });
  const [electricity, gas] = root.props.children.map((wrapper) => wrapper.props.children);
  assert.equal(electricity.props.editing, null);
  assert.equal(gas.props.editing, editing);
  gas.props.onSave({ value: "124", read_on: "2026-11-10" });
  electricity.props.onSave({ value: "100", export_value: "200", read_on: "2026-11-10" });
  assert.deepEqual(saved.map(({ meter, editing }) => [meter, editing]), [[2, 42], [1, undefined]]);
});

test("saving gas resets only the gas draft while preserving the electricity draft", async () => {
  const { ReadingForms } = await components();
  const props = { meters: [electricityMeter, gasMeter], today: "2026-11-10", onSave() {} };
  const before = ReadingForms({ ...props, versions: {} }).props.children;
  const after = ReadingForms({ ...props, versions: { 2: 1 } }).props.children;
  assert.equal(before[0].props.children.key, after[0].props.children.key);
  assert.notEqual(before[1].props.children.key, after[1].props.children.key);
});

const historyMeters = [
  { ...electricityMeter, readings: [{ id: 11, read_on: "2026-11-01", value: "100", export_value: "200" }],
    intervals: [{ end: "2026-11-01", value: 10, days: 31, daily_average: 10 / 31 }] },
  { ...gasMeter, readings: [{ id: 21, read_on: "2026-11-09", value: "125" }],
    intervals: [{ end: "2026-11-09", value: 25, days: 30, daily_average: 25 / 30 }] },
];

test("history supports electricity, gas, both, and neither without mixing meter intervals", () => {
  const both = historyRows(historyMeters, { electricity: true, gas: true });
  assert.deepEqual(both.map((row) => row.id), ["2:21", "1:11"]);
  assert.equal(both[0].interval.value, 25);
  assert.equal(both[0].meter.unit, "m³");
  assert.equal(both[1].interval.value, 10);
  assert.equal(both[1].meter.unit, "kWh");
  assert.deepEqual(historyRows(historyMeters, { electricity: true, gas: false }).map((row) => row.meter.id), [1]);
  assert.deepEqual(historyRows(historyMeters, { electricity: false, gas: true }).map((row) => row.meter.id), [2]);
  assert.deepEqual(historyRows(historyMeters, { electricity: false, gas: false }), []);
});

test("rendered combined history labels units and shows both checked filters", async () => {
  const { ReadingHistory } = await components();
  const html = renderToStaticMarkup(React.createElement(ReadingHistory, {
    meters: historyMeters, visibleKinds: { electricity: true, gas: true },
  }));
  assert.equal((html.match(/type="checkbox" checked=""/g) || []).length, 2);
  assert.match(html, />Villany<\/label>/);
  assert.match(html, />Gáz<\/label>/);
  assert.match(html, /125 m³/);
  assert.match(html, /100 kWh/);
  assert.match(html, /200 kWh/);
  assert.ok(html.indexOf("2026-11-09") < html.indexOf("2026-11-01"));
  const gasOnly = renderToStaticMarkup(React.createElement(ReadingHistory, {
    meters: historyMeters, visibleKinds: { electricity: false, gas: true },
  }));
  assert.doesNotMatch(gasOnly, /Villanyóra|2\.8\.0 – Visszatáplálás|kWh/);
});

test("mixed-history edit and delete retain the row's own meter and reading IDs", async () => {
  const { ReadingHistory } = await components();
  const calls = [];
  const root = ReadingHistory({ meters: historyMeters, visibleKinds: { electricity: true, gas: true },
    onEdit: (row) => calls.push(["edit", row.meter.id, row.reading.id]),
    onDelete: (row) => calls.push(["delete", row.meter.id, row.reading.id]),
  });
  const table = root.props.children.find((child) => child?.type?.name === "Table");
  const actions = table.props.columns.find((column) => column.key === "actions");
  const gasButtons = actions.render(table.props.rows[0]).props.children;
  gasButtons[0].props.onClick();
  gasButtons[1].props.onClick();
  assert.deepEqual(calls, [["edit", 2, 21], ["delete", 2, 21]]);
});

test("gas chart shows actual consumption between dated readings and the daily average", async () => {
  const { GasConsumptionChart } = await components();
  const html = renderToStaticMarkup(React.createElement(GasConsumptionChart, { meter: { ...gasMeter,
    intervals: [{ start: "2026-07-10", end: "2026-10-21", value: 5, days: 103, daily_average: 5 / 103 }],
  } }));
  assert.match(html, /Gázfogyasztás/);
  assert.match(html, /2026-07-10 → 2026-10-21/);
  assert.match(html, /5 m³/);
  assert.match(html, /103 nap/);
  assert.match(html, /0,049 m³\/nap/);
  assert.match(html, /<svg class="bar-chart green"/);
  assert.match(html, /height="198\.0"/);
  assert.doesNotMatch(html, /≈|kWh/);
});

test("gas chart distinguishes no interval from measured zero and sorts the intervals", async () => {
  const { GasConsumptionChart } = await components();
  const empty = renderToStaticMarkup(React.createElement(GasConsumptionChart, { meter: gasMeter }));
  assert.match(empty, /Legalább két gázleolvasás/);
  const html = renderToStaticMarkup(React.createElement(GasConsumptionChart, { meter: { ...gasMeter, intervals: [
    { start: "2026-10-01", end: "2026-11-01", value: 20, days: 31, daily_average: 20 / 31 },
    { start: "2026-09-01", end: "2026-10-01", value: 0, days: 30, daily_average: 0 },
  ] } }));
  assert.match(html, /2026-09-01 → 2026-10-01: 0 m³/);
  assert.match(html, /height="0\.0"/);
  assert.ok(html.indexOf("2026-10-01 →") < html.indexOf("2026-09-01 →"));
  assert.doesNotMatch(html, /Legalább két gázleolvasás/);
});
