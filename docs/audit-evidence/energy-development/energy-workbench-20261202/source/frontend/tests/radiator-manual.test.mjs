import assert from "node:assert/strict";
import { test } from "node:test";
import { readFile } from "node:fs/promises";
import { commandStatus, createCommandSender, newCommandId } from "../src/features/admin/radiatorManualModel.mjs";

test("one explicit send posts once and duplicate clicks while pending are ignored", async () => {
  let finish;
  const calls = [];
  const send = createCommandSender(body => { calls.push(body); return new Promise(resolve => { finish = resolve; }); }, () => "id-1");
  const pending = send({ system_mode: "heat", occupied_heating_setpoint: 20 });
  assert.equal(await send({ system_mode: "off" }), null);
  assert.deepEqual(calls, [{ system_mode: "heat", occupied_heating_setpoint: 20, request_id: "id-1" }]);
  finish({ command: { status: "published" } });
  assert.equal((await pending).command.status, "published");
});

test("lost HTTP response keeps the original ID and does not resend; a new click gets a new ID", async () => {
  const calls = [], ids = [];
  let sequence = 0;
  const send = createCommandSender(async body => { calls.push(body); throw new Error("timeout"); }, () => `id-${++sequence}`);
  await assert.rejects(send({ system_mode: "off" }, id => ids.push(id)), /timeout/);
  assert.equal(calls.length, 1);
  assert.deepEqual(ids, ["id-1"]);
  await assert.rejects(send({ system_mode: "heat", occupied_heating_setpoint: 20 }), /timeout/);
  assert.deepEqual(calls.map(row => row.request_id), ["id-1", "id-2"]);
});

test("request IDs have UUIDv4 form without requiring HTTPS-only randomUUID", () => {
  const ids = new Set(Array.from({ length: 100 }, () => newCommandId()));
  assert.equal(ids.size, 100);
  for (const id of ids) assert.match(id, /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/);
});

test("broker acceptance and later reported agreement are distinctly labelled", () => {
  assert.match(commandStatus.published, /MQTT.*vár/);
  assert.match(commandStatus.observed, /Későbbi eszközadat/);
  assert.match(commandStatus.unconfirmed, /nincs automatikus újraküldés/);
});

test("device state is not optimistically changed and no writes occur on field changes", async () => {
  const source = await readFile(new URL("../src/features/admin/RadiatorManualControl.jsx", import.meta.url), "utf8");
  assert.match(source, /method: "POST"/);
  assert.match(source, /sending\.current/);
  assert.doesNotMatch(source, /useEffect|setData|values\[[^\]]+\]\s*=/);
  assert.match(source, /onChange=\{event => setTarget/);
  assert.match(source, /onChange=\{event => setMode/);
});
