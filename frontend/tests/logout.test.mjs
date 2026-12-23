import assert from "node:assert/strict";
import { test } from "node:test";
import { logout, logoutKey, pendingLogout, rememberLogout } from "../src/logoutApi.js";

test("logout posts only the same-origin cookie and accepts an empty 204", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () => new Response(null, { status: 204 }));
  const signal = new AbortController().signal;
  assert.equal(await logout(signal), true);
  assert.equal(fetch.mock.callCount(), 1);
  const [url, init] = fetch.mock.calls[0].arguments;
  assert.equal(url, "/api/auth/logout");
  assert.deepEqual(init, {
    method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal,
  });
});

test("an HTML page or a JSON 200 never counts as a completed logout", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () => new Response("<html>OK</html>"));
  assert.equal(await logout(), false);
  fetch.mock.mockImplementation(async () => Response.json({ ok: true }));
  assert.equal(await logout(), false);
});

test("unconfirmed responses require an explicit retry", async t => {
  const codes = [202, 302, 401, 403, 429, 500, 503];
  const fetch = t.mock.method(globalThis, "fetch", async () => new Response(null, { status: codes.shift() }));
  for (let i = 1; codes.length; i++) {
    assert.equal(await logout(), false);
    assert.equal(fetch.mock.callCount(), i);
  }
});

test("a network error is private and the next manual attempt can succeed", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () => { throw new Error("private diagnostic"); });
  assert.equal(await logout(), false);
  assert.equal(fetch.mock.callCount(), 1);
  fetch.mock.mockImplementation(async () => new Response(null, { status: 204 }));
  assert.equal(await logout(), true);
  assert.equal(fetch.mock.callCount(), 2);
});

test("cancellation leaves the logout unconfirmed", async t => {
  const controller = new AbortController();
  controller.abort();
  const fetch = t.mock.method(globalThis, "fetch", async (_, { signal }) => signal.throwIfAborted());
  assert.equal(await logout(controller.signal), false);
  assert.equal(fetch.mock.callCount(), 1);
});

function storage(t) {
  const items = new Map();
  globalThis.window = { localStorage: {
    setItem: (key, value) => items.set(key, value),
    getItem: key => items.get(key) ?? null,
    removeItem: key => items.delete(key),
  } };
  t.after(() => { delete globalThis.window; });
  return items;
}

test("the only shared value while waiting is a non-secret flag", t => {
  const items = storage(t);
  assert.equal(pendingLogout(), false);
  rememberLogout(true);
  assert.equal(pendingLogout(), true);
  assert.deepEqual([...items], [[logoutKey, "1"]]);
});

test("finishing logout removes only its own flag, even if repeated", t => {
  const items = storage(t);
  items.set("language", "he");
  rememberLogout(true);
  rememberLogout(false);
  rememberLogout(false);
  assert.equal(pendingLogout(), false);
  assert.deepEqual([...items], [["language", "he"]]);
});

test("blocked local storage does not prevent a request to the server", async t => {
  globalThis.window = { get localStorage() { throw new Error("Storage disabled"); } };
  t.after(() => { delete globalThis.window; });
  t.mock.method(globalThis, "fetch", async () => new Response(null, { status: 204 }));
  assert.equal(pendingLogout(), false);
  rememberLogout(true);
  assert.equal(await logout(), true);
  rememberLogout(false);
});
