import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("../src/features/x10/x10Map.js", import.meta.url), "utf8");
const { x10MapOverlays, mapToMap, worldToMap } = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
const fixture = JSON.parse(readFileSync(new URL("./fixtures/x10-map-state.json", import.meta.url)));
const saved = fixture.map.current.header;
const live = fixture.robot_live_map.header;
const overlays = (state = fixture, useLive = true) => x10MapOverlays(
  state, 3, useLive ? live : saved, useLive, state.map.rooms,
);
const near = (a, b) => assert.ok(Math.abs(a - b) < 0.001, `${a} != ${b}`);

test("docked markers use the displayed live canvas even after saved pixel updates", () => {
  const result = overlays();
  near(result.dock.x, 123.48);
  near(result.dock.y, 154.94);
  near(result.robot.x, result.dock.x);
  near(result.robot.y, result.dock.y);
  assert.equal(result.robot.angle, 359);
  assert.equal(fixture.dock_position_px.x, 86.48);
});

test("legacy retained fallback rooms are translated from saved to live coordinates", () => {
  const result = overlays();
  const kitchen = result.rooms.find((r) => r.name === "Konyha");
  near(kitchen.center_px.x, 105.93);
  near(kitchen.center_px.y, 43.66);
  assert.equal(fixture.robot_live_map.rooms[0].center_px.x, 68.93);
});

test("resuming live updates keeps markers at the same place", () => {
  const state = structuredClone(fixture);
  state.robot_position = { ...state.robot_position, y: -52, angle: 0 };
  state.dock_position = { ...state.dock_position, y: -52 };
  state.robot_position_px = { ...state.robot_position_px, x: 123.48, y: 154.96 };
  near(overlays(state).robot.x, overlays().robot.x);
  near(overlays(state).robot.y, 154.96);
});

test("saved image fallback uses its own canvas for all layers", () => {
  const result = overlays(fixture, false);
  near(result.dock.x, 86.48);
  near(result.dock.y, 151.94);
  near(result.rooms[0].center_px.x, 68.93);
});

test("new bridge rooms declare their canvas and receive no second translation", () => {
  const state = structuredClone(fixture);
  state.robot_live_map.rooms = overlays().rooms;
  state.robot_live_map.rooms_header = live;
  near(overlays(state).rooms[0].center_px.x, 105.93);
});

test("rooms extracted from actual live segment metadata already use the live canvas", () => {
  const state = structuredClone(fixture);
  state.robot_live_map.meta_keys.push("seg_inf");
  state.robot_live_map.rooms[0].center_px = { x: 106, y: 44 };
  assert.deepEqual(overlays(state).rooms[0].center_px, { x: 106, y: 44 });
});

test("missing live rooms fall back through the saved canvas", () => {
  const state = structuredClone(fixture);
  state.robot_live_map.rooms = [];
  near(overlays(state).rooms[0].center_px.x, 105.93);
});

test("markers from a different floor and invalid coordinates are excluded", () => {
  const state = structuredClone(fixture);
  state.robot_position.map_id = 197;
  state.dock_position.x = 32767;
  assert.equal(overlays(state).robot, null);
  assert.equal(overlays(state).dock, null);
  assert.equal(worldToMap({ x: null, y: 1 }, live), null);
  assert.equal(worldToMap({ x: 1, y: 1 }, { ...live, grid_size: 0 }), null);
});

test("coordinate conversion supports different grid sizes and round trips", () => {
  const target = { left: -100, top: 200, grid_size: 25 };
  const result = mapToMap({ x: 10, y: 20 }, saved, target);
  const original = mapToMap(result, target, saved);
  near(original.x, 10);
  near(original.y, 20);
});
