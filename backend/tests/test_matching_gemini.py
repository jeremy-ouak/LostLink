"""J05 offline tests. All HTTPS connections are mocked, including the manual check."""

import getpass
import io
import json
import ssl
import sys
import threading
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import check_gemini
import matching_engine as engine
import matching_gemini as gemini

KEY = "offline-test-only"
QUERY = "תיק גב כחול עם שני כיסים"
CHOICES = {"c0": "תרמיל כחול עם זוג כיסים", "c1": "תיק גב כחול עם כיסים"}
HIT = {"label": "c0", "evidence": ["שני כיסים", "זוג כיסים"]}


def envelope(text, finish="STOP"):
    candidate = {"finishReason": finish, "content": {"parts": [{"text": text}]}}
    return json.dumps({"candidates": [candidate]}).encode()


class GeminiTests(unittest.TestCase):
    def setUp(self):
        for replacement in (
            patch.dict("os.environ", {"GEMINI_API_KEY": KEY}, clear=True),
            patch("ssl.create_default_context"),
        ):
            replacement.start()
            self.addCleanup(replacement.stop)
        https = patch("http.client.HTTPSConnection")
        self.https = https.start()
        self.addCleanup(https.stop)
        self.conn = self.https.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.answer(HIT)

    def answer(self, *hits):
        self.response.read.return_value = envelope(json.dumps({"matches": list(hits)}))

    def test_worker_exports(self):
        a = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        b = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        self.assertEqual(engine.pair_key(a, 2, b, 3), (a, 2, b, 3))
        self.assertEqual(engine.compare_text(QUERY, CHOICES), ["c0"])
        self.conn.request.assert_called_once()
        self.conn.close.assert_called_once()

    def test_rank_and_internal_excerpts(self):
        self.answer({"label": "c1", "evidence": ["תיק גב כחול", "תיק גב כחול"]}, HIT)
        ranks = engine.rank_text(QUERY, CHOICES)
        self.assertEqual([m.label for m in ranks], ["c1", "c0"])
        self.assertEqual(ranks[1].evidence, ("שני כיסים", "זוג כיסים"))
        self.assertNotIn("כיסים", repr(ranks))

    def test_minimal_request_and_server_aliases(self):
        label = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        query = QUERY + " טלפון 050-000-0000 רמז סגול"
        choices = {label: CHOICES["c0"] + " test@example.invalid ליד רחוב זהב"}
        self.assertEqual(engine.compare_text(query, choices), [label])
        self.assertEqual(self.https.call_args.args[0], "generativelanguage.googleapis.com")
        args, kwargs = self.conn.request.call_args
        self.assertEqual(args, ("POST", f"/v1beta/models/{gemini.MODEL}:generateContent"))
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], KEY)
        body = kwargs["body"].decode()
        for private in (KEY, label, "050", "example", "זהב", "סגול"):
            self.assertNotIn(private, body)
        payload = json.loads(body)
        message = json.loads(payload["contents"][0]["parts"][0]["text"])
        self.assertEqual(message, {"query": QUERY, "candidates": {"c0": CHOICES["c0"]}})
        config = payload["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertEqual(config["responseSchema"]["required"], ["matches"])

    def test_partial_batch_cannot_record_a_false_negative(self):
        choices = {"c0": "050-000-0000", "c1": CHOICES["c0"]}
        with self.assertRaisesRegex(ValueError, "no_candidate_text"):
            engine.compare_text(QUERY, choices)
        self.https.assert_not_called()

    def test_no_candidates_no_call(self):
        self.assertEqual(engine.compare_text(QUERY, {}), [])
        self.https.assert_not_called()

    def test_no_usable_input_is_not_a_negative_result(self):
        for source, choices in [(None, CHOICES), (QUERY, []), (QUERY, {1: QUERY}),
                                (QUERY, {"": QUERY}), (QUERY, {"c0": {}}),
                                ("כתובת", CHOICES), (QUERY, {"c0": "שם פרטי"})]:
            with self.assertRaises(ValueError):
                engine.compare_text(source, choices)
        self.https.assert_not_called()

    def test_missing_or_invalid_secret(self):
        with patch.dict("os.environ", {}, clear=True):
            for key in (None, "", "a b", "a\rb", "a\nb", 3, "מפתח"):
                with self.assertRaisesRegex(ValueError, "^invalid_gemini_key$"):
                    engine.rank_text(QUERY, CHOICES, api_key=key)
        self.https.assert_not_called()

    def test_no_silent_truncation(self):
        with patch.object(gemini, "_MAX_BYTES", 50):
            with self.assertRaisesRegex(ValueError, "batch_too_large"):
                engine.compare_text(QUERY, CHOICES)
        self.https.assert_not_called()
        self.response.read.return_value = b"x" * (gemini._MAX_BYTES + 1)
        with self.assertRaisesRegex(ValueError, "response_too_large"):
            engine.compare_text(QUERY, CHOICES)
        self.response.read.assert_called_once_with(gemini._MAX_BYTES + 1)

    def test_explicit_empty_is_valid(self):
        self.answer()
        self.assertEqual(engine.compare_text(QUERY, CHOICES), [])

    def test_unknown_or_repeated_alias_rejects_whole_result(self):
        for label in ("c9", "c0", "C0", None, ["c1"]):
            self.answer(HIT, dict(HIT, label=label))
            with self.assertRaisesRegex(ValueError, "invalid_candidate"):
                engine.compare_text(QUERY, CHOICES)

    def test_missing_or_unexpected_fields(self):
        for row in (False, {}, {"label": "c0"}, dict(HIT, owner="abc")):
            self.answer(row)
            with self.assertRaisesRegex(ValueError, "invalid_match"):
                engine.compare_text(QUERY, CHOICES)

    def test_evidence_must_be_exact_and_on_correct_side(self):
        for evidence in ([], [1, 2], "כחול", ["כחול", ""], ["כחול", "זוג כיס"],
                         ["זוג כיסים", "שני כיסים"], ["אדום", "כחול"],
                         ["כחול", "כחול", "תיק"]):
            self.answer(dict(HIT, evidence=evidence))
            with self.assertRaisesRegex(ValueError, "invalid_evidence"):
                engine.compare_text(QUERY, CHOICES)

    def test_invalid_response_is_not_empty(self):
        for raw in (b"", b"private-body", b"{}", b'{"candidates":[]}', b'{"candidates":[1]}',
                    envelope("bad"), envelope("[]"), envelope("{}"),
                    envelope('{"matches":null}'), envelope('{"matches":[],"matches":[]}'),
                    envelope('{"matches":[]}', "MAX_TOKENS"),
                    envelope('{"matches":[]}', "SAFETY")):
            self.response.read.return_value = raw
            with self.assertRaisesRegex(ValueError, "^invalid_gemini_response$"):
                engine.compare_text(QUERY, CHOICES)

    def test_ignore_thoughts_and_join_output_parts(self):
        obj = json.loads(envelope(""))
        parts = [{"thought": True, "text": "ignore me"}, {"text": '{"matches":'}, {"text": "[]}"}]
        obj["candidates"][0]["content"]["parts"] = parts
        self.response.read.return_value = json.dumps(obj).encode()
        self.assertEqual(engine.compare_text(QUERY, CHOICES), [])

    def test_prompt_block_is_not_a_valid_empty_list(self):
        obj = json.loads(envelope('{"matches":[]}'))
        obj["promptFeedback"] = {"blockReason": "SAFETY"}
        self.response.read.return_value = json.dumps(obj).encode()
        with self.assertRaises(ValueError):
            engine.compare_text(QUERY, CHOICES)

    def test_transient_http_errors_go_to_worker(self):
        for status in (408, 429, 500, 502, 503, 504):
            self.response.status = status
            with self.assertRaisesRegex(ConnectionError, f"^gemini_http_{status}$"):
                engine.compare_text(QUERY, CHOICES)
        self.response.read.assert_not_called()

    def test_no_redirects_or_success_on_permanent_errors(self):
        for status in (204, 301, 307, 400, 401, 403, 404):
            self.response.status = status
            with self.assertRaisesRegex(ValueError, f"^gemini_http_{status}$"):
                engine.compare_text(QUERY, CHOICES)
        self.assertEqual(self.conn.request.call_count, 7)
        self.response.read.assert_not_called()

    def test_socket_timeout_is_temporary(self):
        self.conn.getresponse.side_effect = TimeoutError(KEY)
        with self.assertRaisesRegex(TimeoutError, "^gemini_timeout$"):
            engine.compare_text(QUERY, CHOICES)
        self.conn.close.assert_called_once()

    def test_late_connection_cannot_start_a_request(self):
        with patch.object(gemini.time, "monotonic", side_effect=lambda: 10.0):
            with self.assertRaises(TimeoutError):
                gemini._exchange(KEY, b"{}", 9.0, [])
        self.conn.request.assert_not_called()

    def test_total_budget_limits_wait_even_if_read_blocks(self):
        release, finished = threading.Event(), threading.Event()

        def blocked(*args):
            try:
                return release.wait(3)
            finally:
                finished.set()

        self.response.read.side_effect = blocked
        try:
            with patch.object(gemini, "DEADLINE_SECONDS", 0.15):
                with self.assertRaises(TimeoutError):
                    engine.compare_text(QUERY, CHOICES)
        finally:
            release.set()
        self.assertTrue(finished.wait(2))
        self.conn.sock.shutdown.assert_called_once()

    def test_error_details_are_not_exposed(self):
        for exc, kind in [(OSError(KEY), ConnectionError), (RuntimeError(KEY), ValueError),
                          (ssl.SSLCertVerificationError(KEY), ValueError)]:
            self.conn.connect.side_effect = exc
            with self.assertRaises(kind) as caught:
                engine.compare_text(QUERY, CHOICES)
            self.assertNotIn(KEY, str(caught.exception))
            self.assertIsNone(caught.exception.__context__)

    def run_manual(self, secret=KEY, tty=True):
        stream = io.StringIO()
        with patch.object(sys, "stdin") as stdin, patch.object(sys, "stderr") as stderr, \
                patch.object(getpass, "getpass", return_value=secret) as prompt, redirect_stdout(stream):
            stdin.isatty.return_value = stderr.isatty.return_value = tty
            if isinstance(secret, BaseException):
                prompt.side_effect = secret
            code = check_gemini.main()
        report = stream.getvalue()
        for forbidden in (KEY, "כיסים", "צהוב", "רוכסן", "private-body"):
            self.assertNotIn(forbidden, report)
        return code, report

    def test_manual_request_one_call_and_safe_receipt(self):
        self.answer({"label": "c1", "evidence": ["רוכסן צהוב", "רוכסן צבע לימון"]})
        code, report = self.run_manual()
        self.assertEqual(code, 0)
        self.assertRegex(report, r"J05 \| .+\+00:00 \| .+ \| \d+ ms \| HTTP 200 \| JSON OK")
        self.assertIn("DEV conforme", report)
        self.conn.request.assert_called_once()

    def test_manual_result_mismatch_is_reported(self):
        self.answer()
        code, report = self.run_manual()
        self.assertEqual(code, 2)
        self.assertIn("DEV a verifier", report)

    def test_manual_no_input_or_no_echo_protection_no_call(self):
        for key, tty in [(KEY, False), (getpass.GetPassWarning(), True), ("", True),
                         (KeyboardInterrupt(), True), (EOFError(), True)]:
            self.assertEqual(self.run_manual(key, tty)[0], 1)
        self.https.assert_not_called()

    def test_manual_failures_have_safe_categories(self):
        for status, expected in [(403, "refus"), (429, "temporaire"), (200, "Reponse rejetee")]:
            self.response.status = status
            self.response.read.return_value = b"private-body"
            code, report = self.run_manual()
            self.assertEqual(code, 1)
            self.assertIn(expected, report)
        for exc, expected in [(TimeoutError(KEY), "DELAI"), (OSError(KEY), "Connexion"),
                              (ssl.SSLCertVerificationError(KEY), "Certificat")]:
            self.conn.connect.side_effect = exc
            self.assertIn(expected, self.run_manual()[1])


if __name__ == "__main__":
    unittest.main()
