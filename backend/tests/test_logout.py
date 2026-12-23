"""US02 / B4. FastAPI + local session store, with a simulated Supabase provider."""

import asyncio
import threading
import unittest
from unittest.mock import patch

import httpx
from fastapi import FastAPI, Request

from auth_state import Session
from logout import create_logout_router
from registration import create_registration_router
from session_access import SessionAccess, current_user_id

SITE = "http://localhost:5173"
BASE = "https://provider.example.invalid"
OUT = "/api/auth/logout"
WHO = "/api/auth/session"
DOC = "/api/test-only/report"
IDENTITY = "00000000-0000-4000-8000-000000000076"
ORIGIN = {"Origin": SITE}
TOKEN = "only-an-offline-example"


class LogoutTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = FastAPI()
        self.access = SessionAccess(BASE, "mock-key")
        app.include_router(create_registration_router(self.access))
        app.include_router(create_logout_router(self.access))
        private = self.access.private_router()
        self.reads = 0

        @private.get(DOC)
        def private_example(request: Request):
            self.reads += 1
            return {"id": current_user_id(request), "text": "private-example"}

        app.include_router(private)
        self.transport = httpx.ASGITransport(app=app)
        self.enterContext(patch("httpx.Client.send", side_effect=AssertionError("Network disabled")))
        self.post = self.enterContext(patch("logout.httpx.post", return_value=httpx.Response(204)))
        self.pause = self.enterContext(patch("logout.sleep"))
        self.user = httpx.Response(200, json={
            "id": IDENTITY, "email_confirmed_at": "2026-12-21T01:00:00Z",
        })
        self.get = self.enterContext(patch("session_access.httpx.get", return_value=self.user))
        self.handle = self.access.store.put(Session(IDENTITY, TOKEN), 600)
        self.client = await self.browser(self.handle)

    async def browser(self, handle=None, site=SITE):
        client = await self.enterAsyncContext(httpx.AsyncClient(
            base_url=site, transport=self.transport, follow_redirects=False,
        ))
        if handle is not None:
            # Use the actual host and /api path so that the expiry header has to match.
            client.cookies.set("ll_session", handle, domain="localhost.local", path="/api")
        return client

    def safe(self, response, status):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")
        for secret in (self.handle, IDENTITY, TOKEN, "private-example", "mock-key"):
            self.assertNotIn(secret, response.text + str(response.headers))

    def completed(self, response):
        self.safe(response, 204)
        self.assertEqual(response.content, b"")
        reset = response.headers["set-cookie"].lower()
        for part in ("ll_session=", "max-age=0", "path=/api", "httponly", "samesite=lax"):
            self.assertIn(part, reset)

    async def test_old_session_cannot_open_session_or_private_report(self):
        previous = await self.browser(self.handle)
        self.assertEqual((await self.client.get(WHO)).status_code, 200)
        self.assertEqual((await self.client.get(DOC)).status_code, 200)
        self.completed(await self.client.post(OUT, headers=ORIGIN))
        self.assertNotIn("ll_session", self.client.cookies)
        self.get.reset_mock()
        for client in (self.client, previous):
            for path in (WHO, DOC):
                self.safe(await client.get(path), 401)
        self.assertEqual(self.reads, 1)
        self.get.assert_not_called()

    async def test_local_first_then_explicitly_sign_out_only_this_supabase_session(self):
        def provider(url, **kwargs):
            self.assertIsNone(self.access.store.get(self.handle))
            self.assertEqual(url, BASE + "/auth/v1/logout")
            self.assertEqual(kwargs["params"], {"scope": "local"})
            self.assertEqual(kwargs["headers"], {"apikey": "mock-key", "Authorization": "Bearer " + TOKEN})
            self.assertFalse(kwargs["follow_redirects"])
            self.assertLessEqual(kwargs["timeout"], 5)
            return httpx.Response(204)

        self.post.side_effect = provider
        self.completed(await self.client.post(OUT, headers=ORIGIN))
        self.post.assert_called_once()
        self.get.assert_not_called()

    async def test_second_browser_for_same_user_remains_active(self):
        other = self.access.store.put(Session(IDENTITY, "different-session"), 300)
        second = await self.browser(other)
        self.completed(await self.client.post(OUT, headers=ORIGIN))
        self.assertEqual((await second.get(WHO)).status_code, 200)
        self.assertEqual((await second.get(DOC)).status_code, 200)
        self.assertIn("ll_session", second.cookies)
        self.post.assert_called_once()

    async def test_absent_unknown_and_expired_cookies_are_idempotent(self):
        expired = self.access.store.put(Session(IDENTITY, "expired"), -1)
        for handle in (None, "unknown", expired):
            client = await self.browser(handle)
            self.completed(await client.post(OUT, headers=ORIGIN))
            self.assertNotIn("ll_session", client.cookies)
        self.assertIsNotNone(self.access.store.get(self.handle))
        self.post.assert_not_called()

    async def test_parallel_logouts_only_notify_provider_once(self):
        second = await self.browser(self.handle)
        results = await asyncio.gather(
            self.client.post(OUT, headers=ORIGIN), second.post(OUT, headers=ORIGIN),
        )
        for result in results:
            self.completed(result)
        self.completed(await self.client.post(OUT, headers=ORIGIN))
        self.post.assert_called_once()

    async def test_only_the_cookie_can_select_the_session(self):
        other = self.access.store.put(Session(IDENTITY, "second"), 300)
        self.completed(await self.client.post(
            OUT, headers=ORIGIN, json={"ll_session": other, "scope": "global"},
        ))
        self.assertIsNotNone(self.access.store.get(other))
        self.assertIsNone(self.access.store.get(self.handle))
        self.assertEqual(self.post.call_args.kwargs["params"]["scope"], "local")

    async def test_foreign_and_missing_origins_cannot_log_someone_out(self):
        for headers in ({}, {"Origin": "https://other.invalid"},
                        {**ORIGIN, "Sec-Fetch-Site": "cross-site"},
                        [("Origin", SITE), ("Origin", SITE)]):
            result = await self.client.post(OUT, headers=headers)
            self.safe(result, 403)
            self.assertNotIn("set-cookie", result.headers)
        self.assertIsNotNone(self.access.store.get(self.handle))
        self.post.assert_not_called()

    async def test_get_is_not_a_logout_action(self):
        self.assertEqual((await self.client.get(OUT)).status_code, 405)
        self.assertIsNotNone(self.access.store.get(self.handle))
        self.post.assert_not_called()

    async def test_https_deletion_has_the_same_secure_cookie_attributes(self):
        with patch("session_access.SITE", "https://lostlink.example.org"):
            response = await self.client.post(OUT, headers={"Origin": "https://lostlink.example.org"})
        self.completed(response)
        self.assertIn("secure", response.headers["set-cookie"].lower())

    async def test_temporary_provider_outage_retries_without_restoring_access(self):
        self.post.side_effect = [httpx.Response(503), httpx.Response(204)]
        self.completed(await self.client.post(OUT, headers=ORIGIN))
        self.assertEqual(self.post.call_count, 2)
        self.pause.assert_called_once()
        old = await self.browser(self.handle)
        self.safe(await old.get(DOC), 401)

    async def test_provider_timeout_still_blocks_cookie_and_bounds_retries(self):
        self.post.side_effect = httpx.ReadTimeout("example timeout")
        self.completed(await self.client.post(OUT, headers=ORIGIN))
        self.assertEqual(self.post.call_count, 2)
        old = await self.browser(self.handle)
        self.safe(await old.get(WHO), 401)

    async def test_throttled_provider_is_not_immediately_retried(self):
        self.post.return_value = httpx.Response(429, json={"msg": TOKEN})
        self.completed(await self.client.post(OUT, headers=ORIGIN))
        self.post.assert_called_once()
        self.assertIsNone(self.access.store.get(self.handle))

    async def test_non_https_provider_never_receives_a_token(self):
        self.access.supabase_url = "http://invalid.example"
        self.completed(await self.client.post(OUT, headers=ORIGIN))
        self.post.assert_not_called()

    async def test_local_failure_keeps_handle_for_manual_retry(self):
        with patch.object(self.access, "revoke", side_effect=OSError("private-example")):
            response = await self.client.post(OUT, headers=ORIGIN)
        self.safe(response, 503)
        self.assertNotIn("set-cookie", response.headers)
        self.assertEqual(self.client.cookies["ll_session"], self.handle)
        self.post.assert_not_called()
        self.completed(await self.client.post(OUT, headers=ORIGIN))

    async def test_unconfirmed_local_removal_cannot_report_success(self):
        with patch.object(self.access, "revoke", return_value=None):
            response = await self.client.post(OUT, headers=ORIGIN)
        self.safe(response, 503)
        self.assertNotIn("set-cookie", response.headers)
        self.post.assert_not_called()

    async def test_logout_during_an_inflight_check_denies_private_data(self):
        started, release = threading.Event(), threading.Event()

        def slow_user(*args, **kwargs):
            started.set()
            release.wait(3)
            return self.user

        self.get.side_effect = slow_user
        old = await self.browser(self.handle)
        reading = asyncio.create_task(old.get(DOC))
        try:
            self.assertTrue(await asyncio.to_thread(started.wait, 2))
            self.completed(await self.client.post(OUT, headers=ORIGIN))
        finally:
            release.set()
        self.safe(await reading, 401)
        self.assertEqual(self.reads, 0)

    async def test_swagger_describes_logout_without_a_response_body(self):
        paths = (await self.client.get("/openapi.json")).json()["paths"]
        self.assertEqual(set(paths[OUT]), {"post"})
        route = paths[OUT]["post"]
        self.assertEqual(route["tags"], ["US02"])
        self.assertNotIn("requestBody", route)
        self.assertEqual(set(route["responses"]), {"204", "403", "503"})
        self.assertNotIn("content", route["responses"]["204"])
