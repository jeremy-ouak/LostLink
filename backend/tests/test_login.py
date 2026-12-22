"""US02 / B1. Real FastAPI routes, in-memory cookies and a simulated Auth provider."""

import unittest
from unittest.mock import patch

import httpx
from fastapi import FastAPI

from login import Credentials
from registration import create_registration_router
from session_access import SessionAccess

BASE = "http://localhost:5173"
PROVIDER = "https://provider.example.invalid"
LOGIN = "/api/auth/login"
SESSION = "/api/auth/session"
EMAIL = "person@example.org"
PASSWORD = " demo-שלום-pass "
FORM = {"email": EMAIL, "password": PASSWORD}
USER = {
    "id": "00000000-0000-4000-8000-000000000021",
    "email": EMAIL,
    "email_confirmed_at": "2026-12-21T02:00:00+00:00",
    "user_metadata": {"display_name": "private-name"},
}
TOKEN = {
    "user": USER,
    "access_token": "mock-access-secret",
    "refresh_token": "mock-refresh-secret",
    "expires_in": 900,
}
PROFILE = {"authenticated": True, "user": {"id": USER["id"]}}
REFUSAL = {
    "code": "invalid_credentials",
    "message": "לא ניתן להתחבר עם הפרטים שהוזנו.",
}


class LoginTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = FastAPI()
        self.app.include_router(create_registration_router(SessionAccess(PROVIDER, "offline-key")))
        self.enterContext(patch(
            "httpx.Client.send", side_effect=AssertionError("Unexpected network call")
        ))
        self.post = self.enterContext(patch("registration.httpx.post"))
        self.enterContext(patch(
            "session_access.httpx.get", return_value=httpx.Response(200, json=USER)
        ))
        self.post.return_value = httpx.Response(200, json=TOKEN)
        self.client = await self.browser()

    async def browser(self, app=None):
        return await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app or self.app),
            base_url=BASE, headers={"Origin": BASE}, follow_redirects=False,
        ))

    async def failed(self, status, **request):
        reply = await self.client.post(LOGIN, **(request or {"json": FORM}))
        self.assertEqual(reply.status_code, status)
        self.assertEqual(reply.headers["cache-control"], "no-store")
        self.assertNotIn("set-cookie", reply.headers)
        self.assertNotIn("ll_session", self.client.cookies)
        self.assertEqual((await self.client.get(SESSION)).status_code, 401)
        return reply

    async def test_login_uses_only_email_and_exact_password_and_returns_minimal_profile(self):
        self.assertEqual((await self.client.get(SESSION)).status_code, 401)
        reply = await self.client.post(LOGIN, json={**FORM, "email": " Person@EXAMPLE.ORG "})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json(), PROFILE)
        self.post.assert_called_once_with(
            PROVIDER + "/auth/v1/token", params={"grant_type": "password"},
            headers={"apikey": "offline-key"}, json=FORM, timeout=10, follow_redirects=False,
        )
        self.assertEqual(reply.headers["cache-control"], "no-store")
        cookie = reply.headers["set-cookie"]
        for part in ("ll_session=", "HttpOnly", "SameSite=lax", "Path=/api", "Max-Age=900"):
            self.assertIn(part, cookie)
        self.assertNotIn(TOKEN["access_token"], cookie)
        self.assertEqual((await self.client.get(SESSION)).json(), PROFILE)
        self.assertEqual((await (await self.browser()).get(SESSION)).status_code, 401)

    async def test_unknown_email_wrong_password_unconfirmed_return_identical_401(self):
        replies = []
        for code, form in [
            ("user_not_found", {**FORM, "email": "missing@example.org"}),
            ("invalid_credentials", {**FORM, "password": "wrong"}),
            ("email_not_confirmed", FORM),
        ]:
            self.post.return_value = httpx.Response(400, json={"error_code": code, "msg": code})
            reply = await self.failed(401, json=form)
            self.assertEqual(reply.json(), REFUSAL)
            replies.append((reply.content, dict(reply.headers)))
        self.assertEqual(replies[0], replies[1])
        self.assertEqual(replies[0], replies[2])
        self.assertEqual(self.post.call_count, 3)

    async def test_provider_error_variants_never_disclose_account_details(self):
        for status, payload in (
            (403, {"code": "user_banned"}),
            (400, {"error": "invalid_grant"}),
            (400, {"error_description": "Invalid login credentials"}),
            (422, {"msg": "Email not confirmed"}),
            (401, {"error_code": "invalid_credentials"}),
        ):
            self.post.return_value = httpx.Response(status, json=payload)
            self.assertEqual((await self.failed(401)).json(), REFUSAL)

    async def test_invalid_fields_and_extra_identity_are_rejected_before_provider(self):
        for data, fields in [
            ({}, {"password", "email"}),
            ({"email": "malformed", "password": ""}, {"password", "email"}),
            ({**FORM, "email": None}, {"email"}),
            ({**FORM, "password": 12345678}, {"password"}),
            ({**FORM, "display_name": "private-marker"}, {"email"}),
            ({**FORM, "owner_id": "private-marker"}, {"email"}),
        ]:
            reply = await self.failed(422, json=data)
            self.assertEqual(reply.json()["code"], "invalid_fields")
            self.assertEqual(set(reply.json()["fields"]), fields)
            self.assertNotIn("private-marker", reply.text)
            self.assertNotIn(PASSWORD, reply.text)
        self.post.assert_not_called()

    async def test_wrong_content_type_or_malformed_body_is_not_echoed(self):
        for media, data in [
            ("text/plain", b"private-marker"),
            ("application/json", b'{"password":"private-marker"'),
            ("application/json", b"\xff\xfe\xff"),
        ]:
            result = await self.failed(422, content=data, headers={"Content-Type": media})
            self.assertNotIn("private-marker", result.text)
        self.post.assert_not_called()

    async def test_cross_site_request_is_refused(self):
        for headers in ({"Origin": "https://untrusted.example.org"}, {"Sec-Fetch-Site": "cross-site"}):
            result = await self.failed(403, json=FORM, headers=headers)
            self.assertEqual(result.json()["code"], "forbidden")
        self.post.assert_not_called()

    async def test_wrong_email_or_missing_confirmation_never_starts_session(self):
        for item in ({"email": "other@example.org"}, {"email_confirmed_at": None}):
            self.post.return_value = httpx.Response(200, json={**TOKEN, "user": {**USER, **item}})
            self.assertEqual((await self.failed(401)).json(), REFUSAL)

    async def test_unusable_token_responses_fail_closed(self):
        for changes in [
            {"user": None}, {"user": {**USER, "id": "bad-id"}},
            {"user": {**USER, "email": None}},
            {"user": {**USER, "email_confirmed_at": True}},
            {"user": {**USER, "email_confirmed_at": "invalid"}},
            {"expires_in": 0}, {"expires_in": True}, {"access_token": " "},
            {"error_code": "invalid_credentials"},
        ]:
            self.post.return_value = httpx.Response(200, json={**TOKEN, **changes})
            await self.failed(503)

    async def test_throttling_distinct_from_outage_without_retries(self):
        self.post.side_effect = [
            httpx.Response(429, text="internal"),
            httpx.Response(400, json={"error_code": "over_request_rate_limit"}),
            httpx.Response(401, json={"message": "Invalid API key"}),
            httpx.Response(200, json=[]), httpx.Response(502, text="internal"),
            httpx.Response(503, json={"error_code": "invalid_credentials"}),
            httpx.ReadTimeout("internal"),
        ]
        for expected in (429, 429, 503, 503, 503, 503, 503):
            reply = await self.failed(expected)
            code = "too_many_requests" if expected == 429 else "temporarily_unavailable"
            self.assertEqual(reply.json()["code"], code)
            self.assertNotIn("internal", reply.text)
        self.assertEqual(self.post.call_count, 7)

    async def test_secrets_are_absent_from_public_payloads_and_application_logs(self):
        self.assertNotIn(PASSWORD, repr(Credentials(**FORM)))
        self.post.side_effect = [
            httpx.Response(200, json=TOKEN),
            httpx.Response(400, json={"error_code": "invalid_credentials", "msg": PASSWORD}),
            httpx.ConnectError("internal-marker"),
        ]
        with self.assertLogs(level="INFO") as logs:
            replies = [await self.client.post(LOGIN, json=FORM) for _ in range(3)]
            replies.append(await self.client.get(SESSION))
        self.assertEqual([r.status_code for r in replies], [200, 401, 503, 200])
        public = "\n".join(logs.output + [r.text for r in replies])
        for secret in (EMAIL, PASSWORD, TOKEN["access_token"], TOKEN["refresh_token"],
                       "internal-marker", "private-name", self.client.cookies["ll_session"]):
            self.assertNotIn(secret, public)

    async def test_new_login_rotates_old_session_and_enforces_server_expiry(self):
        self.post.return_value = httpx.Response(200, json={**TOKEN, "expires_in": 9999})
        with patch("auth_state.monotonic", return_value=100):
            first = await self.client.post(LOGIN, json=FORM)
            original = first.cookies["ll_session"]
            self.assertIn("Max-Age=3600", first.headers["set-cookie"])
            second = await self.client.post(LOGIN, json=FORM)
            self.assertNotEqual(second.cookies["ll_session"], original)
            old = await self.browser()
            old.cookies.set("ll_session", original)
            self.assertEqual((await old.get(SESSION)).status_code, 401)
            self.assertEqual((await self.client.get(SESSION)).json(), PROFILE)
        with patch("auth_state.monotonic", return_value=3700):
            self.assertEqual((await self.client.get(SESSION)).status_code, 401)

    async def test_pending_confirmation_survives_failed_login_and_is_cleared_on_success(self):
        self.post.side_effect = [
            httpx.Response(200, json={"id": USER["id"]}),
            httpx.Response(400, json={"error_code": "invalid_credentials"}),
            httpx.Response(200, json=TOKEN),
        ]
        await self.client.post("/api/auth/register", json=FORM)
        pending = self.client.cookies["ll_signup"]
        await self.failed(401)
        self.assertEqual(self.client.cookies["ll_signup"], pending)
        self.assertEqual((await self.client.post(LOGIN, json=FORM)).json(), PROFILE)
        self.assertNotIn("ll_signup", self.client.cookies)
        stale = await self.browser()
        stale.cookies.set("ll_signup", pending)
        self.assertEqual((await stale.get("/api/auth/callback?code=old")).status_code, 303)
        self.assertEqual((await stale.get(SESSION)).status_code, 401)
        self.assertEqual(self.post.call_count, 3)

    async def test_unconfigured_provider_or_full_session_store(self):
        app = FastAPI()
        app.include_router(create_registration_router(SessionAccess("http://insecure.invalid", "")))
        browser = await self.browser(app)
        self.assertEqual((await browser.post(LOGIN, json=FORM)).status_code, 503)
        self.post.assert_not_called()
        with patch("registration.TemporaryStore.put", return_value=None):
            await self.failed(503)

    async def test_swagger_lists_login_separately_from_registration(self):
        spec = self.app.openapi()
        operation = spec["paths"][LOGIN]["post"]
        self.assertEqual(operation["tags"], ["US02"])
        self.assertEqual(set(operation["responses"]), {"200", "401", "403", "422", "429", "503"})
        fields = spec["components"]["schemas"]["Credentials"]["properties"]
        self.assertEqual(set(fields), {"email", "password"})
        self.assertTrue(fields["password"]["writeOnly"])
