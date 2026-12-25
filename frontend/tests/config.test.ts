import assert from "node:assert/strict";
import { test } from "node:test";
import { joinArguments, parseArguments, parseSeeds } from "../src/lib/config.ts";

test("seeds accept lists and ranges and reject everything else", () => {
  assert.deepEqual(parseSeeds("0, 1 5-7,1"), [0, 1, 5, 6, 7]);
  for (const bad of ["", "a", "3-1", "0-999", "1.5", "-2"]) assert.equal(parseSeeds(bad), null, bad);
});

test("arguments keep quoted parts together", () => {
  const args = ["--data", "{data}", "--note", "two words"];
  assert.deepEqual(parseArguments(`--data {data} --note "two words"`), args);
  assert.deepEqual(parseArguments(joinArguments(args)), args);
});
