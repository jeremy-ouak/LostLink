import { test } from "node:test";
import assert from "node:assert/strict";
import { saveReport, loadFoundSummaries, completeClues } from "../src/reportsApi.js";

const id = "10000000-0000-4000-8000-000000000001";
const summary = { report_type: "found", category_code: "bags" };
const input = { ...summary, location_kind: "known", location_label: "Test",
  description: "private text", private_clues: "do not display",
  event_start: "2026-12-16T09:00:00+02:00" };
const ack = { report_id: id, report_type: "found", status: "pending_match",
  match_status: "pending", needs_more_clues: false, summary };

test("finder receives only the projected server summary, with or without a clue", async t => {
  let missing;
  t.mock.method(globalThis, "fetch", async () => Response.json(
    { ...ack, needs_more_clues: missing, owner_id: "B", summary: { ...input, photo_id: "secret" } },
    { status: 201 }));
  for (missing of [true, false]) {
    const saved = await saveReport({ ...input, private_clues: missing ? "  " : input.private_clues });
    assert.deepEqual(saved, { ok: true, data: { ...ack, needs_more_clues: missing } });
  }
});

test("missing or inconsistent found summary gives no confirmation and no retry", async t => {
  let value;
  const fetch = t.mock.method(globalThis, "fetch", async () =>
    Response.json({ ...ack, summary: value }, { status: 201 }));
  const variants = [undefined, null, {}, { ...summary, category_code: "keys" },
    { ...summary, report_type: "lost" }];
  for (value of variants) {
    assert.deepEqual(await saveReport(input), { ok: false, code: "save_unconfirmed" });
  }
  assert.equal(fetch.mock.callCount(), variants.length);
});

test("read uses only the caller's loss, no cache, and discards all private fields", async t => {
  const signal = new AbortController().signal;
  const mock = t.mock.method(globalThis, "fetch", async () => Response.json({
    owner_id: "A", summaries: [{ ...input, photo_id: "x", owner_id: "B", report_id: id }],
  }));
  assert.deepEqual(await loadFoundSummaries(id, signal), { ok: true, data: { summaries: [summary] } });
  assert.deepEqual(mock.mock.calls[0].arguments, [
    "/api/reports/" + id + "/found-summaries",
    { method: "GET", cache: "no-store", credentials: "same-origin", redirect: "error", signal }
  ]);
});

test("no grant is an empty list, not an error", async t => {
  t.mock.method(globalThis, "fetch", async () => Response.json({ summaries: [] }));
  assert.deepEqual(await loadFoundSummaries(id), { ok: true, data: { summaries: [] } });
});

test("malformed lists and partial or offline responses never display a stale card", async t => {
  let make;
  t.mock.method(globalThis, "fetch", async () => make());
  for (make of [
    () => Response.json({ summaries: [summary, null] }),
    () => Response.json({ summaries: [{ ...summary, category_code: "  " }] }),
    () => Response.json({ summaries: [{ ...summary, report_type: "lost" }] }),
    () => Response.json({ summaries: "private" }), () => new Response("html"),
    () => Response.json({ summaries: [summary] }, { status: 202 }),
    () => { throw new Error("network details"); }
  ]) assert.deepEqual(await loadFoundSummaries(id), { ok: false, code: "temporarily_unavailable" });
});

test("refused summary reads return only local error codes", async t => {
  let status;
  const mock = t.mock.method(globalThis, "fetch", async () =>
    Response.json({ description: "private" }, { status }));
  for (const [n, code] of [[401,"login_required"],[403,"forbidden"],[404,"not_found"],
    [422,"invalid_fields"],[429,"too_many_requests"],[503,"temporarily_unavailable"]]) {
    status = n;
    assert.deepEqual(await loadFoundSummaries(id), { ok: false, code });
  }
  assert.equal(mock.mock.callCount(), 6);
});

test("bad report references never reach the server", async t => {
  const mock = t.mock.method(globalThis, "fetch", async () => {});
  for (const value of ["", 42, "not-an-id", id + "/more"]) {
    assert.equal((await loadFoundSummaries(value)).code, "invalid_fields");
    assert.equal((await completeClues(value, "test")).code, "invalid_fields");
  }
  assert.equal(mock.mock.callCount(), 0);
});
