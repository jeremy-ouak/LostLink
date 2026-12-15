import assert from "node:assert/strict";
import { test } from "node:test";
import { checkRows, loadOptions, paths } from "../src/api.js";

const lost = { code: "lost", label_he: "איבדתי חפץ", description_he: "תיאור אובדן" };
const found = { code: "found", label_he: "מצאתי חפץ", description_he: "תיאור מציאה" };
const bags = { code: "bags", label_he: "תיקים" };

test("labels and descriptions are taken from the API", () => {
  const input = [found, lost];
  assert.deepEqual(checkRows(paths.types, input), [lost, found]);
  assert.deepEqual(input, [found, lost]);
});
test("new categories are displayed without frontend changes", () => {
  const categories = [bags, { code: "books", label_he: "ספרים" }];
  assert.deepEqual(checkRows(paths.categories, categories), categories);
});
test("empty data cannot pass as a successful list", () => {
  for (const value of [null, [], {}, [null], ["missing"]]) {
    assert.throws(() => checkRows(paths.categories, value));
  }
});
test("duplicate codes or blank labels are rejected", () => {
  assert.throws(() => checkRows(paths.categories, [bags, bags]));
  assert.throws(() => checkRows(paths.categories, [{ ...bags, label_he: " " }]));
});
test("the two report types and their descriptions are required", () => {
  assert.throws(() => checkRows(paths.types, [found]));
  assert.throws(() => checkRows(paths.types, [lost, { ...found, description_he: null }]));
});
test("HTTP errors are shown as failures", async t => {
  t.mock.method(globalThis, "fetch", async () => new Response("Unavailable", { status: 502 }));
  await assert.rejects(loadOptions(paths.types), /HTTP 502/);
});
test("unexpected HTML cannot be mistaken for data", async t => {
  t.mock.method(globalThis, "fetch", async () => new Response("<html></html>"));
  await assert.rejects(loadOptions(paths.categories), SyntaxError);
});
test("a valid JSON response reaches the interface unchanged", async t => {
  t.mock.method(globalThis, "fetch", async () => Response.json([bags]));
  assert.deepEqual(await loadOptions(paths.categories), [bags]);
});
