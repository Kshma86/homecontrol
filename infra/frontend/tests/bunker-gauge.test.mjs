import test from "node:test";
import assert from "node:assert/strict";
import { build } from "esbuild";
import { fileURLToPath } from "node:url";
import { dirname } from "node:path";
import Module from "node:module";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const filename = fileURLToPath(new URL("./bunker-gauge-test.cjs", import.meta.url));
const bundle = await build({ entryPoints: [fileURLToPath(new URL("../src/features/home/BunkerGauge.jsx", import.meta.url))], bundle: true, write: false, platform: "node", format: "cjs", external: ["react"] });
const compiled = new Module(filename);
compiled.paths = Module._nodeModulePaths(dirname(filename));
compiled._compile(bundle.outputFiles[0].text, filename);
const render = (props) => renderToStaticMarkup(React.createElement(compiled.exports.default, props));

test("unknown and malformed instrument values never produce a zero needle", () => {
  for (const value of [null, undefined, NaN, Infinity, "", " ", "12", false]) {
    const html = render({ value });
    assert.match(html, /NO DATA/);
    assert.doesNotMatch(html, /class="bunker-dial-needle"/);
    assert.match(html, /aria-hidden="true"/);
  }
});

test("zero and negative temperature are valid; needles follow the configured scale", () => {
  for (const [value, angle] of [[-20, -90], [0, -90 + 20 / 70 * 180], [15, 0], [50, 90], [90, 90], [-40, -90]]) {
    const html = render({ value, min: -20, max: 50, unit: "C", label: "Yard" });
    assert.ok(html.includes(`rotate(${angle} 110 105)`), html);
    assert.doesNotMatch(html, /NO DATA/);
  }
});
