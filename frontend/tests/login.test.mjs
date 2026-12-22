import assert from "node:assert/strict";
import { test } from "node:test";
import { login, verifySession } from "../src/authApi.js";

const form = { email: "student@example.org", password: " test only " };
const id = "10000000-0000-4000-8000-000000000001";
const profile = { authenticated: true, user: { id } };
const reply = (status, data = {}) => Response.json(data, { status });
const ok = () => reply(200, profile);

test("missing or malformed fields are rejected before sending credentials", async t => {
  const fetch = t.mock.method(globalThis, "fetch", () => {});
  for (const email of [null, 5, "", "   ", "abc", "me@@example.org", "a@b", "x @test.net"]) {
    const { errors } = await login({ email, password: "" });
    assert.deepEqual(Object.keys(errors), ["email", "password"]);
    assert.match(errors.email, /[א-ת]/);
  }
  assert.deepEqual(Object.keys((await login({ email: form.email })).errors), ["password"]);
  assert.equal(fetch.mock.callCount(), 0);
});

test("login only posts email and password to FastAPI using same-origin cookies", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () => ok());
  const signal = new AbortController().signal;
  const result = await login({ ...form, email: " student@example.org  ", owner: id, display_name: "A" }, signal);
  assert.deepEqual(result, { expectedId: id });
  assert.equal(fetch.mock.callCount(), 1);
  const [url, init] = fetch.mock.calls[0].arguments;
  assert.equal(url, "/api/auth/login");
  assert.equal(init.method, "POST");
  assert.equal(init.credentials, "same-origin");
  assert.equal(init.cache, "no-store");
  assert.equal(init.redirect, "error");
  assert.equal(init.signal, signal);
  assert.deepEqual(init.headers, { "Content-Type": "application/json" });
  assert.deepEqual(JSON.parse(init.body), form);
});

test("login preserves short, spaced and Unicode passwords without the signup rule", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () => reply(401));
  for (const password of ["a", "  ", "  א🔑  "]) {
    const response = await login({ ...form, password });
    assert.equal(response.denied, true);
    assert.equal(JSON.parse(fetch.mock.calls.at(-1).arguments[1].body).password, password);
  }
});

test("all 401 responses show the same Hebrew refusal without account details", async t => {
  const replies = [
    reply(401, { code: "user_not_found", message: form.email }),
    reply(401, { code: "invalid_credentials", detail: form.password }),
    reply(401, { code: "email_not_confirmed", user: { id } }),
    new Response("arbitrary fault", { status: 401 }),
  ];
  t.mock.method(globalThis, "fetch", async () => replies.shift());
  while (replies.length) {
    assert.deepEqual(await login(form), { denied: true, message: "לא ניתן להתחבר עם הפרטים שהוזנו." });
  }
});

test("422 displays local corrections for recognised fields only", async t => {
  const replies = [
    reply(422, { code: "invalid_fields", fields: { email: form.email, password: form.password, role: "admin" } }),
    reply(422, { code: "invalid_fields", fields: { role: "invalid" } }),
    reply(422, { detail: form.password }),
  ];
  t.mock.method(globalThis, "fetch", async () => replies.shift());
  assert.deepEqual((await login(form)).errors, { email: "יש להזין כתובת דוא״ל תקינה.", password: "יש להזין סיסמה." });
  while (replies.length) assert.match((await login(form)).message, /^[א-ת]/);
});

test("origin, throttling and outages have distinct messages and no automatic retry", async t => {
  const statuses = [403, 429, 503];
  const fetch = t.mock.method(globalThis, "fetch", async () => reply(statuses.shift(), { message: "private" }));
  const messages = new Set();
  for (let i = 0; i < 3; i++) {
    const result = await login(form);
    assert.equal(result.denied, false);
    assert.match(result.message, /^[א-ת]/);
    assert.doesNotMatch(result.message, /private/);
    messages.add(result.message);
  }
  assert.equal(messages.size, 3);
  assert.equal(fetch.mock.callCount(), 3);
});

test("a malformed or unexpected login response never enables the session check", async t => {
  const replies = [
    reply(202, profile), reply(200), reply(200, { ...profile, authenticated: false }),
    reply(200, { ...profile, access_token: "private" }),
    reply(200, { ...profile, user: { id, email: form.email } }),
    reply(200, { ...profile, user: { id: "00000000-0000-0000-0000-000000000000" } }),
    reply(200, { ...profile, user: { id: "invalid" } }),
    new Response("<html>private</html>"), new Response(null, { status: 204 }),
  ];
  t.mock.method(globalThis, "fetch", async () => replies.shift());
  while (replies.length) {
    const result = await login(form);
    assert.deepEqual(Object.keys(result), ["message"]);
    assert.doesNotMatch(result.message, /private/);
  }
});

test("network failure is recoverable by a manual login without exposing exceptions", async t => {
  let offline = true;
  const fetch = t.mock.method(globalThis, "fetch", async () => {
    if (offline) throw new Error("private");
    return ok();
  });
  const failure = await login(form);
  assert.doesNotMatch(failure.message, /private/);
  assert.equal(fetch.mock.callCount(), 1);
  offline = false;
  assert.deepEqual(await login(form), { expectedId: id });
});

test("S02 needs a second request to the server for the same account", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () => ok());
  const result = await login(form);
  assert.equal(result.state, undefined);
  const signal = new AbortController().signal;
  assert.deepEqual(await verifySession(signal, result.expectedId), { state: "member", id });
  assert.equal(fetch.mock.callCount(), 2);
  const [path, init] = fetch.mock.calls[1].arguments;
  assert.equal(path, "/api/auth/session");
  assert.equal(init.method ?? "GET", "GET");
  assert.equal(init.cache, "no-store");
  assert.equal(init.credentials, "same-origin");
  assert.equal(init.redirect, "error");
  assert.equal(init.body, undefined);
  assert.equal(init.signal, signal);
});

test("refused, expired and mismatched sessions cannot open S02 after a login", async t => {
  const replies = [ok(), reply(401), reply(200, { ...profile, user: { id: "20000000-0000-4000-8000-000000000002" } })];
  t.mock.method(globalThis, "fetch", async () => replies.shift());
  const { expectedId } = await login(form);
  while (replies.length) assert.deepEqual(await verifySession(undefined, expectedId), { state: "guest" });
});

test("503 after POST is recoverable by repeating only GET session", async t => {
  const replies = [ok(), reply(503), ok()];
  const fetch = t.mock.method(globalThis, "fetch", async () => replies.shift());
  const { expectedId } = await login(form);
  assert.deepEqual(await verifySession(undefined, expectedId), { state: "unavailable" });
  assert.deepEqual(await verifySession(undefined, expectedId), { state: "member", id });
  assert.deepEqual(fetch.mock.calls.map(c => c.arguments[0]),
    ["/api/auth/login", "/api/auth/session", "/api/auth/session"]);
});

test("an offline or invalid session response stays blocked even with a prior login ID", async t => {
  const replies = [new Response("unexpected"), reply(200, { ...profile, token: "private" }), reply(429), reply(403)];
  t.mock.method(globalThis, "fetch", async () => {
    if (replies.length) return replies.shift();
    throw new Error("private");
  });
  for (let i = 0; i < 5; i++) assert.deepEqual(await verifySession(undefined, id), { state: "unavailable" });
});
