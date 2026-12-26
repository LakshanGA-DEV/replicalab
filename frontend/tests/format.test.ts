import assert from "node:assert/strict";
import test from "node:test";
import { ago, bytes, difference, duration, metric, pValue, ticks, value, words } from "../src/lib/format.ts";

test("shares are percentages and differences are percentage points", () => {
  assert.equal(metric(0.9387, true), "93.87%");
  assert.equal(difference(0.9387 - 0.942, true), "−0.33 pp");
  assert.equal(difference(0.012, true), "+1.20 pp");
  assert.equal(difference(-0.0000001, true), "0.00 pp");
  assert.equal(metric(3.18, false), "3.18");
  assert.equal(difference(-0.25, false), "−0.25");
});

test("missing and infinite numbers are never shown as values", () => {
  for (const v of [null, undefined, NaN, Infinity]) assert.equal(metric(v, true), "—");
  assert.equal(pValue(null), "—");
  assert.equal(pValue(0.00001), "< 0.001");
});

test("sizes, durations and dates", () => {
  assert.equal(bytes(512), "512 B");
  assert.equal(bytes(5 * 1024 * 1024), "5.0 MB");
  assert.equal(duration(0.25), "250 ms");
  assert.equal(duration(125), "2 min 5 s");
  assert.equal(duration(3660), "1 h 1 min");
  const now = Date.parse("2026-01-02T00:00:00Z");
  assert.equal(ago("2026-01-01T23:59:30Z", now), "just now");
  assert.equal(ago("2026-01-01T23:00:00Z", now), "1 hour ago");
});

test("states and values read as words", () => {
  assert.equal(words("PARTIALLY_REPRODUCED"), "Partially reproduced");
  assert.equal(value([0, 1]), "0, 1");
  assert.equal(value(true), "yes");
  assert.equal(value(12480), "12,480");
});

test("ticks are round and stay inside the range", () => {
  assert.deepEqual(ticks(0, 1), [0, 0.2, 0.4, 0.6, 0.8, 1]);
  const t = ticks(0.8712, 0.9311);
  assert.ok(t.length >= 3 && t[0]! >= 0.8712 && t.at(-1)! <= 0.9311);
  assert.deepEqual(ticks(2, 2), [2]);
});

test("the end of an axis leaves room above the highest bar and never leaves the scale", async () => {
  const { axisEnd } = await import("../src/lib/format.ts");
  assert.deepEqual([0.02, 0.064, 0.095, 0.3, 0.79, 0.95, 1].map(axisEnd), [0.1, 0.1, 0.2, 0.4, 1, 1, 1]);
});

test("models are written the way people write them", async () => {
  const { modelName, networkName, settingName } = await import("../src/lib/format.ts");
  assert.equal(networkName("plain"), "Deep, without shortcuts");
  assert.equal(settingName("training.learning_rate"), "Learning rate");
  assert.equal(modelName("mlp"), "MLP");
  assert.equal(modelName("resnet"), "Residual network");
  assert.equal(modelName("random_forest"), "Random forest");
});

test("a place in the paper is short", async () => {
  const { place } = await import("../src/lib/board.ts");
  assert.equal(place(5, "3.2 Attention heads"), "p. 5, Sec. 3.2");
  assert.equal(place(8, "Table 2: The Transformer achieves"), "p. 8, Table 2");
  assert.equal(place(1, "Abstract"), "p. 1");
  assert.equal(place(null, ""), "By hand");
});
