"""No network. B1/B2/B4 + actual report routes, with a stand-in for Supabase."""
from io import BytesIO
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
import json

from fastapi import FastAPI
import httpx
from PIL import Image

import check_isolation as b5
import test_account_isolation as fixtures
from logout import create_logout_router
from registration import create_registration_router
from reports import create_reports_router
from session_access import SessionAccess

REF = "88888888-8888-4888-8888-888888888888"
LOST = dict(report_type="lost", category_code="bags", event_start="2026-12-16T09:00:00+02:00",
            location_kind="unknown", description="Sac-Demo-74")
FOUND = dict(LOST, report_type="found", location_kind="approximate", location_label="Campus")


def photo():
    image = BytesIO()
    Image.new("RGB", (20, 16), "red").save(image, "PNG")
    return ("private-name.png", image.getvalue(), "image/png")


async def save(client, data, attachment=None):
    parts = [("data", (None, json.dumps(data)))]
    if attachment is not None:
        parts.append(("photo", attachment))
    return await client.post("/api/reports", files=parts)


def app_for_test():
    access = SessionAccess(fixtures.PROVIDER, "offline-test-key")
    app = FastAPI()
    app.include_router(create_registration_router(access))
    app.include_router(create_logout_router(access))
    app.include_router(create_reports_router(access))
    return app


class Reports(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = app_for_test()
        self.a, self.b, self.old = [await self.enterAsyncContext(fixtures.client(self.app)) for _ in range(3)]
        self.calls = []
        self.enterContext(patch("httpx.get", side_effect=fixtures.provider_get))
        self.enterContext(patch("httpx.post", side_effect=self.provider))
        self.enterContext(patch("httpx.Client.send", side_effect=AssertionError("Network forbidden")))
        await b5.sign_in(self.a, fixtures.A, "A")

    def provider(self, url, **kw):
        if "/rest/v1/rpc/" not in url:
            return fixtures.provider_post(url, **kw)
        self.assertTrue(url.startswith(fixtures.PROVIDER + "/rest/v1/rpc/"))
        name = url.rsplit("/", 1)[-1]
        data = kw["json"]
        email = kw["headers"]["Authorization"].removeprefix("Bearer offline-token-")
        self.assertIn(email, fixtures.IDS)
        self.calls.append((name, data, email))
        if name.startswith("ll_create"):
            self.row = {k[2:]: v for k, v in data.items() if k != "p_photo_base64"}
            self.row.update(report_id=REF, status="pending_match", match_status="pending",
                            has_photo="p_photo_base64" in data,
                            needs_more_clues=data["p_report_type"] == "found" and not data["p_private_clues"])
            self.owner = email
        elif email != self.owner or data["p_report_id"] != REF:
            return httpx.Response(200, text="null")
        elif name == "ll_add_clues":
            self.row["needs_more_clues"] = False
        else:
            self.assertEqual(name, "ll_report_details")
        # Even if a future provider returns extra fields, they must never reach the UI.
        return httpx.Response(200, json=dict(self.row, photo_id="private", original="private-name.png"))

    async def test_text_photo_both(self):
        for i, (text, file) in enumerate([("Lost", None), (None, photo()), ("Lost", photo())], 1):
            result = await save(self.a, dict(LOST, description=text), file)
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(len(self.calls), i)
            name, payload, email = self.calls[-1]
            self.assertEqual(email, fixtures.A[0])
            self.assertEqual(name, "ll_create_with_photo" if file else "ll_create_report")
            self.assertNotIn("p_owner_id", payload)
            if file:
                self.assertTrue(payload["p_photo_base64"].startswith("/9j/"))
            self.assertEqual(result.json(), dict(report_id=REF, report_type="lost", status="pending_match",
                                                  match_status="pending", needs_more_clues=False))
            self.assertEqual(result.headers["cache-control"], "no-store")

    async def test_invalid_inputs_no_write(self):
        for change in (dict(owner_id="spoof"), dict(photo_id=REF), dict(description="  "),
                       dict(private_clues="private"), dict(location_kind="known"),
                       dict(location_label="unexpected"), dict(event_start="2026-12-16T12:00"),
                       dict(event_end="2026-12-15T10:00:00Z"), dict(category_code=""),
                       dict(status="returned"), dict(report_type="neither")):
            result = await save(self.a, dict(LOST, **change))
            self.assertEqual(result.status_code, 422, (change, result.text))
            self.assertNotIn("spoof", result.text)
        self.assertFalse(self.calls)

    async def test_rejected_upload_even_with_description(self):
        for file, expected in [(("x.png", b"", "image/png"), 422), (("x", b"invalid", "image/png"), 422),
                               (("x", photo()[1], "image/jpeg"), 422),
                               (("x", b"x" * 3200000, "image/jpeg"), 413)]:
            result = await save(self.a, LOST, file)
            self.assertEqual(result.status_code, expected)
        self.assertFalse(self.calls)

    async def test_no_session_and_foreign_origin(self):
        self.assertEqual((await save(self.b, LOST)).status_code, 401)
        self.a.headers["Origin"] = "https://other.invalid"
        self.assertEqual((await save(self.a, LOST)).status_code, 403)
        self.assertFalse(self.calls)

    async def test_timeout_unconfirmed_no_retry(self):
        with patch("httpx.post", side_effect=httpx.ReadTimeout("private")) as post:
            result = await save(self.a, LOST, photo())
            self.assertEqual(result.status_code, 502)
            self.assertEqual(result.json(), {"code": "save_unconfirmed"})
            self.assertEqual(post.call_count, 1)

    async def test_invalid_category_and_database_errors(self):
        for status, body, expected in [(409, {"code": "23503", "detail": "secret"}, 422),
                                       (500, {"message": "secret"}, 502),
                                       (200, {"partial": True}, 502)]:
            with patch("httpx.post", return_value=httpx.Response(status, json=body)):
                result = await save(self.a, LOST)
                self.assertEqual(result.status_code, expected)
                self.assertNotIn("secret", result.text)

    async def test_real_b5_checker_using_actual_report_router(self):
        saved = await save(self.a, LOST)
        self.assertEqual(saved.status_code, 201)
        await b5.sign_out(self.a, "A")
        self.assertTrue(await b5.available(self.a))
        await b5.run(self.a, self.b, self.old, fixtures.A, fixtures.B, (REF, LOST["description"]))
        self.assertEqual([c[2] for c in self.calls], [fixtures.A[0], fixtures.A[0], fixtures.B[0]])

    async def test_found_clues_private_and_missing_reminder(self):
        for text, file, clues in (("bag", None, "green-secret"), ("bag", photo(), None),
                                  (None, photo(), "green-secret")):
            result = await save(self.a, dict(FOUND, description=text, private_clues=clues), file)
            self.assertEqual(result.status_code, 201)
            self.assertEqual(result.json()["needs_more_clues"], clues is None)
            own = await self.a.get("/api/reports/" + REF)
            self.assertEqual(own.status_code, 200)
            self.assertEqual(own.json()["has_photo"], file is not None)
            for word in ("green-secret", "private_clues", "photo_id", "original", "private-name.png"):
                self.assertNotIn(word, result.text + own.text)

    async def test_found_invalid_place(self):
        for values in (dict(location_kind="unknown", location_label=None), dict(location_label=" ")):
            self.assertEqual((await save(self.a, dict(FOUND, **values))).status_code, 422)
        self.assertFalse(self.calls)

    async def test_only_owner_can_complete_and_read(self):
        await save(self.a, FOUND, photo())
        await b5.sign_in(self.b, fixtures.B, "B")
        path = "/api/reports/" + REF
        for client, expected in [(self.b, 404), (self.old, 401), (self.a, 200)]:
            response = await client.post(path + "/clues", json={"private_clues": "green-secret"})
            self.assertNotIn("green-secret", response.text)
            self.assertEqual(response.status_code, expected)
            read = await client.get(path)
            self.assertEqual(read.status_code, expected)
            self.assertNotIn("green-secret", read.text)
        self.assertFalse(read.json()["needs_more_clues"])
        self.assertEqual(sum(name.startswith("ll_create") for name, *_ in self.calls), 1)

    async def test_invalid_clues_and_photo_path(self):
        await save(self.a, FOUND)
        path = "/api/reports/" + REF
        for values in ({"private_clues": "  "}, {"private_clues": "green-secret", "owner_id": REF}):
            reply = await self.a.post(path + "/clues", json=values)
            self.assertEqual(reply.status_code, 422)
            self.assertNotIn("green-secret", reply.text)
        self.assertEqual((await self.a.get(path + "/photo")).status_code, 404)
