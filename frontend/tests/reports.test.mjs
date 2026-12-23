import test from "node:test";
import assert from "node:assert/strict";
import { saveReport, completeClues } from "../src/reportsApi.js";

const input = { report_type: "lost", category_code: "bags", description: "demo",
  event_start: "2026-12-16T10:00:00+02:00", location_kind: "unknown" };
const id = "10000000-0000-4000-8000-000000000001";
const summary = { report_type: "found", category_code: "bags" };
const ack = { report_id: id, report_type: "lost", status: "pending_match",
  match_status: "pending", needs_more_clues: false };
function mock(t, handler) {
  const before = globalThis.fetch;
  globalThis.fetch = handler;
  t.after(() => { globalThis.fetch = before; });
}
test("data only, no owner, status, key or photo ID", async (t) => {
  let sent;
  mock(t, async (url, options) => {
    sent = { url, options };
    return Response.json({ ...ack, private_clues: "hidden" }, { status: 201 });
  });
  const result = await saveReport({ ...input, owner_id: "x", photo_id: "x", status: "x" });
  assert.deepEqual(result, { ok: true, data: ack });
  assert.equal(sent.url, "/api/reports");
  assert.equal(sent.options.credentials, "same-origin");
  assert.deepEqual(JSON.parse(sent.options.body.get("data")), input);
  assert.equal(sent.options.body.has("photo"), false);
});
test("separate file and found reminder", async (t) => {
  let body;
  mock(t, async (_, opts) => {
    body = opts.body;
    return Response.json({ ...ack, summary, report_type: "found", needs_more_clues: true }, {status:201});
  });
  const result = await saveReport({ ...input, report_type: "found", location_kind: "known",
    location_label: "Campus" }, new Blob(["abc"], { type: "image/png" }));
  assert.equal(result.data.needs_more_clues, true);
  assert.equal(await body.get("photo").text(), "abc");
});
test("client errors preserve field codes", async (t) => {
  let status;
  mock(t, async () => Response.json({fields: { photo: "invalid_photo" }}, { status }));
  for (const [n, code] of [[400,"upload_failed"], [401,"login_required"], [403,"forbidden"],
    [413,"photo_too_large"], [422,"invalid_fields"], [429,"too_many_requests"],
    [502,"save_unconfirmed"], [503,"temporarily_unavailable"]]) {
    status = n;
    const response = await saveReport(input);
    assert.equal(response.ok, false);
    assert.equal(response.code, code);
    if (status === 422) assert.equal(response.fields.photo,"invalid_photo");
  }
});
test("no retry after an ambiguous result", async (t) => {
  let calls = 0;
  mock(t, async () => { calls++; throw new Error("timeout"); });
  assert.equal((await saveReport(input)).code, "save_unconfirmed");
  assert.equal(calls, 1);
});
test("a partial receipt is never a success", async (t) => {
  mock(t, async () => Response.json({report_id:id, needs_more_clues:false}, {status:201}));
  assert.equal((await saveReport(input)).ok, false);
});
test("complement sends only the clue and drops private fields", async (t) => {
  let received;
  mock(t, async (path, opt) => {
    received = {path, body: JSON.parse(opt.body)};
    return Response.json({report_id:id, needs_more_clues:false, original:"private"});
  });
  assert.deepEqual(await completeClues(id,"note"),
    { ok: true, data:{report_id:id, needs_more_clues:false} });
  assert.deepEqual(received, {path:`/api/reports/${id}/clues`, body:{private_clues:"note"}});
});
