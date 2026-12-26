"""US06 private reads at the actual FastAPI boundary. No network."""
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx
import check_isolation as auth
import test_account_isolation as users
import test_reports as reports

ROW = {**reports.LOST, "report_id": reports.REF, "status": "searching", "match_status": "completed",
       "event_end": reports.LOST["event_start"], "location_label": None,
       "needs_more_clues": False, "has_photo": False, "private_clues": "secret"}


class OwnerReads(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = reports.app_for_test()
        self.a, self.guest = [await self.enterAsyncContext(users.client(app)) for _ in range(2)]
        self.calls = []
        self.reply = {"reports": []}
        self.enterContext(patch("httpx.get", side_effect=users.provider_get))
        self.enterContext(patch("httpx.post", side_effect=self.provider))
        self.enterContext(patch("httpx.Client.send", side_effect=AssertionError("No network")))
        await auth.sign_in(self.a, users.A, "A")

    def provider(self, url, **kw):
        if "/rest/v1/rpc/" not in url:
            return users.provider_post(url, **kw)
        self.calls.append((url.split("/")[-1], kw["json"], kw["headers"]["Authorization"]))
        return httpx.Response(200, json=self.reply)

    async def test_owner_and_empty(self):
        self.assertEqual((await self.guest.get("/api/reports")).status_code, 401)
        result = await self.a.get("/api/reports?owner_id=other")
        self.assertEqual(self.calls, [("ll_my_reports", {}, "Bearer offline-token-" + users.A[0])])
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertEqual(result.json(), {"reports": []})
        self.reply = {"reports": [ROW], "also": "secret"}
        cards = (await self.a.get("/api/reports")).json()["reports"]
        self.assertEqual(set(cards[0]), {"report_id", "event_start", "category_code",
                                         "report_type", "status", "match_status"})

    async def test_broken_contract_is_not_empty(self):
        for bad in [[], {}, {"reports": {}}, {"reports": [None]}, {"reports": [dict(ROW, status="x")]},
                    {"reports": [dict(ROW, report_id="x")]}]:
            self.reply = bad
            self.assertEqual((await self.a.get("/api/reports")).status_code, 502)

    async def test_actions(self):
        for state in ["pending_match", "searching", "awaiting_return", "cancelled", "returned"]:
            for kind, needed, action in [("lost", False, ["read_summaries"]),
                                         ("found", True, ["complete_clues"]), ("found", False, [])]:
                self.reply = dict(ROW, report_type=kind, status=state, needs_more_clues=needed)
                r = await self.a.get("/api/reports/" + reports.REF)
                self.assertEqual(r.json()["allowed_actions"],
                                 action if state in ("pending_match", "searching") else [])
                self.assertNotIn("secret", r.text)
