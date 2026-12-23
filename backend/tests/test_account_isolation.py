"""US02 / B5. Offline regression checks. Only this test app has a stand-in for E4."""
import asyncio
from contextlib import AsyncExitStack, ExitStack, redirect_stderr, redirect_stdout
import io
import logging
import unittest
from unittest.mock import patch

import httpx
from fastapi import FastAPI, HTTPException, Request

if __name__ == "__main__":
    # Running the offline demo directly puts only tests/ on the Python path.
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_isolation as check
from logout import create_logout_router
from registration import create_registration_router
from session_access import SessionAccess, current_user_id

A = ("b5-first@example.org", "fixture-password-first")
B = ("b5-second@example.org", "fixture-password-second")
IDS = {A[0]: "00000000-0000-4000-8000-000000000001", B[0]: "00000000-0000-4000-8000-000000000002"}
DOC_A = ("demo-a", "private-example-alpha")
DOC_B = ("demo-b", "private-example-bravo")
PROVIDER = "https://b5.invalid"


def provider_user(email):
    return {"id": IDS[email], "email": email, "email_confirmed_at": "2026-12-22T00:00:00Z"}


def provider_post(url, **kwargs):
    if url == PROVIDER + "/auth/v1/logout":
        assert kwargs["params"] == {"scope": "local"}
        return httpx.Response(204)
    assert url == PROVIDER + "/auth/v1/token"
    body = kwargs["json"]
    email = body["email"]
    if (email, body["password"]) not in (A, B):
        return httpx.Response(400, json={"error_code": "invalid_credentials"})
    return httpx.Response(200, json={
        "user": provider_user(email), "expires_in": 900,
        "access_token": "offline-token-" + email,
    })


def provider_get(url, **kwargs):
    assert url == PROVIDER + "/auth/v1/user"
    email = kwargs["headers"]["Authorization"].removeprefix("Bearer offline-token-")
    return httpx.Response(200, json=provider_user(email))


def fixture(with_reports=True):
    """Use the real B1/B2/B4 code with two private in-memory examples."""
    access = SessionAccess(PROVIDER, "offline-test-key")
    app = FastAPI()
    app.include_router(create_registration_router(access))
    app.include_router(create_logout_router(access))
    reads = []
    if with_reports:
        records = {(IDS[A[0]], DOC_A[0]): DOC_A[1], (IDS[B[0]], DOC_B[0]): DOC_B[1]}
        router = access.private_router(prefix="/api/reports")

        @router.get("/{report_id}")
        def read_example(report_id: str, request: Request):
            owner = current_user_id(request)
            reads.append((owner, report_id))
            text = records.get((owner, report_id))
            if text is None:
                raise HTTPException(404)
            return {"id": report_id, "description": text}

        app.include_router(router)
    return app, reads


def offline(stack):
    stack.enter_context(patch("httpx.Client.send", side_effect=AssertionError("No network")))
    post = stack.enter_context(patch("httpx.post", side_effect=provider_post))
    get = stack.enter_context(patch("httpx.get", side_effect=provider_get))
    return post, get


def client(app):
    return httpx.AsyncClient(
        base_url=check.BASE, transport=httpx.ASGITransport(app=app),
        headers={"Origin": "http://localhost:5173"}, follow_redirects=False, trust_env=False,
    )


class AccountIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app, self.reads = fixture()
        self.post, self.get = offline(self.enterContext(ExitStack()))
        self.a, self.b, self.old = [await self.browser(self.app) for _ in range(3)]
        self.output = io.StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(redirect_stderr(self.output))

    async def browser(self, app):
        return await self.enterAsyncContext(client(app))

    def assert_clean(self, text):
        for value in (*A, *B, *IDS.values(), DOC_A[1], DOC_B[1], "offline-token-", "offline-test-key",
                      "ll_session=", "Bearer "):
            self.assertNotIn(value, text)

    async def scenario(self, report=DOC_A):
        await check.run(self.a, self.b, self.old, A, B, report)
        for client in (self.a, self.b):
            self.assertNotIn(check.COOKIE, client.cookies)

    async def test_three_reads_use_the_same_report_and_stop_before_storage_after_logout(self):
        await self.scenario()
        # Two reads reached storage. The third was refused by B2 before the handler.
        self.assertEqual(self.reads, [(IDS[A[0]], DOC_A[0]), (IDS[B[0]], DOC_A[0])])
        lines = self.output.getvalue()
        self.assertIn("1. A proprietaire -> 200", lines)
        self.assertIn("2. B sur le meme signalement -> 404", lines)
        self.assertIn("3. Ancienne session A sur le meme signalement -> 401", lines)
        self.assertIn("Session B apres la sortie de A -> 200", lines)
        self.assert_clean(lines)
        for reference in (DOC_A[0], DOC_B[0]):
            self.assertNotIn(reference, lines)

    async def test_private_data_and_credentials_absent_from_captured_logs(self):
        with self.assertLogs(level=logging.INFO) as captured:
            logging.getLogger("b5").info("Starting offline check")
            await self.scenario()
        logs = "\n".join(captured.output)
        self.assert_clean(logs + self.output.getvalue())
        self.assertNotIn(self.old.cookies[check.COOKIE], logs)

    async def test_read_isolation_works_with_the_other_account_as_owner(self):
        await check.run(self.b, self.a, self.old, B, A, DOC_B)
        self.assertEqual(self.reads, [(IDS[B[0]], DOC_B[0]), (IDS[A[0]], DOC_B[0])])

    async def test_missing_and_other_accounts_report_have_same_error(self):
        await check.sign_in(self.b, B, "B")
        foreign = await self.b.get(check.REPORTS + DOC_A[0])
        missing = await self.b.get(check.REPORTS + "missing")
        self.assertEqual((foreign.status_code, foreign.content), (missing.status_code, missing.content))
        self.assertEqual(foreign.status_code, 404)
        self.assert_clean(foreign.text + str(foreign.headers))

    async def test_sessions_only_does_not_call_the_report_endpoint(self):
        await self.scenario(None)
        self.assertEqual(self.reads, [])
        self.assertIn("Ancienne session A -> 401", self.output.getvalue())
        self.assertIn("Session B apres la sortie de A -> 200", self.output.getvalue())

    async def test_missing_e4_is_detected_without_login(self):
        empty, _ = fixture(with_reports=False)
        self.assertFalse(await check.available(await self.browser(empty)))
        self.assertTrue(await check.available(self.a))
        self.post.assert_not_called()
        self.get.assert_not_called()

    async def test_same_account_twice_cannot_validate_isolation(self):
        with self.assertRaises(check.CheckFailed):
            await check.run(self.a, self.b, self.old, A, A, DOC_A)
        self.post.assert_not_called()

    async def test_unknown_owner_record_is_not_misread_as_a_valid_denial(self):
        with self.assertRaises(check.CheckFailed):
            await self.scenario(("missing", DOC_A[1]))
        self.assertEqual(self.reads, [(IDS[A[0]], "missing")])
        self.assertNotIn(check.COOKIE, self.a.cookies)
        self.assertNotIn(check.COOKIE, self.b.cookies)

    async def test_unrelated_successful_payload_cannot_validate_ownership(self):
        with self.assertRaises(check.CheckFailed):
            await self.scenario((DOC_A[0], "not-the-expected-description"))
        self.assertEqual(len(self.reads), 1)

    async def test_failed_second_login_cleans_up_first_session_without_disclosure(self):
        with self.assertRaises(check.CheckFailed):
            await check.run(self.a, self.b, self.old, A, (B[0], "wrong-example"), DOC_A)
        self.assertNotIn(check.COOKIE, self.a.cookies)
        self.assertNotIn("wrong-example", self.output.getvalue())
        self.assert_clean(self.output.getvalue())
        self.assertFalse(self.reads)

    async def test_denial_with_a_private_field_fails_even_with_the_expected_status(self):
        for status, code in [(401, "not_authenticated"), (404, "request_failed")]:
            reply = httpx.Response(status, json={"code": code, "description": DOC_A[1]})
            with self.assertRaises(check.CheckFailed):
                check.denied(reply, status)

    async def test_missing_cookie_is_not_evidence_of_revocation(self):
        reply = await self.old.get(check.REPORTS + DOC_A[0])
        self.assertEqual(reply.status_code, 401)
        with self.assertRaises(check.CheckFailed):
            check.same_cookie(reply, "never-sent")
        self.assertFalse(self.reads)


async def demo():
    print("B5 SIMULATION - comptes, service Supabase et signalement fictifs")
    app, _ = fixture()
    async with AsyncExitStack() as stack:
        offline(stack)
        browsers = [await stack.enter_async_context(client(app)) for _ in range(3)]
        await check.run(*browsers, A, B, DOC_A)
    print("B5 SIMULATION OK - E4 reste a tester sur un signalement reel de test.")


if __name__ == "__main__":
    asyncio.run(demo())
