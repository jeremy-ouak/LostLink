import test from "node:test";
import assert from "node:assert/strict";
import { loadMyReports, loadReport } from "../src/reportsApi.js";

const id = "88888888-8888-4888-8888-888888888888";
const row = { report_id: id, report_type: "lost", category_code: "bags",
  event_start: "2026-12-16T09:00:00Z", status: "searching", match_status: "pending" };
const detail = { ...row, description: "Sac", location_label: null, location_kind: "unknown",
  event_end: row.event_start, needs_more_clues: false, has_photo: false,
  allowed_actions: ["read_summaries", "complete_clues", "contact"], private_clues: "secret" };

test("US06 • reads have no caller-controlled account and no extra fields", async t => {
  const mock = t.mock.method(globalThis, "fetch", async (url, opt) => {
    assert.equal(opt.method, "GET");
    assert.equal(opt.cache, "no-store");
    assert.equal(opt.credentials, "same-origin");
    if (url === "/api/reports") return Response.json({ reports: [detail] });
    assert.equal(url, "/api/reports/" + id);
    return Response.json(detail);
  });
  assert.deepEqual(await loadMyReports(), { ok: true, data: { reports: [row] } });
  const result = await loadReport(id);
  assert.deepEqual(result.data.allowed_actions, ["read_summaries"]);
  assert.ok(!("private_clues" in result.data));
  assert.equal((await loadReport("../")).ok, false);
  assert.equal(mock.mock.callCount(), 2);
});

test("US06 • empty, failure and revoked session stay distinct", async t => {
  let reply;
  t.mock.method(globalThis, "fetch", async () => reply);
  reply = Response.json({ reports: [] });
  assert.deepEqual((await loadMyReports()).data, { reports: [] });
  for (const bad of [{}, { reports: [null] }, { reports: [{ ...row, match_status: "x" }] }]) {
    reply = Response.json(bad);
    assert.equal((await loadMyReports()).ok, false);
  }
  reply = Response.json({ ...detail, report_id: id.replace("8", "1") });
  assert.equal((await loadReport(id)).ok, false);
  reply = Response.json({}, { status: 404 });
  assert.equal((await loadReport(id)).code, "not_found");
  reply = Response.json({}, { status: 401 });
  assert.equal((await loadMyReports()).code, "login_required");
  reply = Response.json({ reports: [row] });
  assert.equal((await loadMyReports(AbortSignal.abort())).ok, false);
});
