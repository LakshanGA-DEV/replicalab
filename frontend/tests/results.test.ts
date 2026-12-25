import assert from "node:assert/strict";
import { test } from "node:test";
import { sameTargets, search, toggleTarget, type Row } from "../src/lib/results.ts";

const row = (id: string, metric: string, model: string, dataset: string, location = "Table 1"): Row => ({ id, metric, model, dataset, split: "", is_primary: false, evidence: { location } });
const rows = [row("a", "accuracy", "ResNet", "CIFAR-10"), row("b", "accuracy", "VGG", "CIFAR-10"), row("c", "f1_macro", "ResNet", "SVHN", "Table 4")];
const name = (k: string) => ({ accuracy: "Accuracy", f1_macro: "Macro F1" })[k] ?? k;

test("a search finds every word anywhere in the row", () => {
  assert.deepEqual(search(rows, "cifar resnet", "", name).map((r) => r.id), ["a"]);
  assert.deepEqual(search(rows, "macro", "", name).map((r) => r.id), ["c"]);
  assert.deepEqual(search(rows, "table 4", "", name).map((r) => r.id), ["c"]);
  assert.deepEqual(search(rows, "", "accuracy", name).map((r) => r.id), ["a", "b"]);
  assert.equal(search(rows, "missing", "", name).length, 0);
});

test("a new target replaces the target of the same metric only", () => {
  assert.deepEqual(toggleTarget(rows, ["a", "c"], "b"), ["c", "b"]);
  assert.deepEqual(toggleTarget(rows, ["a", "c"], "a"), ["c"]);
  assert.deepEqual(toggleTarget(rows, [], "c"), ["c"]);
});

test("the order of targets does not matter", () => {
  assert.ok(sameTargets(["a", "b"], ["b", "a"]));
  assert.ok(!sameTargets(["a"], ["a", "b"]));
});
