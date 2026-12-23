"""US01 / A5. Exercise registration across requests and independent browser sessions.

Use the real FastAPI registration routes with an isolated store for each test.
Only the provider is simulated. Actual email delivery and the contents of the
hosted database must be checked separately with a permitted test account.
"""

import unittest
from unittest.mock import patch

import httpx
from fastapi import FastAPI

from registration import create_registration_router
from session_access import SessionAccess

SITE = "http://localhost:5173"
PROVIDER = "https://auth.example.invalid"
REGISTER = "/api/auth/register"
SESSION = "/api/auth/session"
RETURN = "/api/auth/callback?code=example-confirmation"
IDENTITY = "00000000-0000-4000-8000-000000000005"
FORM = {
    "email": "student@example.org",
    "password": "example-only",
    "display_name": "נועה",
}


def accepted():
    return httpx.Response(200, json={"id": IDENTITY, "email": FORM["email"]})


def confirmed():
    return httpx.Response(200, json={
        "user": {
            "id": IDENTITY,
            "email": FORM["email"],
            "email_confirmed_at": "2026-12-21T00:00:00Z",
        },
        "expires_in": 1800,
        "access_token": "simulated-provider-response",
    })


class RegistrationFlowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = FastAPI()
        app.include_router(create_registration_router(SessionAccess(PROVIDER, "offline")))
        # Fail if a new synchronous HTTP operation bypasses the simulated POST.
        self.external = self.enterContext(patch(
            "httpx.Client.send", side_effect=AssertionError("Unexpected provider request")
        ))
        self.post = self.enterContext(patch("registration.httpx.post"))
        self.enterContext(patch(
            "session_access.httpx.get", return_value=httpx.Response(200, json=confirmed().json()["user"])
        ))

        async def new_browser():
            return await self.enterAsyncContext(httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=SITE,
                headers={"Origin": SITE}, follow_redirects=False,
            ))

        self.first = await new_browser()
        self.second = await new_browser()

    async def asyncTearDown(self):
        self.external.assert_not_called()

    async def assert_guest(self, browser):
        result = await browser.get(SESSION)
        self.assertEqual(result.status_code, 401)
        self.assertNotIn("ll_session", browser.cookies)

    async def assert_member(self, browser):
        result = await browser.get(SESSION)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), {"authenticated": True, "user": {"id": IDENTITY}})

    async def start(self):
        result = await self.first.post(REGISTER, json=FORM)
        self.assertEqual(result.status_code, 202)
        self.assertIs(result.json()["authenticated"], False)
        await self.assert_guest(self.first)
        return result.json()

    async def confirm(self):
        response = await self.first.get(RETURN)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/")
        await self.assert_member(self.first)

    def assert_actions(self, *names):
        self.assertEqual(
            [call.args[0] for call in self.post.call_args_list],
            [f"{PROVIDER}/auth/v1/{name}" for name in names],
        )

    async def test_correct_invalid_fields_in_same_browser_before_first_signup(self):
        self.post.return_value = accepted()
        for payload, field in [
            ({"password": FORM["password"]}, "email"),
            ({**FORM, "email": "student..name@example.org"}, "email"),
            ({**FORM, "password": "1234567"}, "password"),
        ]:
            with self.subTest(field=field, email_missing="email" not in payload):
                response = await self.first.post(REGISTER, json=payload)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(set(response.json()["fields"]), {field})
                self.assertRegex(response.json()["fields"][field], "[א-ת]")
                self.assertNotIn("ll_signup", self.first.cookies)
                await self.assert_guest(self.first)
        self.post.assert_not_called()
        await self.start()
        self.assert_actions("signup")

    async def test_rate_limit_then_manual_retry_confirmation_and_refresh(self):
        self.post.side_effect = [httpx.Response(429), accepted(), confirmed()]
        limited = await self.first.post(REGISTER, json=FORM)
        self.assertEqual(limited.status_code, 429)
        self.assertEqual(limited.json()["code"], "too_many_requests")
        self.assertNotIn("ll_signup", self.first.cookies)
        await self.assert_guest(self.first)
        self.assert_actions("signup")
        await self.start()
        await self.confirm()
        await self.assert_member(self.first)
        self.assert_actions("signup", "signup", "token")

    async def test_failed_second_request_preserves_pending_confirmation(self):
        self.post.side_effect = [accepted(), httpx.Response(429), confirmed()]
        await self.start()
        pending = self.first.cookies["ll_signup"]
        other = {**FORM, "email": "second@example.org"}
        result = await self.first.post(REGISTER, json=other)
        self.assertEqual(result.status_code, 429)
        self.assertEqual(self.first.cookies["ll_signup"], pending)
        await self.assert_guest(self.first)
        await self.confirm()
        self.assert_actions("signup", "signup", "token")

    async def test_repeat_signup_from_other_browser_keeps_first_session_intact(self):
        self.post.side_effect = [
            accepted(), confirmed(),
            httpx.Response(422, json={"error_code": "user_already_exists"}),
        ]
        original = await self.start()
        await self.confirm()
        session = self.first.cookies["ll_session"]
        repeat = await self.second.post(REGISTER, json={
            "email": " Student@EXAMPLE.org ", "password": "second-example",
            "display_name": "שם אחר",
        })
        self.assertEqual(repeat.status_code, 202)
        self.assertEqual(repeat.json(), original)
        self.assertEqual(self.post.call_args.kwargs["json"]["email"], FORM["email"])
        await self.assert_guest(self.second)
        await self.assert_member(self.first)
        self.assertEqual(self.first.cookies["ll_session"], session)
        # LostLink must issue no separate profile edit, password reset or data write.
        self.assert_actions("signup", "token", "signup")

    async def test_confirmation_in_other_browser_and_reopening_used_link(self):
        self.post.side_effect = [accepted(), confirmed()]
        await self.start()
        wrong_browser = await self.second.get(RETURN)
        self.assertEqual(wrong_browser.status_code, 303)
        await self.assert_guest(self.second)
        self.assert_actions("signup")
        await self.confirm()
        original_session = self.first.cookies["ll_session"]
        # The original session may stay active. Neither browser gets a new one.
        for browser in (self.first, self.second):
            again = await browser.get(RETURN)
            self.assertEqual(again.status_code, 303)
            self.assertNotIn("ll_session", again.cookies)
        self.assertEqual(self.first.cookies["ll_session"], original_session)
        await self.assert_member(self.first)
        await self.assert_guest(self.second)
        self.assert_actions("signup", "token")
