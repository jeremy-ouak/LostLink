"""AB#109. Check quotation constraints and decisions independently, with no API calls."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import matching_gemini as gemini
from matching_engine import rank_text
from matching_text import object_description
from matching_validation import paired_excerpts, validate_matches


_DATA = Path(__file__).parent / "fixtures/text_matching/cases.json"
_DEV = {row["case_id"]: row for row in json.loads(_DATA.read_text(encoding="utf-8"))}
_A = "קלמר עם אבזם כתום הדפס חללית"
_B = "קלמר עם סוגר צבע תפוז הדפס חללית"


def clean(text):
    return object_description({"description": text})


def properties(query, *others):
    candidates = {f"c{i}": clean(other) for i, other in enumerate(others)}
    body = json.loads(gemini._encode(clean(query), candidates))
    schema = body["generationConfig"]["responseSchema"]["properties"]["matches"]
    return schema["items"]["properties"]


def response(rows):
    text = json.dumps({"matches": rows})
    answer = {"finishReason": "STOP", "content": {"parts": [{"text": text}]}}
    return json.dumps({"candidates": [answer]}).encode()


class AnchorTests(unittest.TestCase):
    def assert_pair(self, left, right, a, b):
        for query, candidate, q, c in ((left, right, a, b), (right, left, b, a)):
            fields = properties(query, candidate)
            for name, expected in (("query_excerpt", q), ("candidate_excerpt", c)):
                self.assertEqual(fields[name]["format"], "enum")
                self.assertEqual(fields[name]["enum"], [expected])
            row = {"label": "c0", "evidence": [q, c]}
            valid = validate_matches([row], clean(query), {"c0": clean(candidate)}, {"c0": "local"})
            self.assertEqual(valid[0].evidence, (q, c))

    def assert_free(self, query, *candidates):
        for prop in properties(query, *candidates).values():
            self.assertNotIn("enum", prop)

    def test_bag_both_orders_and_edits(self):
        bag = _DEV["DEV-007"]
        for x, y in (("", ""), (" כיס קטן", ""), (" כיס קטן", " כיס קטן")):
            self.assert_pair(bag["lost"] + x, bag["found"] + y, "רוכסן צהוב", "רוכסן צבע לימון")

    def test_remote_count_preferred_over_new_shared_color(self):
        remote = _DEV["DEV-006"]
        for x, y in (("", ""), (" פס כחול", ""), (" פס כחול", " פס כחול")):
            self.assert_pair(remote["lost"] + x, remote["found"] + y, "שלושה כפתורים", "שלושה לחצנים")

    def test_other_component_and_color_synonyms_keep_their_spelling(self):
        self.assert_pair(_A, _B, "אבזם כתום", "סוגר צבע תפוז")

    def test_other_count_and_inflection(self):
        self.assert_pair("ילקוט הדפס גיטרה עם שתי לולאות", "תיק הדפס גיטרה עם זוג לולאות",
                         "שתי לולאות", "זוג לולאות")

    def test_no_generic_size_or_unsupported_single_fact(self):
        self.assert_free("תיק עם כיס קטן", "תרמיל עם כיס קטן")
        self.assert_free("תיק שחור עם ידית אדומה", "תרמיל שחור עם ידית אדומה")
        self.assert_free("קלמר עם שני תאים", "קלמר עם זוג תאים")

    def test_no_pairing_different_parts_or_counts(self):
        self.assert_free(_A, "קלמר עם לולאה כתומה הדפס חללית")
        self.assert_free("קלמר עם שתי לולאות הדפס חללית", "קלמר עם שלוש לולאות הדפס חללית")

    def test_conflict_elsewhere_vetoes_constraints(self):
        self.assert_free(_A + " עם פס ירוק", _B + " עם פס אדום")
        self.assert_free(_A + " עם ידית", _B + " בלי ידית")
        self.assert_free(_A, "ארנק עם סוגר כתום הדפס חללית")

    def test_negation_or_absence_cannot_supply_positive_quotes(self):
        for denial in ("בלי", "ללא", "אין", "לא"):
            self.assert_free(_A, "קלמר הדפס חללית " + denial + " סוגר צבע תפוז")
            self.assert_free("תיק הדפס חללית עם שני תאים", "תיק הדפס חללית " + denial + " שני תאים")
        self.assert_free(_A, "קלמר הדפס חללית סוגר כתום חסר")
        self.assert_free(_A, "קלמר הדפס חללית סוגר לא כתום")

    def test_never_use_a_word_from_the_scope_of_a_denial_as_support(self):
        self.assert_free(_A, "קלמר עם סוגר כתום בלי הדפס חללית")

    def test_do_not_join_sentences_or_guess_between_competing_attributes(self):
        self.assertIsNone(paired_excerpts("קלמר הדפס חללית עם אבזם. כתום", _B))
        self.assert_free(_A + " עם פס לבן", _B + " עם פס לבן")
        self.assert_free(_A + " עם אבזם אדום", _B)

    def test_no_shared_wording_constraint_across_candidates(self):
        self.assert_free(_A, _B, _B)
        self.assert_free(_A, _B, "ארנק עם אבזם ירוק")

    def test_no_cross_request_contamination(self):
        initial = json.dumps(gemini._SCHEMA)
        cases = [(_A, _B), (_B, _A), ("תיק", "תרמיל")] * 8
        with ThreadPoolExecutor(max_workers=4) as workers:
            outputs = list(workers.map(lambda pair: properties(*pair), cases))
        self.assertEqual([p["query_excerpt"].get("enum") for p in outputs],
                         [["אבזם כתום"], ["סוגר צבע תפוז"], None] * 8)
        self.assertEqual(json.dumps(gemini._SCHEMA), initial)

    def test_unfiltered_identifiers_and_private_hints_stay_out_of_schema(self):
        with patch("matching_gemini._post", return_value=response([])) as send:
            rank_text(_A + " טלפון 0500000000", {"internal-id": _B + " רמז סגול"}, api_key="offline")
        body = send.call_args.args[1].decode()
        self.assertIn("אבזם כתום", body)
        for forbidden in ("0500000000", "סגול", "internal-id", "offline"):
            self.assertNotIn(forbidden, body)

    def test_an_empty_answer_is_still_an_empty_search(self):
        with patch("matching_gemini._post", return_value=response([])) as send:
            self.assertEqual(rank_text(_A, {"local": _B}, api_key="offline"), [])
        send.assert_called_once()
        schema = json.loads(send.call_args.args[1])["generationConfig"]["responseSchema"]
        matches = schema["properties"]["matches"]
        self.assertEqual(matches.get("minItems", 0), 0)
        self.assertIn("enum", matches["items"]["properties"]["query_excerpt"])

    def test_bad_answer_is_never_rewritten_or_retried(self):
        row = {"label": "c0", "query_excerpt": "קלמר", "candidate_excerpt": "קלמר"}
        with patch("matching_gemini._post", return_value=response([row])) as send:
            with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
                rank_text(_A, {"local": _B}, api_key="offline")
        send.assert_called_once()

    def test_no_extra_request_on_transport_failure(self):
        with patch("matching_gemini._post", side_effect=ConnectionError("gemini_http_503")) as send:
            with self.assertRaises(ConnectionError):
                rank_text(_A, {"local": _B}, api_key="offline")
        send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
