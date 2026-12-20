import assert from "node:assert/strict";
import { test } from "node:test";
import { harness } from "./helpers/api-hooks-harness.mjs";

const hook = { module: "../../src/useOpeningSensors.js", name: "useOpeningSensors" };
const contact = (closed) => [{ entity_id: 7, contact: closed }];

test("current opening and closing replace old statistics on five-second polls", async () => {
  const previousNow = Date.now;
  let now = previousNow();
  Date.now = () => now;
  const h = await harness(contact(true), {}, hook);
  try {
    assert.deepEqual(h.intervals, [5000]);
    assert.equal(h.requests[0].path, "/api/context/opening_sensors");
    assert.deepEqual(h.value.sensors, contact(true));
    await h.respond(0, { opening_sensors: contact(false) });
    assert.deepEqual(h.value.sensors, contact(false));
    // The slow statistics refresh must never overwrite the live response.
    await h.changePath(contact(true));
    assert.deepEqual(h.value.sensors, contact(false));
    now += 5000; await h.poll();
    assert.equal(h.requests.length, 2);
    await h.respond(1, { opening_sensors: contact(true) });
    assert.deepEqual(h.value.sensors, contact(true));
  } finally { await h.close(); Date.now = previousNow; }
});

test("successful empty live inventory clears the older registered sensor list", async () => {
  const h = await harness(contact(true), {}, hook);
  try {
    await h.respond(0, { opening_sensors: [] });
    await h.changePath(contact(false));
    assert.deepEqual(h.value.sensors, []);
  } finally { await h.close(); }
});

test("hidden opening views stop polling and refresh current state on return", async () => {
  const previousNow = Date.now;
  let now = previousNow();
  Date.now = () => now;
  const h = await harness([], {}, hook);
  try {
    await h.respond(0, { opening_sensors: contact(true) });
    await h.visibility("hidden"); now += 5000; await h.poll();
    assert.equal(h.requests.length, 1);
    await h.visibility("visible");
    assert.equal(h.requests.length, 2);
    await h.respond(1, { opening_sensors: contact(false) });
    assert.deepEqual(h.value.sensors, contact(false));
    await h.unmount(); now += 5000; await h.poll();
    assert.equal(h.requests.length, 2);
  } finally { await h.close(); Date.now = previousNow; }
});
