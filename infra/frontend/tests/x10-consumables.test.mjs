import assert from "node:assert/strict";
import { test } from "node:test";
import Module from "node:module";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const filename = fileURLToPath(new URL("./x10-consumables-render.cjs", import.meta.url));
const bundled = await build({ entryPoints: [fileURLToPath(new URL("../src/features/x10/X10Consumables.jsx", import.meta.url))],
  bundle: true, write: false, platform: "node", format: "cjs", external: ["react", "react-dom/server"] });
const compiled = new Module(filename);
compiled.paths = Module._nodeModulePaths(dirname(filename));
compiled._compile(bundled.outputFiles[0].text, filename);
const render = (data, props = {}) => renderToStaticMarkup(React.createElement(compiled.exports.default, {
  data, nowMs: 2_000_000, online: true, onAcknowledge: async () => {}, ...props,
}));
const data = { sampled_at: 1000, error: null, items: {
  filter: { percent: 58, hours: 87 }, main_brush: { percent: 33, hours: 99 },
  side_brush: { percent: 0, hours: 0 }, sensors: { percent: 0, hours: 0 },
} };

test("robot counters render with four separate maintenance acknowledgements", () => {
  const html = render(data);
  assert.match(html, /58%/);
  assert.match(html, /87 óra van hátra/);
  assert.match(html, /33%/);
  assert.equal((html.match(/aria-valuenow="0"/g) || []).length, 2);
  assert.match(html, /Csere esedékes/);
  assert.match(html, /Tisztítás esedékes/);
  assert.match(html, /Szükség szerint cserélendő/);
  assert.equal((html.match(/<button/g) || []).length, 4);
  assert.match(html, /Szenzorok: tisztítás nyugtázása/);
  assert.doesNotMatch(html, /disabled=""/);
  assert.doesNotMatch(html, /Igen, nyugtázom/);
});

test("missing counters are not shown as exhausted consumables", () => {
  const html = render(null);
  assert.equal((html.match(/Nincs adat/g) || []).length, 4);
  assert.doesNotMatch(html, /esedékes|aria-valuenow|0%/);
  assert.equal((html.match(/disabled=""/g) || []).length, 4);
});

test("offline, busy, outdated or already full counters cannot be acknowledged", () => {
  for (const props of [{ online: false }, { busy: true }, { nowMs: 4_000_000 }]) {
    assert.equal((render(data, props).match(/disabled=""/g) || []).length, 4);
  }
  const full = structuredClone(data);
  full.items.filter.percent = 100;
  assert.match(render(full), /Számláló 100%-on/);
  assert.equal((render(full).match(/disabled=""/g) || []).length, 1);
});

test("old cached data and failed reads are clearly marked", () => {
  assert.match(render({ ...data, sampled_at: 1 }), /utolsó sikeres/);
  assert.match(render({ ...data, error: "read_failed" }), /utolsó sikeres/);
  assert.match(render({ error: "read_failed", items: {} }), /most nem érhetők el/);
  assert.match(render({ ...data, error: "partial_response" }), /Néhány adat nem érhető el/);
});
