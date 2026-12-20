import assert from "node:assert/strict";
import { test } from "node:test";
import { build } from "esbuild";
import Module from "node:module";
import { fileURLToPath } from "node:url";
import { dirname } from "node:path";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const bundled = await build({ entryPoints: [fileURLToPath(new URL("../src/features/utility/P1Source.jsx", import.meta.url))],
  bundle: true, write: false, platform: "node", format: "cjs", jsx: "automatic", external: ["react"] });
const filename = fileURLToPath(new URL("./p1-source-render.cjs", import.meta.url));
const compiled = new Module(filename);
compiled.paths = Module._nodeModulePaths(dirname(filename));
compiled._compile(bundled.outputFiles[0].text, filename);
const { P1SourceContent } = compiled.exports;
const data = {source_id: "esp-p1-1", sources: [{id:"ada-1",label:"ADA P1"},{id:"esp-p1-1",label:"HC P1 Reader"}]};
const render = props => renderToStaticMarkup(React.createElement(P1SourceContent, props));

test("both sources stay selectable and the chosen reader is explicit", () => {
  const html = render({data});
  assert.match(html, /value="esp-p1-1" selected/);
  assert.match(html, /ADA P1/);
  assert.match(html, /Kiválasztva: HC P1 Reader/);
  assert.match(html, /Automatikus visszaváltás nincs/);
});
test("loading and saving disable the source control; errors are visible", () => {
  assert.match(render({}), /disabled/);
  const html = render({data,busy:true,error:"A váltás nem sikerült"});
  assert.match(html, /disabled/);
  assert.match(html, /role="alert"/);
  assert.match(html, /A váltás nem sikerült/);
});
