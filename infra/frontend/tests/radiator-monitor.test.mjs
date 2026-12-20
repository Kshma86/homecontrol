import assert from "node:assert/strict";
import { test } from "node:test";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import Module from "node:module";
import { dirname } from "node:path";
import { build } from "esbuild";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { radiatorView, radiatorValue } from "../src/features/admin/radiatorMonitorModel.mjs";

test("closed, open and unknown window show shadow decisions distinctly", () => {
  assert.equal(radiatorView({ decision: { state: "normal", window_state: "closed" } }).windowLabel, "Zárva");
  assert.match(radiatorView({ decision: { state: "window_blocked", window_state: "open" } }).label, /szüneteltetné/);
  assert.equal(radiatorView({ decision: { state: "unknown", window_state: "unknown" } }).windowLabel, "Ismeretlen");
});

test("failed refresh or expired snapshot never presents the old normal decision as current", () => {
  const data = { decision: { state: "normal", window_state: "closed" } };
  for (const result of [radiatorView(data, "offline"), radiatorView({ ...data, stale: true }), radiatorView({ ...data, ok: false })]) {
    assert.equal(result.tone, "warn");
    assert.equal(result.windowLabel, "Ismeretlen");
    assert.match(result.label, /Bizonytalan/);
  }
});

test("zero and false are values, missing readings remain visibly unknown", () => {
  assert.equal(radiatorValue(0), "0");
  assert.equal(radiatorValue(false), "Nem");
  assert.equal(radiatorValue(null), "Nincs adat");
  assert.equal(radiatorValue(Number.NaN), "Nincs adat");
});

test("automatic panel keeps shadow decisions and delegates explicit manual controls", async () => {
  const source = await readFile(new URL("../src/features/admin/RadiatorMonitor.jsx", import.meta.url), "utf8");
  assert.match(source, /csak monitorozás/);
  assert.match(source, /vezérlőparancsot nem küld/);
  assert.match(source, /intervalMs: 5000/);
  assert.doesNotMatch(source, /method:\s*["'](?:POST|PUT|DELETE)|\/set\b|<input|<select/);
});

test("rendered panel separates shadow decision, received data and manual controls", async () => {
  const data = { ok: true, registered: true, monitor_only: true,
    thermostat: { name: "Második ház radiátora", ext_id: "0x1111111111111111", model: "TRV-ZBT" },
    window: { name: "Második ház ablaka" }, values: {
    local_temperature: { value: 18.7 }, occupied_heating_setpoint: { value: 20 }, system_mode: { value: "auto" },
    running_state: { value: "heat" }, battery: { value: 100 } },
    decision: { state: "window_blocked", window_state: "open", reason: "Ablak nyitva",
      warnings: [{ code: "weekly_schedule", message: "A heti program aktív." }] } };
  const bundled = await build({ entryPoints: [fileURLToPath(new URL("../src/features/admin/RadiatorMonitor.jsx", import.meta.url))],
    bundle: true, write: false, platform: "node", format: "cjs", jsx: "automatic", external: ["react", "react-dom/server", "lucide-react"],
    plugins: [{ name: "read-only-data", setup(b) {
      b.onResolve({ filter: /apiClient$/ }, () => ({ path: "data", namespace: "mock" }));
      b.onLoad({ filter: /.*/, namespace: "mock" }, () => ({ contents: `export function api() { throw new Error("render must not send commands"); } export function usePolledContext() { return { data: ${JSON.stringify(data)}, error: "", loading: false, refresh(){} }; }` }));
    } }] });
  const filename = fileURLToPath(new URL("./radiator-render.cjs", import.meta.url));
  const compiled = new Module(filename); compiled.paths = Module._nodeModulePaths(dirname(filename));
  compiled._compile(bundled.outputFiles[0].text, filename);
  const html = renderToStaticMarkup(React.createElement(compiled.exports.default));
  assert.match(html, /Ablak miatt szüneteltetné/);
  assert.match(html, /Második ház radiátora/);
  assert.match(html, /Második ház ablaka/);
  assert.match(html, /0x1111111111111111/);
  assert.doesNotMatch(html, /Konyhai|0xa4c1385b77eef48c/);
  assert.match(html, /18,7/);
  assert.match(html, /A heti program aktív/);
  assert.match(html, /Kézi tesztvezérlés/);
  assert.match(html, /<input/);
  assert.match(html, /20 °C tartása/);
  assert.match(html, /OFF – fagyvédelem/);
  assert.match(html, /<button[^>]*disabled/);
});
