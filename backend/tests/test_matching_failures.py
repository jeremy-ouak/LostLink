"""US08 / AB#111. Sequences of provider responses, with no real credentials or network."""
import http.client
import json
from unittest import TestCase
from unittest.mock import patch

import matching_engine as engine
import matching_gemini as gemini


# Synthetic DEV-007 descriptions. The found report triggers the comparison.
LOSS = "איבדתי תיק גב שחור עם רוכסן צהוב וכיס רשת בצד שמאל."
FIND = "נמצא תרמיל כהה. הריצ׳רץ׳ בצבע לימון ומשמאל יש תא מבד רשת."
OTHER = "תיק עם שלושה פסים ורוכסן אדום."
HIT = {"label": "c0", "query_excerpt": "רוכסן צבע לימון", "candidate_excerpt": "רוכסן צהוב"}


def provider(text, finish="STOP"):
    answer = {"finishReason": finish, "content": {"parts": [{"text": text}]}}
    return 200, json.dumps({"candidates": [answer]}).encode()


def matches(*items):
    return provider(json.dumps({"matches": list(items)}))


class ProviderSequenceTests(TestCase):
    def setUp(self):
        # Stop a real connection even if the code stops using _exchange.
        barrier = patch.object(http.client, "HTTPSConnection", side_effect=AssertionError("offline"))
        barrier.start()
        self.addCleanup(barrier.stop)
        wire = patch.object(gemini, "_exchange")
        self.exchange = wire.start()
        self.addCleanup(wire.stop)

    def rank(self, choices=None):
        batch = {"bag": LOSS} if choices is None else choices
        return [row.label for row in engine.rank_text(FIND, batch, api_key="offline-test")]

    def tearDown(self):
        # Each explicit attempt is one request. The queue owns all retries.
        self.assertEqual(self.exchange.call_count, self.attempts)
        for call in self.exchange.call_args_list:
            self.assertEqual(call.args[0], "offline-test")

    def sequence(self, *answers):
        self.attempts = len(answers)
        self.exchange.side_effect = answers

    def test_timeout_then_explicit_empty(self):
        self.sequence(TimeoutError(), matches())
        with self.assertRaisesRegex(TimeoutError, "^gemini_timeout$"):
            self.rank()
        self.assertEqual(self.rank(), [])

    def test_two_transient_faults_then_one_hit(self):
        self.sequence((503, b""), TimeoutError(), matches(HIT))
        with self.assertRaisesRegex(ConnectionError, "^gemini_http_503$"):
            self.rank()
        with self.assertRaises(TimeoutError):
            self.rank()
        self.assertEqual(self.rank(), ["bag"])
        self.assertEqual(len({c.args[1] for c in self.exchange.call_args_list}), 1)

    def test_unavailable_then_broken_inner_json_is_not_a_miss(self):
        self.sequence((503, b""), provider('{"matches":['))
        with self.assertRaises(ConnectionError):
            self.rank()
        with self.assertRaisesRegex(ValueError, "^invalid_gemini_response$"):
            self.rank()

    def test_timed_out_batch_reordered_on_retry(self):
        self.sequence(TimeoutError(), matches(dict(HIT, label="c1")))
        with self.assertRaises(TimeoutError):
            self.rank({"bag": LOSS, "other": OTHER})
        self.assertEqual(self.rank({"other": OTHER, "bag": LOSS}), ["bag"])

    def test_removed_candidate_after_timeout_rejects_entire_answer(self):
        self.sequence(TimeoutError(), matches(HIT, dict(HIT, label="c1")))
        with self.assertRaises(TimeoutError):
            self.rank({"bag": LOSS, "other": OTHER})
        with self.assertRaisesRegex(ValueError, "^invalid_candidate$"):
            self.rank()

    def test_success_does_not_survive_a_truncated_reply(self):
        self.sequence(matches(HIT), provider(json.dumps({"matches": [HIT]}), "MAX_TOKENS"))
        self.assertEqual(self.rank(), ["bag"])
        with self.assertRaisesRegex(ValueError, "^invalid_gemini_response$"):
            self.rank()

    def test_duplicate_json_field_cannot_turn_a_hit_into_a_miss(self):
        duplicate = '{"matches":[' + json.dumps(HIT) + '],"matches":[]}'
        self.sequence((429, b""), provider(duplicate))
        with self.assertRaisesRegex(ConnectionError, "^gemini_http_429$"):
            self.rank()
        with self.assertRaisesRegex(ValueError, "^invalid_gemini_response$"):
            self.rank()

    def test_repeated_alias_after_outage_is_not_two_suggestions(self):
        self.sequence((502, b""), matches(HIT, HIT))
        with self.assertRaises(ConnectionError):
            self.rank()
        with self.assertRaisesRegex(ValueError, "^invalid_candidate$"):
            self.rank()

    def test_named_and_legacy_rows_must_not_mix(self):
        legacy = {"label": "c1", "evidence": ["רוכסן צבע לימון", "רוכסן צהוב"]}
        self.sequence(matches(HIT, legacy), matches(HIT))
        with self.assertRaisesRegex(ValueError, "^invalid_match$"):
            self.rank({"bag": LOSS, "second": LOSS})
        self.assertEqual(self.rank(), ["bag"])

    def test_lost_connection_then_candidate_disappears(self):
        self.sequence(http.client.IncompleteRead(b"synthetic"))
        with self.assertRaisesRegex(ConnectionError, "^gemini_unavailable$"):
            self.rank()
        self.assertEqual(self.rank({}), [])

    def test_permanent_fault_does_not_reuse_last_result(self):
        self.sequence(matches(HIT), (403, b"synthetic"), matches())
        self.assertEqual(self.rank(), ["bag"])
        with self.assertRaisesRegex(ValueError, "^gemini_http_403$"):
            self.rank()
        self.assertEqual(self.rank(), [])

    def test_timeout_then_unverifiable_citation_rejects_the_batch(self):
        self.sequence(TimeoutError(), matches(dict(HIT, query_excerpt="בד סגול")))
        with self.assertRaises(TimeoutError):
            self.rank()
        with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
            self.rank()
