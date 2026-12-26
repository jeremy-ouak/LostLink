"""FastAPI boundaries for F2, F4 and F5. Database permissions are tested separately."""
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

import check_isolation as b5
import test_account_isolation as fixtures
import test_reports as reports

LOSS = reports.REF
FIND = "99999999-9999-4999-8999-999999999999"
PATH = f"/api/reports/{LOSS}/found-summaries"
CARD = {"report_type": "found", "category_code": "bags"}


class FoundSummaries(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = reports.app_for_test()
        self.a, self.b, self.old = [await self.enterAsyncContext(fixtures.client(app)) for _ in range(3)]
        self.calls = []
        self.items = []
        self.enterContext(patch("httpx.get", side_effect=fixtures.provider_get))
        self.enterContext(patch("httpx.post", side_effect=self.provider))
        self.enterContext(patch("httpx.Client.send", side_effect=AssertionError("Network forbidden")))
        await b5.sign_in(self.a, fixtures.A, "A")

    def provider(self, url, **kw):
        if "/rest/v1/rpc/" not in url:
            return fixtures.provider_post(url, **kw)
        name = url.rsplit("/", 1)[-1]
        who = kw["headers"]["Authorization"].removeprefix("Bearer offline-token-")
        self.calls.append((name, kw["json"], who))
        if name == "ll_found_summaries" and who == fixtures.A[0] and kw["json"] == {"p_loss_id": LOSS}:
            return httpx.Response(200, json={"loss_id": LOSS, "summaries": self.items, "private": "extra"})
        return httpx.Response(200, text="null")

    async def test_only_the_two_allowed_fields_cross_accounts(self):
        self.items = [dict(CARD, report_id=FIND, owner_id="private", has_photo=True,
                           private_clues="private", description="private", location_label="private"),
                      dict(CARD, category_code="books")]
        result = await self.a.get(PATH)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertEqual(result.json(), {"summaries": [CARD, dict(CARD, category_code="books")]})
        self.assertEqual(self.calls, [("ll_found_summaries", {"p_loss_id": LOSS}, fixtures.A[0])])
        self.assertEqual((await self.a.get("/api/reports/" + FIND)).status_code, 404)

    async def test_empty_before_and_after_permission(self):
        for items in ([], [CARD], []):
            self.items = items
            result = await self.a.get(PATH)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json(), {"summaries": items})
        self.assertEqual(len(self.calls), 3)

    async def test_mismatched_account_or_reference_returns_same_not_found(self):
        self.items = [CARD]
        await b5.sign_in(self.b, fixtures.B, "B")
        other = await self.b.get(PATH + "?owner_id=" + fixtures.IDS[fixtures.A[0]])
        wrong = await self.a.get(PATH.replace(LOSS, FIND))
        self.assertEqual(other.status_code, 404)
        self.assertEqual(wrong.status_code, 404)
        self.assertEqual(wrong.json(), other.json())
        self.assertNotIn("bags", other.text)
        self.assertEqual(self.calls[0], ("ll_found_summaries", {"p_loss_id": LOSS}, fixtures.B[0]))

    async def test_guest_and_revoked_cookie_never_reach_rpc(self):
        self.assertEqual((await self.old.get(PATH)).status_code, 401)
        self.old.cookies.update(self.a.cookies)
        await b5.sign_out(self.a, "A")
        result = await self.old.get(PATH)
        self.assertEqual(result.status_code, 401)
        self.assertIn("ll_session=", result.request.headers["cookie"])
        self.assertFalse(self.calls)

    async def test_invalid_reference_and_foreign_origin(self):
        self.assertEqual((await self.a.get(PATH.replace(LOSS, "bad"))).status_code, 422)
        self.assertEqual((await self.a.get(PATH, headers={"Origin": "https://other.invalid"})).status_code, 403)
        self.assertFalse(self.calls)

    async def test_wrong_loss_or_bad_card_fails_the_whole_read(self):
        for value in ([], {}, {"loss_id": FIND, "summaries": [CARD]}, {"loss_id": LOSS, "summaries": {}},
                      *({"loss_id": LOSS, "summaries": [CARD, bad]} for bad in (
                          None, {}, dict(CARD, report_type="lost"), dict(CARD, category_code=5),
                          dict(CARD, category_code="private info"), dict(CARD, category_code="x"*41)))):
            with patch("httpx.post", return_value=httpx.Response(200, json=value)):
                result = await self.a.get(PATH)
                self.assertEqual(result.status_code, 502)
                self.assertNotIn("bags", result.text)
                self.assertNotIn("private", result.text)

    async def test_no_retry_or_provider_message_on_failure(self):
        for result, status in [(httpx.ReadTimeout("secret"), 502), (httpx.Response(401), 401),
                               (httpx.Response(429), 429), (httpx.Response(500, text="secret"), 502)]:
            with patch("httpx.post", side_effect=[result]) as post:
                reply = await self.a.get(PATH)
                self.assertEqual(reply.status_code, status)
                self.assertNotIn("secret", reply.text)
                self.assertEqual(post.call_count, 1)

    async def test_finder_receives_same_summary_at_creation_and_reload(self):
        row = dict(reports.FOUND, report_id=FIND, status="pending_match", match_status="pending",
                   needs_more_clues=True, has_photo=False, event_end=None, private_clues="hidden",
                   summary={"description": "hidden"})
        with patch("httpx.post", return_value=httpx.Response(200, json=row)):
            posted = await reports.save(self.a, reports.FOUND)
            details = await self.a.get("/api/reports/" + FIND)
        self.assertEqual((posted.status_code, details.status_code), (201, 200))
        self.assertEqual(posted.json()["summary"], CARD)
        self.assertEqual(details.json()["summary"], CARD)
        self.assertNotIn("hidden", posted.text + details.text)
        self.assertNotIn("description", posted.json())
        with patch("httpx.post", return_value=httpx.Response(200, json=dict(row, needs_more_clues=1))):
            self.assertEqual((await reports.save(self.a, reports.FOUND)).status_code, 502)
        with patch("httpx.post", return_value=httpx.Response(200, json=dict(row, category_code=""))):
            self.assertEqual((await self.a.get("/api/reports/" + FIND)).status_code, 502)
