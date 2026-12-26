import test from "node:test";
import assert from "node:assert/strict";
import { fieldMessages, photoError, prepareReport, serverErrors } from "../src/reportFields.js";
import { loadOwnReport } from "../src/reportsApi.js";

const example = {
  type: "lost", category: "bags", description: "  תיק כחול  ",
  start: "2026-12-13T10:15", end: "2026-12-13T12:00",
  locationKind: "unknown", locationLabel: "hidden", privateClues: "private",
};
const image = { type: "image/png", size: 100 };

test("a report accepts text, an image or both but not a blank description without an image", () => {
  for (const type of ["lost", "found"]) {
    const base = { ...example, type, locationKind: "known" };
    assert.equal(prepareReport(base).values.description, "תיק כחול");
    assert.equal(prepareReport({ ...base, photo: image, description: " " }).values.description, undefined);
    assert.equal(prepareReport({ ...base, photo: image }).values.description, "תיק כחול");
    assert.equal(prepareReport({ ...base, photo: null, description: " " }).errors.description, fieldMessages.description);
  }
});

test("the selected category is used and unknown locations never send the previous label or clue", () => {
  const { values } = prepareReport({ ...example, category: "keys" });
  assert.equal(values.category_code, "keys");
  assert.equal(values.description, "תיק כחול");
  assert.equal(values.location_label, undefined);
  assert.equal(values.private_clues, undefined);
  assert.equal(values.event_start, new Date(example.start).toISOString());
  assert.equal(values.event_end, new Date(example.end).toISOString());
});

test("reject inverted periods, invalid dates, unknown found locations and missing labels", () => {
  assert.ok(prepareReport({ ...example, start: example.end, end: example.start }).errors.event_end);
  assert.ok(prepareReport({ ...example, start: "bad date" }).errors.event_start);
  assert.ok(prepareReport({ ...example, type: "found" }).errors.location_kind);
  assert.ok(prepareReport({ ...example, locationKind: "approximate", locationLabel: " " }).errors.location_label);
});

test("an invalid or server-rejected photo blocks submission until replaced or explicitly removed", () => {
  for (const photo of [{ ...image, type: "image/gif" }, { ...image, size: 0 }, { ...image, size: 3145729 }]) {
    assert.ok(prepareReport({ ...example, photo }).errors.photo);
  }
  assert.equal(photoError({ type: "image/jpeg", size: 3145728 }), "");
  assert.ok(prepareReport({ ...example, photo: image, rejectedPhoto: fieldMessages.photo }).errors.photo);
  assert.ok(prepareReport({ ...example, photo: null, rejectedPhoto: photoError(null) }).values);
});

test("server field names are allow-listed and unknown or empty responses produce a visible general error", () => {
  assert.deepEqual(serverErrors({ category_code: "secret" }), { category_code: fieldMessages.category_code });
  for (const fields of [undefined, null, {}, { secret: 1 }, { constructor: 1 }]) {
    assert.deepEqual(serverErrors(fields), { data: fieldMessages.data });
  }
});

const id = "10be5889-0001-4a00-8025-9a7380990d5f";
const loss = {
  report_id: id, report_type: "lost", category_code: "bags", event_start: "2026-12-13T08:15:00Z",
  event_end: "2026-12-13T10:00:00Z", description: "תיק כחול", location_kind: "unknown",
  location_label: null, status: "searching", has_photo: false, needs_more_clues: false,
};

test("a fresh owner GET is required each time and refusal never returns cached details", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async (path, options) => {
    assert.equal(path, "/api/reports/" + id);
    assert.equal(options.credentials, "same-origin");
    assert.equal(options.method, "GET");
    assert.equal(options.redirect, "error");
    assert.equal(options.cache, "no-store");
    return Response.json({ ...loss, private_clues: "hide", owner_id: "hide" });
  });
  assert.deepEqual(await loadOwnReport("../other"), { ok: false, code: "invalid_fields" });
  assert.equal(fetch.mock.callCount(), 0);
  assert.deepEqual(await loadOwnReport(id.toUpperCase()), { ok: true, data: loss });
  for (const [status, code] of [[401, "login_required"], [403, "forbidden"], [404, "not_found"],
    [429, "too_many_requests"], [503, "temporarily_unavailable"]]) {
    fetch.mock.mockImplementation(async () => Response.json(loss, { status }));
    assert.deepEqual(await loadOwnReport(id), { ok: false, code });
  }
  assert.equal(fetch.mock.callCount(), 6);
});

test("a partial, mismatched, offline or unusable response never opens a report", async t => {
  const fetch = t.mock.method(globalThis, "fetch");
  for (const data of [{ report_id: id }, { ...loss, report_id: id.replace("10be", "aaaa") },
    { ...loss, event_start: "bad" }, { ...loss, report_type: "found" }, { ...loss, description: {} }]) {
    fetch.mock.mockImplementation(async () => Response.json(data));
    assert.deepEqual(await loadOwnReport(id, undefined, "lost"), { ok: false, code: "temporarily_unavailable" });
  }
  fetch.mock.mockImplementation(async () => { throw new Error("offline"); });
  assert.deepEqual(await loadOwnReport(id), { ok: false, code: "temporarily_unavailable" });
});

test("a reopened find uses only the two permitted fields in the server summary", async t => {
  const summary = { report_type: "found", category_code: "bags" };
  const found = { ...loss, report_type: "found", location_kind: "known", location_label: "מקום בדיקה" };
  const fetch = t.mock.method(globalThis, "fetch", async () => Response.json({
    ...found, summary: { ...summary, owner: "hide", private_clues: "hide", photo: "hide" },
  }));
  assert.deepEqual(await loadOwnReport(id), { ok: true, data: { ...found, summary } });
  for (const invalid of [null, { ...summary, category_code: "keys" }]) {
    fetch.mock.mockImplementation(async () => Response.json({ ...found, summary: invalid }));
    assert.equal((await loadOwnReport(id)).ok, false);
  }
});
