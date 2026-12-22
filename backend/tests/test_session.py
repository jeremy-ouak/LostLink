"""US02 / B2. The private example routes and fictitious records exist only here."""

import asyncio
import threading
import unittest
from unittest.mock import patch

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from auth_state import Session, TemporaryStore
from registration import create_registration_router
from session_access import SessionAccess, current_user_id, site_origin

SITE = "http://localhost:5173"
SUPABASE = "https://provider.example.invalid"
LOGIN = "/api/auth/login"
SESSION = "/api/auth/session"
REGISTER = "/api/auth/register"
CALLBACK = "/api/auth/callback?code=only-an-offline-example"
DOCS = "/api/b2-example"
A = "00000000-0000-4000-8000-000000000070"
B = "00000000-0000-4000-8000-000000000071"
FORM = {"email": "a@example.org", "password": "fictitious-credential"}
STAMP = "2026-12-21T01:45:00.123456Z"


def provider_user(uid=A):
    return {
        "id": uid, "email": FORM["email"] if uid == A else "b@example.org",
        "email_confirmed_at": STAMP, "user_metadata": {"name": "hidden-marker"},
    }


def grant(uid=A):
    return httpx.Response(200, json={
        "user": provider_user(uid), "expires_in": 900, "access_token": "offline-" + uid,
    })


class ExampleInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str


class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = FastAPI()
        self.access = SessionAccess(SUPABASE, "offline-public-key")
        self.app.include_router(create_registration_router(self.access))
        private = self.access.private_router(prefix=DOCS)
        self.items = {"1": (A, "private-A"), "2": (B, "private-B")}
        self.calls = []

        @private.get("/{item_id}")
        def read_item(item_id: str, request: Request):
            uid = current_user_id(request)
            self.calls.append(uid)
            record = self.items.get(item_id)
            if record is None or record[0] != uid:
                raise HTTPException(404, "Not found")
            return {"text": record[1]}

        @private.post("")
        def write_item(form: ExampleInput, request: Request):
            uid = current_user_id(request)
            self.calls.append(uid)
            key = str(len(self.items) + 1)
            self.items[key] = (uid, form.text)
            return {"id": key}

        self.app.include_router(private)
        self.enterContext(patch(
            "httpx.Client.send", side_effect=AssertionError("Unexpected network request")
        ))
        self.post = self.enterContext(patch("registration.httpx.post"))
        self.get = self.enterContext(patch("session_access.httpx.get"))
        self.get.side_effect = self.user_lookup
        self.a = await self.browser()

    async def browser(self):
        return await self.enterAsyncContext(httpx.AsyncClient(
            base_url=SITE, transport=httpx.ASGITransport(app=self.app),
            follow_redirects=False,
        ))

    @staticmethod
    def user_lookup(url, **kwargs):
        token = kwargs["headers"]["Authorization"]
        uid = {"Bearer offline-" + key: key for key in (A, B)}[token]
        return httpx.Response(200, json=provider_user(uid))

    async def login(self, browser, uid=A):
        self.post.return_value = grant(uid)
        response = await browser.post(LOGIN, json={
            **FORM, "email": provider_user(uid)["email"],
        }, headers={"Origin": SITE})
        self.assertEqual(response.status_code, 200)
        return browser.cookies["ll_session"]

    def rejected(self, response, status=401):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")
        for secret in (A, B, "private-A", "private-B", "hidden-marker", "offline-", FORM["password"]):
            self.assertNotIn(secret, response.text)
        expected = {401: "not_authenticated", 403: "forbidden", 503: "temporarily_unavailable"}
        if status in expected:
            self.assertEqual(response.json()["code"], expected[status])

    async def test_guest_cannot_read_or_write_even_with_a_supplied_identity(self):
        for headers in (
            {}, {"Authorization": "Bearer offline-" + A},
            {"Cookie": "ll_session=unknown"}, {"Cookie": "ll_signup=pending"},
        ):
            self.rejected(await self.a.get(SESSION, headers=headers))
            self.rejected(await self.a.get(DOCS + "/1?owner_id=" + A, headers=headers))
        reply = await self.a.post(DOCS, content=b"{", headers={
            "Origin": SITE, "Content-Type": "application/json",
        })
        self.rejected(reply)
        self.get.assert_not_called()
        self.assertFalse(self.calls)

    async def test_each_private_route_rechecks_identity_with_no_shared_cache(self):
        handle = await self.login(self.a)
        response = await self.a.get(SESSION)
        self.assertEqual(response.json(), {"authenticated": True, "user": {"id": A}})
        self.assertNotIn(handle, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.get.assert_called_once_with(
            SUPABASE + "/auth/v1/user",
            headers={"apikey": "offline-public-key", "Authorization": "Bearer offline-" + A},
            timeout=5, follow_redirects=False,
        )
        private = await self.a.get(DOCS + "/1")
        self.assertEqual(private.json(), {"text": "private-A"})
        self.assertEqual(private.headers["cache-control"], "no-store")
        self.assertEqual(self.get.call_count, 2)

    async def test_two_accounts_are_isolated_by_owner_and_unknown_items_are_indistinguishable(self):
        b = await self.browser()
        await self.login(self.a)
        await self.login(b, B)
        for browser, own, other in ((self.a, "1", "2"), (b, "2", "1")):
            self.assertEqual((await browser.get(DOCS + "/" + own)).status_code, 200)
            foreign = await browser.get(DOCS + "/" + other)
            missing = await browser.get(DOCS + "/999")
            self.rejected(foreign, 404)
            self.assertEqual(foreign.content, missing.content)

    async def test_form_query_and_headers_cannot_select_another_owner(self):
        await self.login(self.a)
        headers = {"Origin": SITE, "X-User-Id": B, "Authorization": "Bearer offline-" + B}
        response = await self.a.post(DOCS, json={"owner_id": B, "text": "private-A"}, headers=headers)
        self.rejected(response, 422)
        self.assertFalse(self.calls)
        result = await self.a.post(DOCS + "?owner_id=" + B, json={"text": "ok"}, headers=headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.items[result.json()["id"]], (A, "ok"))

    async def test_revoke_denies_old_cookie_immediately_without_affecting_second_browser(self):
        other = await self.browser()
        handle = await self.login(self.a)
        await self.login(other)
        self.assertIsNotNone(self.access.revoke(handle))
        self.assertIsNone(self.access.revoke(handle))
        self.rejected(await self.a.get(SESSION))
        self.rejected(await self.a.get(DOCS + "/1"))
        self.rejected(await self.a.post(DOCS, json={"text": "x"}, headers={"Origin": SITE}))
        self.get.assert_not_called()
        self.assertFalse(self.calls)
        self.assertEqual((await other.get(SESSION)).status_code, 200)

    async def test_session_expires_between_form_and_save(self):
        with patch("auth_state.monotonic", return_value=100):
            await self.login(self.a)
            self.assertEqual((await self.a.get(SESSION)).status_code, 200)
        with patch("auth_state.monotonic", return_value=1000):
            self.rejected(await self.a.post(DOCS, json={"text": "x"}, headers={"Origin": SITE}))
        self.assertEqual(len(self.items), 2)
        self.assertEqual(self.get.call_count, 1)

    async def test_rotation_invalidates_prior_session_for_private_reads(self):
        cookie = await self.login(self.a)
        old = await self.browser()
        old.cookies.set("ll_session", cookie)
        await self.login(self.a, B)
        self.rejected(await old.get(DOCS + "/1"))
        self.assertEqual((await self.a.get(SESSION)).json()["user"]["id"], B)
        self.rejected(await self.a.get(DOCS + "/1"), 404)
        self.assertEqual((await self.a.get(DOCS + "/2")).status_code, 200)

    async def test_revoked_at_provider_invalidates_local_cookie(self):
        for status, reason in [(401, "bad_jwt"), (403, "session_not_found"), (404, "user_not_found")]:
            await self.login(self.a)
            self.get.side_effect = [httpx.Response(status, json={"error_code": reason})]
            self.rejected(await self.a.get(SESSION))
            self.rejected(await self.a.get(DOCS + "/1"))
        self.assertEqual(self.get.call_count, 3)
        self.assertFalse(self.calls)

    async def test_provider_identity_change_or_unconfirmed_address_invalidates_session(self):
        for data in (provider_user(B), {**provider_user(), "email_confirmed_at": None}):
            await self.login(self.a)
            self.get.side_effect = [httpx.Response(200, json=data)]
            self.rejected(await self.a.get(DOCS + "/1"))
            self.rejected(await self.a.get(SESSION))
        self.assertFalse(self.calls)

    async def test_unavailable_is_503_then_valid_again_without_login(self):
        await self.login(self.a)
        failures = [
            httpx.ReadTimeout("internal-network-detail"), httpx.Response(503),
            httpx.Response(429), httpx.Response(302, headers={"Location": SITE}),
            httpx.Response(401, json={"message": "Invalid API key"}),
            httpx.Response(200, text="<html>hidden-marker</html>"),
            httpx.Response(200, json={}), httpx.Response(200, json=[]),
            httpx.Response(200, json={"id": A}),
            httpx.Response(200, json={**provider_user(), "email_confirmed_at": "bad-date"}),
        ]
        self.get.side_effect = failures
        for _ in failures:
            response = await self.a.get(SESSION)
            self.rejected(response, 503)
            self.assertNotIn("internal-network-detail", response.text)
        self.get.side_effect = self.user_lookup
        self.assertEqual((await self.a.get(SESSION)).status_code, 200)
        self.post.assert_called_once()

    async def test_outage_blocks_private_reads_and_writes_before_handler(self):
        await self.login(self.a)
        self.get.side_effect = httpx.ConnectError("private-A")
        self.rejected(await self.a.get(DOCS + "/1"), 503)
        self.rejected(await self.a.post(DOCS, json={"text": "x"}, headers={"Origin": SITE}), 503)
        with patch.object(self.access.store, "get", side_effect=OSError("private-A")):
            self.rejected(await self.a.get(SESSION), 503)
        self.assertFalse(self.calls)

    async def test_revoke_during_provider_check_cannot_open_private_data(self):
        handle = await self.login(self.a)

        def revoked(*args, **kwargs):
            self.access.revoke(handle)
            return httpx.Response(200, json=provider_user())

        self.get.side_effect = revoked
        self.rejected(await self.a.get(DOCS + "/1"))
        self.assertFalse(self.calls)

    async def test_unsafe_origins_are_refused_for_login_signup_and_private_writes(self):
        await self.login(self.a)
        self.post.reset_mock()
        for headers in (
            {}, {"Origin": "null"}, {"Origin": "http://localhost:5173.attacker.invalid"},
            {"Origin": SITE, "Sec-Fetch-Site": "cross-site"},
            [("Origin", SITE), ("Origin", "https://other.example.org")],
        ):
            for path in (LOGIN, REGISTER, DOCS):
                self.rejected(await self.a.post(path, json=FORM, headers=headers), 403)
        self.rejected(await self.a.get(SESSION, headers={"Origin": "https://other.example.org"}), 403)
        self.assertFalse(self.calls)
        self.get.assert_not_called()
        self.post.assert_not_called()

    async def test_callback_is_an_email_navigation_not_a_private_post(self):
        self.post.side_effect = [httpx.Response(200, json=provider_user()), grant()]
        await self.a.post(REGISTER, json=FORM, headers={"Origin": SITE})
        self.rejected(await self.a.get(SESSION))
        response = await self.a.get(CALLBACK, headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/")
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")
        self.assertNotIn("only-an-offline-example", str(response.headers))
        self.assertEqual((await self.a.get(SESSION)).status_code, 200)

    async def test_parallel_callbacks_exchange_the_same_pending_code_once(self):
        self.post.return_value = httpx.Response(200, json=provider_user())
        await self.a.post(REGISTER, json=FORM, headers={"Origin": SITE})
        other = await self.browser()
        other.cookies.set("ll_signup", self.a.cookies["ll_signup"])
        started, finish = threading.Event(), threading.Event()

        def exchange(*args, **kwargs):
            started.set()
            if not finish.wait(timeout=4):
                raise AssertionError("Exchange timed out")
            return grant()

        self.post.side_effect = exchange
        first = asyncio.create_task(self.a.get(CALLBACK))
        try:
            self.assertTrue(await asyncio.to_thread(started.wait, 3))
            duplicate = await asyncio.wait_for(other.get(CALLBACK), timeout=2)
            self.assertEqual(duplicate.status_code, 303)
            self.assertNotIn("ll_session", duplicate.cookies)
        finally:
            finish.set()
            accepted = await first
        self.assertIn("ll_session", accepted.cookies)
        self.assertEqual(self.post.call_count, 2)  # one signup and one exchange

    async def test_malformed_input_does_not_consume_a_valid_pending_confirmation(self):
        self.post.side_effect = [httpx.Response(200, json=provider_user()),
                                 httpx.Response(400, json={"error": "invalid_code"}), grant()]
        await self.a.post(REGISTER, json=FORM, headers={"Origin": SITE})
        await self.a.get("/api/auth/callback?code=unusable")
        self.rejected(await self.a.get(SESSION))
        self.assertEqual((await self.a.get(CALLBACK)).status_code, 303)
        self.assertEqual((await self.a.get(SESSION)).status_code, 200)

    def test_https_requires_one_configured_origin_and_no_plain_http_override(self):
        self.assertEqual(site_origin("https://app.example.org/"), "https://app.example.org")
        for url in ("http://other.invalid", "https://app.example.org/path",
                    "https://example.org@other.invalid", "https://app.example.org?bad=1"):
            with self.assertRaises(ValueError):
                site_origin(url)

    async def test_secure_cookie_on_https_and_no_localhost_exception(self):
        origin = "https://app.example.org"
        secure = await self.enterAsyncContext(httpx.AsyncClient(
            base_url=origin, transport=httpx.ASGITransport(app=self.app),
        ))
        with patch("session_access.SITE", origin):
            self.rejected(await secure.post(LOGIN, json=FORM, headers={"Origin": SITE}), 403)
            self.post.return_value = grant()
            result = await secure.post(LOGIN, json=FORM, headers={"Origin": origin})
            self.assertEqual(result.status_code, 200)
            for flag in ("Secure", "HttpOnly", "SameSite=lax", "Path=/api"):
                self.assertIn(flag, result.headers["set-cookie"])
            self.assertEqual((await secure.get(SESSION)).status_code, 200)
            self.rejected(await secure.get("http://app.example.org" + SESSION))

    def test_atomic_replacement_works_even_when_store_is_full(self):
        store = TemporaryStore[Session](limit=1)
        entry = Session(A, "unlogged")
        old = store.put(entry, 30)
        self.assertIsNone(store.put(entry, 30))
        new = store.put(entry, 30, replace=old)
        self.assertIsNotNone(new)
        self.assertIsNone(store.get(old))
        self.assertIs(store.get(new), entry)

    def test_private_example_is_not_exposed_by_main(self):
        import os
        with patch.dict(os.environ, SUPABASE_URL=SUPABASE, SUPABASE_PUBLISHABLE_KEY="offline"):
            from main import app
        paths = app.openapi()["paths"]
        self.assertFalse(any(path.startswith(DOCS) for path in paths))
        self.assertTrue({"200", "401", "403", "503"} <= set(paths[SESSION]["get"]["responses"]))
