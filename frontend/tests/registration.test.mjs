import assert from "node:assert/strict";
import { test } from "node:test";
import { prepareRegistration, readSession, register } from "../src/registrationApi.js";

const form = { email: "student@example.org", password: " test 42" };
const waiting = { status: "check_email_or_sign_in", authenticated: false };
const user = { id: "00000000-0000-4000-8000-000000000001" };
const reply = (status, data) => Response.json(data, { status });

test("empty and malformed fields are rejected together before any POST", async t => {
  const fetch = t.mock.method(globalThis, "fetch", () => { throw new Error("Unexpected request"); });
  for (const email of ["", "   ", "abc", "a@b", "a@b.", "hey @example.org", "me@@example.org"]) {
    const result = await register({ email, password: "123" });
    assert.deepEqual(Object.keys(result.errors), ["email", "password"]);
    assert.match(result.errors.email, /[א-ת]/);
    assert.match(result.errors.password, /8/);
  }
  assert.ok(prepareRegistration({ email: form.email }).errors.password);
  assert.equal(fetch.mock.callCount(), 0);
});

test("7 Unicode characters fail even if they use 8 UTF-16 units. 8 pass", () => {
  assert.ok(prepareRegistration({ ...form, password: "123456🐈" }).errors.password);
  const password = "1234567🐈";
  assert.equal(prepareRegistration({ ...form, password }).body.password, password);
});

test("only email and password are sent when the optional name is blank", () => {
  const values = { ...form, email: " student@example.org ", display_name: "  ", role: "owner" };
  assert.deepEqual(prepareRegistration(values), { body: form });
});

test("POST uses the A3 endpoint, preserves the password and trims the name", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () => reply(202, waiting));
  const signal = new AbortController().signal;
  const result = await register({ ...form, display_name: " נועה ", owner_id: "ignore" }, signal);
  assert.equal(fetch.mock.callCount(), 1);
  const [path, options] = fetch.mock.calls[0].arguments;
  assert.equal(path, "/api/auth/register");
  assert.equal(options.method, "POST");
  assert.equal(options.headers["Content-Type"], "application/json");
  assert.equal(options.credentials, "same-origin");
  assert.equal(options.redirect, "error");
  assert.equal(options.signal, signal);
  assert.deepEqual(JSON.parse(options.body), { ...form, display_name: "נועה" });
  assert.deepEqual(result, { pending: true });
});

test("a repeat registration returns the same pending state and no account details", async t => {
  t.mock.method(globalThis, "fetch", async () => reply(202, { ...waiting, user }));
  assert.deepEqual(await register(form), { pending: true });
  assert.deepEqual(await register(form), { pending: true });
});

test("422 maps only the permitted field messages", async t => {
  const fields = { email: "כתובת שגויה", password: "סיסמה קצרה מדי", display_name: "שם שגוי" };
  t.mock.method(globalThis, "fetch", async () => reply(422, {
    code: "invalid_fields", fields: { ...fields, other: "discard" }, detail: "discard",
  }));
  assert.deepEqual(await register(form), { errors: fields });
});

test("unexpected 422 and malformed successful responses give a safe retry message", async t => {
  const replies = [
    reply(422, { detail: "sensitive" }), reply(422, { code: "invalid_fields", fields: {} }),
    reply(202, { ...waiting, authenticated: true }), reply(200, waiting),
    new Response("<html>sensitive</html>", { status: 202 }),
  ];
  t.mock.method(globalThis, "fetch", async () => replies.shift());
  while (replies.length) {
    const result = await register(form);
    assert.match(result.message, /[א-ת]/);
    assert.doesNotMatch(result.message, /sensitive/);
    assert.equal(result.pending, undefined);
  }
});

test("403, 429, 503 have distinct messages and do not trigger automatic retries", async t => {
  const statuses = [403, 429, 503];
  const fetch = t.mock.method(globalThis, "fetch", async () => reply(statuses.shift(), {}));
  const messages = new Set();
  for (let i = 0; i < 3; i++) {
    const result = await register(form);
    assert.match(result.message, /[א-ת]/);
    messages.add(result.message);
  }
  assert.equal(messages.size, 3);
  assert.equal(fetch.mock.callCount(), 3);
});

test("an offline registration can be retried without leaking network details", async t => {
  let offline = true;
  t.mock.method(globalThis, "fetch", async () => {
    if (offline) throw new Error("sensitive");
    return reply(202, waiting);
  });
  const failed = await register(form);
  assert.doesNotMatch(failed.message, /sensitive/);
  offline = false;
  assert.deepEqual(await register(form), { pending: true });
});

test("GET session uses cookies without caching and relies only on an authenticated 200", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () => reply(200, { authenticated: true, user }));
  assert.equal(await readSession(), "member");
  const [path, options] = fetch.mock.calls[0].arguments;
  assert.equal(path, "/api/auth/session");
  assert.equal(options.method || "GET", "GET");
  assert.equal(options.cache, "no-store");
  assert.equal(options.credentials, "same-origin");
});

test("a missing session and a temporary outage are handled differently", async t => {
  const replies = [reply(401, {}), reply(503, {}), reply(403, {})];
  t.mock.method(globalThis, "fetch", async () => replies.shift());
  assert.equal(await readSession(), "guest");
  assert.equal(await readSession(), "unavailable");
  assert.equal(await readSession(), "unavailable");
});

test("an invalid profile, network error or HTML can never open S02", async t => {
  const responses = [
    reply(200, { authenticated: true }), reply(200, { authenticated: false, user }),
    reply(200, { authenticated: true, user: { id: "0" } }),
    reply(200, { authenticated: true, user: { id: "00000000-0000-0000-0000-000000000000" } }),
    reply(202, { authenticated: true, user }), new Response("<html>oops</html>"),
  ];
  t.mock.method(globalThis, "fetch", async () => {
    if (!responses.length) throw new Error("offline");
    return responses.shift();
  });
  while (responses.length) assert.equal(await readSession(), "unavailable");
  assert.equal(await readSession(), "unavailable");
});
