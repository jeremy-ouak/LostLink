"""Offline checks. No real Supabase request, email, password or project key is used."""

import os
import unittest
from base64 import urlsafe_b64encode
from hashlib import sha256
from unittest.mock import patch

import httpx

from auth_state import TemporaryStore

PROJECT = "https://lostlink.example.org"
KEY = "test-only"
with patch.dict(os.environ, SUPABASE_URL=PROJECT, SUPABASE_PUBLISHABLE_KEY=KEY):
    from main import app

REGISTER = "/api/auth/register"
SESSION = "/api/auth/session"
CALLBACK = "/api/auth/callback"
USER_ID = "00000000-0000-4000-8000-000000000001"
EMAIL = "student@example.org"
FORM = {"email": EMAIL, "password": " example "}
CONFIRMED = {
    "id": USER_ID,
    "email": EMAIL,
    "email_confirmed_at": "2026-12-01T10:00:00Z",
}
EXCHANGE = {
    "user": CONFIRMED,
    "expires_in": 1800,
    "access_token": "test-access-token",
    "refresh_token": "test-refresh-token",
}


class RegistrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost:5173",
            headers={"Origin": "http://localhost:5173"},
        )
        self.addAsyncCleanup(self.client.aclose)
        self.post = self.enterContext(patch("registration.httpx.post"))
        self.get = self.enterContext(patch("main.httpx.get"))
        self.get.return_value = httpx.Response(200, json=CONFIRMED)
        self.post.return_value = httpx.Response(
            200, json={"id": USER_ID, "email": EMAIL}
        )

    async def test_signup_uses_only_the_allowed_fields(self):
        data = {**FORM, "email": " Student@EXAMPLE.org  ", "display_name": " נועה  "}
        result = await self.client.post(
            REGISTER, json=data, headers={"Origin": "http://localhost:5173"}
        )
        self.assertEqual(result.status_code, 202)
        self.assertEqual(result.json()["status"], "check_email_or_sign_in")
        self.assertIs(result.json()["authenticated"], False)
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertNotIn(EMAIL, result.text)
        self.assertNotIn(USER_ID, result.text)
        self.assertNotIn(FORM["password"], result.text)
        self.assertNotIn("ll_session", result.cookies)
        self.assertIn("ll_signup", result.cookies)
        self.assertIn("HttpOnly", result.headers["set-cookie"])
        self.assertIn("SameSite=lax", result.headers["set-cookie"])
        self.assertIn("Path=/api", result.headers["set-cookie"])
        self.post.assert_called_once()
        args, options = self.post.call_args
        self.assertEqual(args, (PROJECT + "/auth/v1/signup",))
        self.assertEqual(options["headers"], {"apikey": KEY})
        self.assertFalse(options["follow_redirects"])
        self.assertEqual(
            options["params"], {"redirect_to": "http://localhost:5173" + CALLBACK}
        )
        body = options["json"]
        self.assertEqual(body["email"], EMAIL)
        self.assertEqual(body["password"], FORM["password"])
        self.assertEqual(body["data"], {"display_name": "נועה"})
        self.assertNotIn("code_verifier", body)
        self.assertEqual(body["code_challenge_method"], "s256")
        self.assertRegex(body["code_challenge"], r"^[A-Za-z0-9_-]{43}$")
        self.assertEqual((await self.client.get(SESSION)).status_code, 401)

    async def test_password_boundary_and_empty_name(self):
        result = await self.client.post(
            REGISTER,
            json={**FORM, "password": "12345678", "display_name": "   "},
            headers={"origin": "http://localhost:8000"},
        )
        self.assertEqual(result.status_code, 202)
        self.assertNotIn("data", self.post.call_args.kwargs["json"])

    async def test_invalid_fields_never_reach_supabase(self):
        for data, expected in [
            ({}, {"email", "password"}),
            ({"email": "bad", "password": "secret!"}, {"email", "password"}),
            ({"email": EMAIL}, {"password"}),
            ({"password": "inside-only"}, {"email"}),
            ({**FORM, "password": 12345678}, {"password"}),
            ({**FORM, "display_name": {}}, {"display_name"}),
            ({**FORM, "email": "Name <student@example.org>"}, {"email"}),
            ({**FORM, "email": "   "}, {"email"}),
        ]:
            with self.subTest(fields=expected):
                result = await self.client.post(REGISTER, json=data)
                self.assertEqual(result.status_code, 422)
                self.assertEqual(result.json()["code"], "invalid_fields")
                self.assertEqual(set(result.json()["fields"]), expected)
                for message in result.json()["fields"].values():
                    self.assertRegex(message, "[א-ת]")
                self.assertNotIn("secret!", result.text)
                self.assertNotIn("inside-only", result.text)
                self.assertNotIn("input", result.text)
        self.post.assert_not_called()

    async def test_malformed_or_injected_fields_are_rejected(self):
        for extra in ("owner_id", "role", "redirect_to"):
            response = await self.client.post(
                REGISTER, json={**FORM, extra: "private-marker"}
            )
            self.assertEqual(response.status_code, 422)
            self.assertNotIn("private-marker", response.text)
        for media, body in (
            ("application/json", b'{"password":"private-marker"'),
            ("text/plain", b'{"password":"private-marker"}'),
            ("application/json", b"\xff\xfe\xf7"),
        ):
            response = await self.client.post(
                REGISTER,
                content=body,
                headers={"Content-Type": media},
            )
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertNotIn("private-marker", response.text)
        self.post.assert_not_called()

    async def test_cross_site_request_is_rejected(self):
        for headers in (
            {"origin": "https://untrusted.example.org"},
            {"origin": "null"},
            {"sec-fetch-site": "cross-site"},
        ):
            response = await self.client.post(REGISTER, json=FORM, headers=headers)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["code"], "forbidden")
        self.post.assert_not_called()

    async def test_repeat_signup_uses_the_same_public_response_and_only_signup(self):
        first = await self.client.post(REGISTER, json=FORM)
        challenge = self.post.call_args.kwargs["json"]["code_challenge"]
        for status, body in [
            (422, {"error_code": "user_already_exists"}),
            (409, {"code": "email_exists"}),
            (400, {"msg": "User already registered"}),
            (200, {"id": USER_ID, "identities": []}),
        ]:
            self.post.return_value = httpx.Response(status, json=body)
            result = await self.client.post(
                REGISTER, json={**FORM, "password": "different-test-password"}
            )
            self.assertEqual(result.status_code, 202)
            self.assertEqual(result.json(), first.json())
            self.assertNotIn("ll_session", result.cookies)
            self.assertEqual(
                self.post.call_args.kwargs["json"]["code_challenge"], challenge
            )
        self.assertEqual(self.post.call_count, 5)
        self.assertTrue(
            all(
                c.args == (PROJECT + "/auth/v1/signup",)
                for c in self.post.call_args_list
            )
        )
        self.get.assert_not_called()

    async def test_provider_field_errors_and_throttling(self):
        for code, name in (
            ("weak_password", "password"),
            ("email_address_invalid", "email"),
        ):
            self.post.return_value = httpx.Response(
                422, json={"error_code": code, "msg": "internal info"}
            )
            result = await self.client.post(REGISTER, json=FORM)
            self.assertEqual(result.status_code, 422)
            self.assertEqual(set(result.json()["fields"]), {name})
            self.assertNotIn("internal info", result.text)
        for raw in (
            httpx.Response(429, text="Slow down"),
            httpx.Response(400, json={"error_code": "over_email_send_rate_limit"}),
        ):
            self.post.return_value = raw
            result = await self.client.post(REGISTER, json=FORM)
            self.assertEqual(result.status_code, 429)
            self.assertEqual(result.json()["code"], "too_many_requests")
            self.assertNotIn("ll_signup", result.cookies)

    async def test_bad_upstream_responses_fail_closed(self):
        self.post.side_effect = [
            httpx.ConnectTimeout("internal info"),
            httpx.Response(200, text="<html>internal info</html>"),
            httpx.Response(200, json=[]),
            httpx.Response(503, json={"msg": "internal info"}),
            httpx.Response(200, json={"id": "not-a-uuid"}),
            httpx.Response(200, json={"id": USER_ID, **EXCHANGE}),
            httpx.Response(400, json={"error_code": "email_address_not_authorized"}),
        ]
        for _ in range(7):
            result = await self.client.post(REGISTER, json=FORM)
            self.assertEqual(result.status_code, 503)
            self.assertEqual(result.json()["code"], "temporarily_unavailable")
            self.assertNotIn("internal info", result.text)
            self.assertNotIn("test-access-token", result.text)
            self.assertNotIn("ll_session", result.cookies)
            self.assertNotIn("ll_signup", result.cookies)

    async def test_confirmation_exchanges_pkce_once_and_only_returns_user_id(self):
        await self.client.post(REGISTER, json=FORM)
        challenge = self.post.call_args.kwargs["json"]["code_challenge"]
        cookie = self.client.cookies["ll_signup"]
        self.post.return_value = httpx.Response(200, json=EXCHANGE)
        response = await self.client.get(
            CALLBACK,
            params={"code": "test-code", "next": "https://untrusted.example.org"},
        )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/")
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")
        self.assertIn("ll_session", self.client.cookies)
        self.assertNotIn("ll_signup", self.client.cookies)
        self.assertIn("Max-Age=1800", response.headers["set-cookie"])
        args, options = self.post.call_args
        self.assertEqual(args, (PROJECT + "/auth/v1/token",))
        self.assertEqual(options["params"], {"grant_type": "pkce"})
        self.assertEqual(options["json"]["auth_code"], "test-code")
        verifier = options["json"]["code_verifier"]
        self.assertNotEqual(cookie, verifier)
        digest = (
            urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        )
        self.assertEqual(challenge, digest)
        current = await self.client.get(SESSION)
        self.assertEqual(current.status_code, 200)
        self.assertEqual(
            current.json(), {"authenticated": True, "user": {"id": USER_ID}}
        )
        self.assertEqual(current.headers["cache-control"], "no-store")
        for secret in (
            "test-access-token",
            "test-refresh-token",
            "test-code",
            verifier,
        ):
            self.assertNotIn(secret, str(response.headers) + current.text)
        self.client.cookies.clear()
        self.client.cookies.set("ll_signup", cookie)
        replay = await self.client.get(CALLBACK, params={"code": "test-code"})
        self.assertEqual(replay.status_code, 303)
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual((await self.client.get(SESSION)).status_code, 401)

    async def test_missing_cookie_or_code_never_creates_a_session(self):
        self.assertEqual(
            (await self.client.get(CALLBACK + "?code=unknown")).status_code, 303
        )
        self.post.assert_not_called()
        await self.client.post(REGISTER, json=FORM)
        self.assertEqual((await self.client.get(CALLBACK)).status_code, 303)
        self.post.assert_called_once()
        self.assertEqual((await self.client.get(SESSION)).status_code, 401)

    async def test_invalid_confirmation_or_different_account(self):
        await self.client.post(REGISTER, json=FORM)
        for status, body, expected in [
            (400, {"error": "expired"}, 303),
            (
                200,
                {**EXCHANGE, "user": {**CONFIRMED, "email": "someone@example.org"}},
                303,
            ),
            (200, {**EXCHANGE, "user": {**CONFIRMED, "email_confirmed_at": None}}, 303),
            (200, {**EXCHANGE, "expires_in": 0}, 503),
            (200, {**EXCHANGE, "access_token": ""}, 503),
            (500, {}, 503),
        ]:
            self.post.return_value = httpx.Response(status, json=body)
            result = await self.client.get(CALLBACK + "?code=test")
            self.assertEqual(result.status_code, expected)
            self.assertNotIn("ll_session", result.cookies)
            self.assertEqual((await self.client.get(SESSION)).status_code, 401)

    async def test_session_expires_on_server_even_if_browser_resends_cookie(self):
        await self.client.post(REGISTER, json=FORM)
        self.post.return_value = httpx.Response(
            200, json={**EXCHANGE, "expires_in": 9999}
        )
        with patch("auth_state.monotonic", return_value=100):
            result = await self.client.get(CALLBACK + "?code=test")
            self.assertIn("Max-Age=3600", result.headers["set-cookie"])
        with patch("auth_state.monotonic", return_value=3701):
            self.assertEqual((await self.client.get(SESSION)).status_code, 401)

    async def test_original_get_routes_are_unchanged(self):
        for path, table, columns in [
            ("/api/categories", "item_categories", "code,label_he"),
            ("/api/report-types", "report_types", "code,label_he,description_he"),
        ]:
            rows = [{"code": "sample", "label_he": "דוגמה"}]
            self.get.return_value = httpx.Response(
                200, json=rows, request=httpx.Request("GET", PROJECT)
            )
            result = await self.client.get(path)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json(), rows)
            self.get.assert_called_with(
                PROJECT + "/rest/v1/" + table,
                headers={"apikey": KEY},
                params={"select": columns, "order": "code.asc"},
                timeout=10,
            )

    async def test_swagger_documents_the_existing_and_new_routes(self):
        api = (await self.client.get("/openapi.json")).json()
        paths = api["paths"]
        self.assertTrue(
            {"/api/categories", "/api/report-types", REGISTER, SESSION, CALLBACK}
            <= set(paths)
        )
        self.assertEqual(
            set(paths[REGISTER]["post"]["responses"]),
            {"202", "403", "422", "429", "503"},
        )
        password = api["components"]["schemas"]["Register"]["properties"]["password"]
        self.assertTrue(password["writeOnly"])
        self.assertEqual(password["minLength"], 8)

    def test_full_store_does_not_evict_active_requests(self):
        store = TemporaryStore[str](limit=1)
        with patch("auth_state.monotonic", return_value=1):
            key = store.put("first", 2)
            self.assertIsNone(store.put("second", 2))
            self.assertEqual(store.get(key), "first")
        with patch("auth_state.monotonic", return_value=3):
            self.assertIsNotNone(store.put("third", 2))
            self.assertIsNone(store.get(key))
