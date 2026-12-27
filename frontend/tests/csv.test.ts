import assert from "node:assert/strict";
import { test } from "node:test";
import { toCsv } from "../src/lib/csv.ts";

test("commas, quotes and line breaks stay inside their cell", () => {
  assert.equal(toCsv(["a", "b"], [["x, y", 'say "hi"'], ["two\nlines", 0.5]]), 'a,b\r\n"x, y","say ""hi"""\r\n"two\nlines",0.5\r\n');
});

test("text from a paper can never become a formula, and numbers stay numbers", () => {
  assert.equal(toCsv(["v"], [["=1+1"], ["@x"], [-0.5], [null], [undefined]]), "v\r\n'=1+1\r\n'@x\r\n-0.5\r\n\r\n\r\n");
});
