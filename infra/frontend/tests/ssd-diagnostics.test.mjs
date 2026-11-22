import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFile } from 'node:fs/promises';
import Module from 'node:module';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
const source = await readFile(new URL('../src/features/performance/ssdState.js', import.meta.url), 'utf8');
const { ssdView } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const now = Date.now();
const current = (overrides = {}) => ({ available: true, fresh: true, generated_at: new Date(now).toISOString(),
  smart: { state: 'passed', errors: { pending_sectors: null, ata_error_log_entries: 0 } },
  writes_today: { written_bytes: 0, partial: true }, filesystems: [], history_24h: [], writes_daily_30d: [], ...overrides });

test('missing and stale measurements cannot claim healthy SMART or current temperature', () => {
  assert.equal(ssdView(null, now).health, 'Nincs mérés');
  const view = ssdView(current({ generated_at: new Date(now - 901000).toISOString(), temperature_c: 32 }), now);
  assert.equal(view.health, 'Elavult mérés'); assert.equal(view.temperature, null); assert.equal(view.todayBytes, null);
});
test('a measured zero and an unknown counter remain different', () => {
  const view = ssdView(current(), now); assert.equal(view.todayBytes, 0);
  assert.equal(view.errors.find((r) => r.key === 'pending_sectors').value, null);
  assert.equal(view.errors.find((r) => r.key === 'ata_error_log_entries').value, 0);
});
test('daily write chart preserves missing days and labels partial/estimated days', () => {
  const view = ssdView(current({ writes_daily_30d: [
    { day: '2026-11-19', written_bytes: null }, { day: '2026-11-20', written_bytes: 0 },
    { day: '2026-11-21', written_bytes: 1024 ** 3, partial: true, estimated: true },
  ] }), now);
  assert.equal(view.daily[0].written_gib, null); assert.equal(view.daily[1].written_gib, 0);
  assert.equal(view.daily[2].written_gib, 1); assert.match(view.daily[2].title, /résznap/); assert.match(view.daily[2].title, /becslés/);
});
test('SMART warnings remain warnings even when the overall status passed', () => {
  const view = ssdView(current({ smart: { state: 'warning', passed: true } }), now);
  assert.equal(view.health, 'Figyelmeztetés'); assert.equal(view.tone, 'warn');
});
test('SSD panel renders all five chart groups and unknown states without NaN', async () => {
  const bundled = await build({ entryPoints: [fileURLToPath(new URL('../src/features/performance/SsdDiagnostics.jsx', import.meta.url))],
    bundle: true, write: false, platform: 'node', format: 'cjs', jsx: 'automatic', external: ['react', 'react-dom/server'] });
  const filename = fileURLToPath(new URL('./ssd-render.cjs', import.meta.url));
  const compiled = new Module(filename); compiled.paths = Module._nodeModulePaths(dirname(filename));
  compiled._compile(bundled.outputFiles[0].text, filename);
  const html = renderToStaticMarkup(React.createElement(compiled.exports.default, { data: current() }));
  for (const title of ['SSD hőmérséklet', 'Napi SSD-írás', 'HC tárhelyhasználat', 'Rendszerpartíció', 'SMART hibanapló']) assert.ok(html.includes(title));
  assert.doesNotMatch(html, /NaN|undefined/);
  const missing = renderToStaticMarkup(React.createElement(compiled.exports.default, {}));
  assert.match(missing, /Nincs mérés/); assert.doesNotMatch(missing, /NaN|undefined/);
});
