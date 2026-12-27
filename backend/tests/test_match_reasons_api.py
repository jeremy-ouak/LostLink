"""US08 / J08. Real app and session checks, fake Supabase. SQL has its own suite."""
import io
from contextlib import redirect_stdout
from pathlib import Path
import runpy
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

import check_isolation as auth
import test_account_isolation as accounts
from test_matching_reasons import LOSS, OTHER, SAFE_BAG, approved


PATH = f"/api/reports/{LOSS}/match-reasons"
RPC = accounts.PROVIDER + "/rest/v1/rpc/ll_match_reasons"


class ReasonRoutes(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("httpx.Client.send", side_effect=AssertionError("offline")))
        self.enterContext(patch("httpx.get", side_effect=accounts.provider_get))
        self.enterContext(patch("httpx.post", side_effect=self.provider))
        config = {"SUPABASE_URL": accounts.PROVIDER, "SUPABASE_PUBLISHABLE_KEY": "offline-key"}
        with patch.dict("os.environ", config):
            server = runpy.run_path(str(Path(__file__).resolve().parents[1] / "main.py"))
        self.access = server["access"]
        self.a, self.b = [await self.enterAsyncContext(accounts.client(server["app"]))
                          for _ in range(2)]
        self.calls = []
        self.row = approved()
        await auth.sign_in(self.a, accounts.A, "A")

    def provider(self, url, **opts):
        if "/rest/v1/rpc/" not in url:
            return accounts.provider_post(url, **opts)
        self.assertEqual(url, RPC)
        self.assertEqual(opts["headers"]["apikey"], "offline-key")
        self.assertFalse(opts["follow_redirects"])
        token = opts["headers"]["Authorization"]
        self.calls.append((token, opts["json"]))
        if token == "Bearer offline-token-" + accounts.A[0] and opts["json"] == {"p_loss_id": str(LOSS)}:
            return httpx.Response(200, json=self.row)
        return httpx.Response(200, text="null")

    async def read(self, client, path=PATH, status=200, **kwargs):
        response = await client.get(path, **kwargs)
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")
        return response.json()

    async def test_new_rpc_read_before_during_and_after_grant(self):
        for allowed in (False, True, False):
            self.row = approved()
            if not allowed:
                self.row["summaries"] = []
            self.assertEqual(await self.read(self.a),
                             {"suggestions": [SAFE_BAG] if allowed else []})
        self.assertEqual(self.calls, [("Bearer offline-token-" + accounts.A[0],
                                       {"p_loss_id": str(LOSS)})] * 3)

    async def test_no_extra_fields_or_free_text(self):
        self.row.update(owner_id=OTHER, raw_model_output="hidden")
        self.row["summaries"][0].update(report_id=OTHER, private_clues="hidden",
                                        description="hidden", reason_he="hidden")
        self.assertEqual(await self.read(self.a), {"suggestions": [SAFE_BAG]})

    async def test_wrong_account_and_wrong_id_share_one_not_found_response(self):
        await auth.sign_in(self.b, accounts.B, "B")
        spoof = PATH + "?owner_id=" + accounts.IDS[accounts.A[0]] + "&granted=true"
        other = await self.read(self.b, spoof, 404)
        missing = await self.read(self.a, PATH.replace(str(LOSS), OTHER), 404)
        self.assertEqual(other, missing)
        self.assertEqual(other, {"code": "request_failed"})
        self.assertEqual(self.calls[0], ("Bearer offline-token-" + accounts.B[0],
                                         {"p_loss_id": str(LOSS)}))

    async def test_guest_and_old_cookie_cannot_read(self):
        await self.read(self.b, status=401)
        self.b.cookies.update(self.a.cookies)
        await auth.sign_out(self.a, "A")
        await self.read(self.b, status=401)
        self.assertFalse(self.calls)

    async def test_session_revoked_during_the_read(self):
        def expire(*args, **kwargs):
            self.access.revoke(self.a.cookies.get("ll_session"))
            return httpx.Response(200, json=approved())

        with patch("httpx.post", side_effect=expire):
            data = await self.read(self.a, status=401)
        self.assertNotIn("suggestions", data)

    async def test_bad_uuid_and_wrong_origin_stop_before_rpc(self):
        await self.read(self.a, PATH.replace(str(LOSS), "invalid"), 422)
        await self.read(self.a, headers={"Origin": "https://another.invalid"}, status=403)
        self.assertFalse(self.calls)

    async def test_bad_rpc_answer_does_not_leak_or_resurrect_a_previous_result(self):
        self.assertEqual(await self.read(self.a), {"suggestions": [SAFE_BAG]})
        for bad in (dict(approved(), loss_id=OTHER), dict(approved(), loss_category="keys"),
                    dict(approved(), summaries=[SAFE_BAG, None]), ["hidden"], {}):
            self.row = bad
            self.assertEqual(await self.read(self.a, status=502), {"code": "match_reasons_unavailable"})

    async def test_provider_errors_are_sanitized_without_retry(self):
        for provider, status in [(httpx.ReadTimeout("private"), 502),
                                 (httpx.Response(500, text="private"), 502),
                                 (httpx.Response(401), 401), (httpx.Response(429), 429)]:
            with patch("httpx.post", side_effect=[provider]) as send:
                data = await self.read(self.a, status=status)
                send.assert_called_once()
            self.assertNotIn("private", str(data))
            self.assertNotIn("suggestions", data)
