"""AB#109. Synthetic responses at the HTTP boundary. No external calls."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from matching_engine import compare_text, rank_text


_FIXTURES = Path(__file__).parent / "fixtures/text_matching/cases.json"
_DEV = {case["case_id"]: case for case in json.loads(_FIXTURES.read_text(encoding="utf-8"))}
_FOUND = _DEV["DEV-007"]["found"] + " כיס קטן"
_LOST = _DEV["DEV-007"]["lost"] + " כיס קטן"
_Q, _C = "רוכסן צבע לימון", "רוכסן צהוב"


def hit(query=_Q, candidate=_C, label="c0"):
    # Deliberately use another property order to check field mapping.
    return dict(candidate_excerpt=candidate, label=label, query_excerpt=query)


def envelope(text):
    answer = {"finishReason": "STOP", "content": {"parts": [{"text": text}]}}
    return json.dumps({"candidates": [answer]}).encode()


class ExcerptTests(unittest.TestCase):
    def setUp(self):
        for stub in (patch.dict("os.environ", {"GEMINI_API_KEY": "offline-only"}, clear=True),
                     patch("matching_gemini._post")):
            self.post = stub.start()
            self.addCleanup(stub.stop)

    def answer(self, *hits):
        self.post.return_value = envelope(json.dumps({"matches": hits}))

    def reject(self, query, item, row, code):
        self.answer(row)
        with self.assertLogs("matching_validation", level="INFO") as logs:
            with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
                compare_text(query, {"local": item})
        self.assertEqual([r.getMessage() for r in logs.records], ["matching_rejection=" + code])

    def test_schema_names_both_sources_and_sends_only_filtered_text(self):
        self.answer()
        compare_text(_FOUND + " רמז סגול", {"secret-id": _LOST + " טלפון 0500000000"})
        request = json.loads(self.post.call_args.args[1])
        schema = request["generationConfig"]["responseSchema"]
        item = schema["properties"]["matches"]["items"]
        fields = {"label", "query_excerpt", "candidate_excerpt"}
        self.assertEqual(set(item["required"]), fields)
        self.assertEqual(set(item["properties"]), fields)
        for prop in item["properties"].values():
            self.assertEqual(prop["type"], "STRING")
        body = json.loads(request["contents"][0]["parts"][0]["text"])
        self.assertEqual(body, {
            "query": "תרמיל כהה רוכסן צבע לימון שמאל תא בד רשת כיס קטן",
            "candidates": {"c0": "תיק גב שחור עם רוכסן צהוב כיס רשת צד שמאל כיס קטן"},
        })
        prompt = request["systemInstruction"]["parts"][0]["text"]
        self.assertIn("counted component", prompt)
        self.assertIn("generic phrase", prompt)
        for forbidden in ("DEV-", "secret-id", "offline-only", "סגול", "0500000000"):
            self.assertNotIn(forbidden, self.post.call_args.args[1].decode())

    def test_dev007_each_edit_and_both_directions(self):
        bag = _DEV["DEV-007"]
        for lost, found in ((bag["lost"], bag["found"]), (_LOST, bag["found"]), (_LOST, _FOUND)):
            for query, other, x, y in ((found, lost, _Q, _C), (lost, found, _C, _Q)):
                self.answer(hit(x, y))
                ranks = rank_text(query, {"local": other})
                self.assertEqual([(r.label, r.evidence) for r in ranks], [("local", (x, y))])
        self.assertEqual(self.post.call_count, 6)

    def test_dev006_count_still_works_after_one_edit(self):
        remote = _DEV["DEV-006"]
        self.answer(hit("שלושה כפתורים", "שלושה לחצנים"))
        self.assertEqual(compare_text(remote["lost"] + " פס כחול", {"x": remote["found"]}), ["x"])

    def test_one_quote_copied_from_other_side_is_not_repaired(self):
        self.reject(_FOUND, _LOST, hit(_C, _C), "unverifiable_excerpt")
        self.post.assert_called_once()

    def test_both_quotes_reversed_are_not_swapped(self):
        self.reject(_FOUND, _LOST, hit(_C, _Q), "unverifiable_excerpt")

    def test_literal_but_weak_pair_is_not_replaced_by_a_better_detail(self):
        # Constructed control, not a transcript of a Gemini answer.
        self.reject(_FOUND, _LOST, hit("כיס קטן", "כיס קטן"), "weak_evidence")
        self.post.assert_called_once()

    def test_no_normalization_or_merging_fragments(self):
        for value in ("רוכסן בצבע לימון", "רוכסן לימון", " רוכסן צבע לימון", "רוכסן צבע לימו"):
            self.reject(_FOUND, _LOST, hit(value), "unverifiable_excerpt")

    def test_non_strings_cannot_supply_a_quote(self):
        for value in (None, True, 3, [_C], {"text": _C}):
            self.reject(_FOUND, _LOST, hit(_Q, value), "unverifiable_excerpt")

    def test_unquoted_contradiction_keeps_veto(self):
        self.reject("קלמר עם שתי לולאות וידית ירוקה", "קלמר עם שתי לולאות וידית כתומה",
                    hit("שתי לולאות", "שתי לולאות"), "conflicting_facts")

    def test_ranked_batch_uses_each_selected_source(self):
        self.answer(hit("תא בד רשת", "כיס רשת", "c1"), hit())
        ranks = rank_text(_FOUND, {"first": _LOST, "second": "תיק עם כיס רשת"})
        self.assertEqual([(m.label, m.evidence) for m in ranks],
                         [("second", ("תא בד רשת", "כיס רשת")), ("first", (_Q, _C))])
        self.post.assert_called_once()

    def test_quote_from_different_candidate_rejects_entire_answer(self):
        self.answer(hit(), hit(label="c1"))
        with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
            rank_text(_FOUND, {"first": _LOST, "second": "תיק עם כיס רשת"})

    def test_invalid_and_duplicate_aliases_still_fail(self):
        for label in ("c0", "c3", "local", None):
            self.answer(hit(), hit(label=label))
            with self.assertRaisesRegex(ValueError, "^invalid_candidate$"):
                compare_text(_FOUND, {"local": _LOST})

    def test_missing_and_extra_fields_are_rejected(self):
        for field in hit():
            row = hit()
            del row[field]
            self.answer(row)
            with self.assertRaisesRegex(ValueError, "^invalid_match$"):
                compare_text(_FOUND, {"local": _LOST})
        for extra in ({"grant": True}, {"evidence": [_Q, _C]}):
            self.answer({**hit(), **extra})
            with self.assertRaisesRegex(ValueError, "^invalid_match$"):
                compare_text(_FOUND, {"local": _LOST})

    def test_duplicate_json_field_is_rejected_before_mapping(self):
        bad = '{"matches":[{"query_excerpt":"x","query_excerpt":"y","candidate_excerpt":"z","label":"c0"}]}'
        self.post.return_value = envelope(bad)
        with self.assertRaisesRegex(ValueError, "^invalid_gemini_response$"):
            compare_text(_FOUND, {"local": _LOST})

    def test_legacy_lab_batch_remains_valid_but_mixed_formats_fail(self):
        old = {"label": "c0", "evidence": [_Q, _C]}
        self.answer(old)
        self.assertEqual(compare_text(_FOUND, {"a": _LOST}), ["a"])
        for batch in ((old, hit(label="c1")), (hit(label="c1"), old)):
            self.answer(*batch)
            with self.assertRaisesRegex(ValueError, "^invalid_match$"):
                compare_text(_FOUND, {"a": _LOST, "b": _LOST})

    def test_empty_list_remains_empty_even_with_good_local_evidence(self):
        self.answer()
        self.assertEqual(compare_text(_FOUND, {"a": _LOST}), [])
        self.post.assert_called_once()


if __name__ == "__main__":
    unittest.main()
