import assert from "node:assert/strict";
import { loadOptions, paths } from "./src/api.js";

const cases = [
  [paths.categories, ["bags", "electronics", "keys"]],
  [paths.types, ["lost", "found"]],
];

for (const [path, codes] of cases) {
  const rows = await loadOptions(path, AbortSignal.timeout(20000), "http://127.0.0.1:5173");
  for (const code of codes) {
    const row = rows.find(row => row.code === code);
    assert.ok(row, "Missing " + code);
    assert.match(row.label_he, /[א-ת]/);
  }
  console.log("OK", path, rows.length);
}
