import test from "node:test";
import assert from "node:assert/strict";
import { loadMatchReasons } from "../src/reportsApi.js";

const id = "88888888-8888-4888-8888-888888888888";
const reason = { report_type: "found", category_code: "bags",
  reason_he: "שני הדיווחים שייכים לקטגוריית תיקים." };

test("J08 reads only from the loss and discards extra fields and revoked access", async t => {
  let suggestions = [{ ...reason, found_id: "private", private_clues: "secret" }];
  const request = t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/reports/" + id + "/match-reasons");
    assert.equal(options.cache, "no-store");
    assert.equal(options.credentials, "same-origin");
    return Response.json({ suggestions });
  });
  assert.equal((await loadMatchReasons("../")).ok, false);
  assert.equal(request.mock.callCount(), 0);
  assert.deepEqual((await loadMatchReasons(id)).data, { suggestions: [reason] });
  suggestions = [];
  assert.deepEqual((await loadMatchReasons(id)).data, { suggestions: [] });
  assert.equal((await loadMatchReasons(id, AbortSignal.abort())).ok, false);
});

test("J08 rejects the entire response on invalid, foreign or free text and handles errors", async t => {
  let response;
  t.mock.method(globalThis, "fetch", async () => response);
  for (const bad of [null, { ...reason, category_code: "keys" }, { ...reason, reason_he: "private" },
    { ...reason, report_type: "lost" }]) {
    response = Response.json({ suggestions: [reason, bad] });
    assert.equal((await loadMatchReasons(id)).ok, false);
  }
  for (const status of [401, 404, 502]) {
    response = Response.json({}, { status });
    assert.equal((await loadMatchReasons(id)).ok, false);
  }
});
