import assert from "node:assert/strict";
import { test } from "node:test";
import { build } from "esbuild";
import Module from "node:module";
import { fileURLToPath } from "node:url";
import { dirname } from "node:path";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const bundled = await build({ entryPoints: [fileURLToPath(new URL("../src/features/utility/UtilityP1.jsx", import.meta.url))],
  bundle: true, write: false, platform: "node", format: "cjs", jsx: "automatic", external: ["react", "lucide-react"] });
const filename = fileURLToPath(new URL("./utility-p1-render.cjs", import.meta.url));
const compiled = new Module(filename);
compiled.paths = Module._nodeModulePaths(dirname(filename));
compiled._compile(bundled.outputFiles[0].text, filename);
const { UtilityP1Content, p1Value } = compiled.exports;
const now = Date.parse("2026-11-15T18:00:00Z");
const row = (phase, value) => ({key: `voltage_phase_l${phase}`, label: `L${phase} feszültség`, value,
  unit: "V", obis: `${phase === 1 ? 32 : phase === 2 ? 52 : 72}.7.0`, group: "Fázisadatok", status: "received"});
function render(data, extra = {}) {
  return renderToStaticMarkup(React.createElement(UtilityP1Content, { data, now, ...extra }));
}

test("combined phase card retains individual values and raw precision", () => {
  const html = render({status: "received", received_at: new Date(now).toISOString(), rows: [row(1, "231.1234"), row(2, "229.0"), row(3, "0")]});
  for (const text of ["L1 feszültség", "L2 feszültség", "L3 feszültség", "231,1234 V", "229,0 V", "0 V", "32.7.0", "voltage_phase_l1"])
    assert.ok(html.includes(text), text);
});

test("unconfigured panel has no fabricated readings", () => {
  const html = render({status: "unconfigured", rows: []});
  assert.match(html, /csatlakoztatására várunk/);
  assert.equal((html.match(/Nincs adat/g) || []).length, 6);
  assert.doesNotMatch(html, />0 V</);
});

test("missing and invalid values are distinct from received zero", () => {
  assert.equal(p1Value(row(1, "0")), "0 V");
  assert.equal(p1Value({...row(1, null), status: "missing"}), "Nincs adat");
  assert.equal(p1Value({...row(1, null), status: "invalid"}), "Hibás érték");
  assert.equal(p1Value({...row(1, "bad"), status: "invalid"}), "Hibás érték");
});

test("failed requests and old receipts mark retained values", () => {
  const data = {status: "received", received_at: new Date(now - 60000).toISOString(), rows: [row(1, "231")]};
  assert.match(render(data), /utility-p1-old/);
  assert.match(render(data), /Legutóbb kapott érték/);
  assert.match(render({...data, received_at: new Date(now).toISOString()}, {error: "Kapcsolati hiba"}), /utility-p1-old/);
});

test("all received groups are rendered with no calculation or rounding", () => {
  const html = render({status: "received", received_at: new Date(now).toISOString(), rows: [row(1, "230"),
    {key: "active_import_energy_tariff_2", label: "Vételezés · T2", value: "12.000", unit: "kWh", group: "Tarifák", obis: "1.8.2", status: "received"},
    {key: "timestamp", label: "Mérő által küldött idő", value: "<old-time>", unit: "", group: "Azonosítás", obis: "", status: "received"}]});
  assert.match(html, /12,000 kWh/);
  assert.match(html, /1.8.2/);
  assert.match(html, /&lt;old-time&gt;/);
  assert.doesNotMatch(html, /<old-time>/);
});

test("MQTT retained delivery is explicit until live data arrives", () => {
  const html = render({status: "retained", transport: "mqtt", received_at: new Date(now).toISOString(), rows: [row(1, "230")]});
  assert.match(html, /Tárolt MQTT-üzenet/);
  assert.match(html, /utility-p1-old/);
  assert.match(html, /Utolsó MQTT-üzenet/);
  assert.doesNotMatch(html, /sikeres lekérdezés/);
});

test("gateway quarter-hour validity and estimates are shown explicitly", () => {
  const html = render({status: "received", received_at: new Date(now).toISOString(), rows: [row(1, "238.200"),
    {key: "quarter_hour.valid", label: "Negyedórás adatok érvényesek", value: "false", value_type: "boolean", status: "received", group: "ADA negyedórás adatok"},
    {key: "quarter_hour.import.projected_power_kw", label: "Vételezés · előrevetített teljesítmény (ADA)", value: "0.280", unit: "kW", status: "received", group: "ADA negyedórás adatok"}]});
  assert.match(html, /előrevetítés becslés/);
  assert.match(html, /érvénytelennek jelöli/);
  assert.match(html, /0,280 kW/);
  assert.match(html, />Nem</);
  assert.equal(p1Value({status: "received", value: "true", value_type: "boolean"}), "Igen");
  assert.equal(p1Value({status: "received", value: "false", value_type: "boolean"}), "Nem");
});

test("combined phase card includes phase current and adapter fields are escaped", () => {
  const html = render({status: "received", received_at: new Date(now).toISOString(), rows: [row(1, "238.200"),
    {key: "current_phase_l1", label: "L1 áram", value: "0.688", unit: "A", status: "received", group: "Fázisadatok"},
    {key: "os_version", label: "ADA firmware-verzió", value: "<script>test</script>", status: "received", group: "Adapteradatok"}]});
  assert.match(html, /data-phase="1" data-metric="current">0,688 A/);
  assert.match(html, /&lt;script&gt;test&lt;\/script&gt;/);
  assert.doesNotMatch(html, /<script>/);
});

test("Reader and ADA phase currents share compact display without losing fractions", () => {
  for (const phase of [1, 2, 3]) {
    const current = {key: `current_phase_l${phase}`, label: `L${phase} áram`, unit: "A", status: "received", group: "Fázisadatok"};
    for (const [value, expected] of [["003", "3 A"], ["3.000", "3 A"], ["000", "0 A"],
      ["0.000", "0 A"], ["003.1200", "3,12 A"], ["0.0000100", "0,00001 A"]]) {
      assert.equal(p1Value({...current, value}), expected);
      assert.ok(render({status: "received", received_at: new Date(now).toISOString(), rows: [{...current, value}]}).includes(`data-phase="${phase}" data-metric="current">${expected}`));
    }
    assert.equal(p1Value({...current, value: null, status: "missing"}), "Nincs adat");
    assert.equal(p1Value({...current, value: "bad", status: "invalid"}), "Hibás érték");
  }
});

test("Reader limiter uses reported kW while ADA unspecified units remain explicit", () => {
  const limiter = {key: "limiter_threshold", label: "Limiter határérték", value: "90.000", unit: "kW",
    obis: "0-0:17.0.0.255", group: "Kiolvasott korlátok", status: "received"};
  assert.equal(p1Value(limiter), "90,000 kW");
  assert.match(render({status: "received", received_at: new Date(now).toISOString(), rows: [limiter]}), /90,000 kW/);
  assert.equal(p1Value({...limiter, unit: ""}), "90,000");
});
