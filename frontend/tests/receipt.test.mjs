import { test } from "node:test";
import assert from "node:assert/strict";
import { saveReport, completeClues } from "../src/reportsApi.js";

const id = "20000000-0000-4000-8000-000000000002";
const input = { report_type: "lost", category_code: "bags", description: "demo",
  event_start: "2026-12-16T10:00:00+02:00", location_kind: "unknown" };
const summary = { report_type: "found", category_code: "bags" };
const ack = { report_id: id, report_type: "lost", status: "pending_match",
  match_status: "pending", needs_more_clues: false };

for (const [what, status, changes] of [
  ["creation pending (202)", 202, {}],
  ["a blank identifier", 201, { report_id: "  " }],
  ["a non-text identifier", 201, { report_id: 42 }],
  ["a non-UUID identifier", 201, { report_id: "invalid" }],
  ["a lost item requiring private clues", 201, { needs_more_clues: true }]
]) {
  test("saveReport refuses " + what, async t => {
    const post = t.mock.method(globalThis, "fetch", async () =>
      Response.json({ ...ack, ...changes }, { status }));
    const result = await saveReport(input);
    assert.equal(result.ok, false);
    assert.equal(result.code, "save_unconfirmed");
    assert.equal(post.mock.callCount(), 1);
  });
}

test("a find without clues needs a reminder", async t => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json({ ...ack, summary, report_type: "found" }, { status: 201 }));
  const result = await saveReport({ ...input, report_type: "found",
    location_kind: "known", location_label: "Campus", private_clues: "   " });
  assert.equal(result.ok, false);
  assert.equal(result.code, "save_unconfirmed");
});

test("completeClues does not confirm a pending write", async t => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json({ report_id: id, needs_more_clues: false }, { status: 202 }));
  assert.equal((await completeClues(id, "test")).code, "save_unconfirmed");
});

test("a find with clues and a confirmed receipt is accepted", async t => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json({ ...ack, summary, report_type: "found" }, { status: 201 }));
  const result = await saveReport({ ...input, report_type: "found",
    location_kind: "known", location_label: "Campus", private_clues: "demo" });
  assert.equal(result.ok, true);
  assert.equal(result.data.needs_more_clues, false);
});
