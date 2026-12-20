import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const source = readFileSync(new URL("../src/features/x10/x10Maintenance.js", import.meta.url), "utf8");
const { acknowledgeX10Consumable } = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
const requestId = "request-test-123";
const state = (status = "verified") => ({ consumable_reset_results: {
  [requestId]: { request_id: requestId, consumable: "filter", status, message: "result" },
} });

test("submit exactly once and wait for matching request and target", async () => {
  const calls = [];
  const replies = [{ consumable_reset_results: { other: state().consumable_reset_results[requestId] } },
    { consumable_reset_results: { [requestId]: { ...state().consumable_reset_results[requestId], consumable: "sensors" } } }, state()];
  const api = async (path, options) => {
    calls.push({ path, options });
    return options.method === "POST" ? { ok: true } : replies.shift();
  };
  const result = await acknowledgeX10Consumable(api, "filter", { requestId, sleep: async () => {} });
  assert.equal(result.result.status, "verified");
  const writes = calls.filter((c) => c.options.method === "POST");
  assert.equal(writes.length, 1);
  assert.deepEqual(JSON.parse(writes[0].options.body), {
    command: "reset_consumable", payload: { consumable: "filter", request_id: requestId },
  });
  assert.equal(calls.length, 4);
});

test("rejected and uncertain outcomes are preserved rather than converted to success", async () => {
  for (const status of ["rejected", "unconfirmed"]) {
    let writes = 0;
    const api = async (_, options) => options.method === "POST" ? (++writes, {}) : state(status);
    const result = await acknowledgeX10Consumable(api, "filter", { requestId });
    assert.equal(result.result.status, status);
    assert.equal(writes, 1);
  }
});

test("timeout uses only reads after the initial command", async () => {
  let now = 0, writes = 0;
  const api = async (_, options) => options.method === "POST" ? (++writes, {}) : {};
  await assert.rejects(acknowledgeX10Consumable(api, "filter", {
    requestId, timeoutMs: 1000, clock: () => now, sleep: async (ms) => { now += ms; },
  }), /Nem érkezett nyugtázási visszaigazolás/);
  assert.equal(writes, 1);
});

test("failed submission and failed result reads never cause a write retry", async () => {
  for (const failWrite of [true, false]) {
    let writes = 0;
    const api = async (_, options) => {
      if (options.method === "POST") { writes++; if (!failWrite) return {}; }
      throw new Error("network failed");
    };
    await assert.rejects(acknowledgeX10Consumable(api, "filter", { requestId }), /network failed/);
    assert.equal(writes, 1);
  }
});

test("unsupported target cannot reach the API", async () => {
  await assert.rejects(acknowledgeX10Consumable(() => assert.fail("API must not be called"), "bag"), /Érvénytelen/);
});

test("normal UI calls generate a fresh valid request ID for each intent", async () => {
  const ids = [];
  const api = async (_, options) => {
    if (options.method === "POST") {
      const payload = JSON.parse(options.body).payload;
      assert.match(payload.request_id, /^[A-Za-z0-9_-]{8,80}$/);
      ids.push(payload.request_id);
      return {};
    }
    const id = ids.at(-1);
    return { consumable_reset_results: { [id]: { request_id: id, consumable: "filter", status: "verified" } } };
  };
  await acknowledgeX10Consumable(api, "filter");
  await acknowledgeX10Consumable(api, "filter");
  assert.notEqual(ids[0], ids[1]);
});
