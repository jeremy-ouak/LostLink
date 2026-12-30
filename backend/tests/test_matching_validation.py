"""US08 / J06. Exercise the worker entry point with synthetic Gemini responses."""

import json
import unittest
from unittest.mock import Mock, patch

from matching_engine import compare_text, rank_text
from matching_validation import validate_matches


SOURCE = "תיק גב כחול עם שני כיסים"
ITEM = "תרמיל כחול עם זוג כיסים"
HIT = {"label": "c0", "evidence": ["שני כיסים", "זוג כיסים"]}


def reply(text):
    return json.dumps({"candidates": [
        {"finishReason": "STOP", "content": {"parts": [{"text": text}]}}
    ]}).encode()


class AnswerTests(unittest.TestCase):
    def setUp(self):
        # Keep the real J05 request builder, envelope decoder and J06 validator.
        key = patch.dict("os.environ", {"GEMINI_API_KEY": "offline-only"})
        key.start()
        self.addCleanup(key.stop)
        transport = patch("matching_gemini._post")
        self.post = transport.start()
        self.addCleanup(transport.stop)

    def answer(self, *rows):
        self.post.return_value = reply(json.dumps({"matches": list(rows)}))

    def test_valid_empty_list_is_a_completed_search(self):
        self.answer()
        self.assertEqual(compare_text(SOURCE, {"c0": ITEM}), [])
        self.post.assert_called_once()

    def test_unreadable_or_absent_output_cannot_be_saved_as_a_miss(self):
        save = Mock()
        for raw in (b"\xff", b"{}", reply(""), reply('{"matches":['),
                    reply('{"matches":false}'), reply('{"matches":[],"matches":[]}')):
            self.post.return_value = raw
            with self.assertRaisesRegex(ValueError, "^invalid_gemini_response$"):
                save(compare_text(SOURCE, {"c0": ITEM}))
        save.assert_not_called()

    def test_never_accept_an_implicit_empty_result(self):
        for value in (None, {}, "", (), 0, False):
            with self.assertRaisesRegex(ValueError, "invalid_gemini_response"):
                validate_matches(value, SOURCE, {}, {})

    def test_foreign_or_duplicate_after_valid_result_rejects_whole_batch(self):
        save = Mock()
        for label in ("c0", "c2", "C1", " c1", "c1\n", 1, None):
            self.answer(HIT, dict(HIT, label=label))
            with self.assertRaisesRegex(ValueError, "^invalid_candidate$"):
                save(compare_text(SOURCE, {"c0": ITEM, "c1": ITEM}))
        save.assert_not_called()

    def test_request_mapping_is_local_and_ranking_preserved(self):
        self.answer(dict(HIT, label="c1"), HIT)
        results = rank_text(SOURCE, {"first": ITEM, "second": ITEM})
        self.assertEqual([item.label for item in results], ["second", "first"])
        self.assertEqual(results[0].evidence, tuple(HIT["evidence"]))
        self.assertNotIn("כיסים", repr(results))
        self.answer(dict(HIT, label="first"))
        with self.assertRaisesRegex(ValueError, "invalid_candidate"):
            compare_text(SOURCE, {"first": ITEM})

    def test_label_from_larger_batch_cannot_be_reused(self):
        self.answer(dict(HIT, label="c1"))
        self.assertEqual(compare_text(SOURCE, {"a": ITEM, "b": ITEM}), ["b"])
        with self.assertRaisesRegex(ValueError, "invalid_candidate"):
            compare_text(SOURCE, {"a": ITEM})

    def test_unmapped_alias_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "invalid_candidate"):
            validate_matches([HIT], SOURCE, {"c0": ITEM}, {})

    def test_no_private_fields_or_extra_authorization_in_match(self):
        self.answer(dict(HIT, grant_access=True))
        with self.assertRaisesRegex(ValueError, "^invalid_match$"):
            compare_text(SOURCE, {"c0": ITEM})

    def test_never_accept_invented_or_wrong_side_excerpts(self):
        for evidence in (["שני כיסים", "זוג כיסים ירוקים"], ["זוג כיסים", "שני כיסים"],
                         ["כחול", "כחו"], ["כחול", "כחול "], ["כחול"], ["עם", "עם"]):
            self.answer(dict(HIT, evidence=evidence))
            with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
                compare_text(SOURCE, {"c0": ITEM})

    def test_two_real_quotes_can_describe_unrelated_facts(self):
        self.answer(dict(HIT, evidence=["כחול", "כיסים"]))
        with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
            compare_text(SOURCE, {"c0": ITEM})

    def check_both_orders(self, left, right, quote_left, quote_right, *, accept=False):
        for a, b, x, y in ((left, right, quote_left, quote_right),
                            (right, left, quote_right, quote_left)):
            with self.subTest(source=a, candidate=b):
                self.answer(dict(HIT, evidence=[x, y]))
                if accept:
                    self.assertEqual(compare_text(a, {"c0": b}), ["c0"])
                else:
                    with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
                        compare_text(a, {"c0": b})

    def test_yellow_zipper_paraphrase(self):
        self.check_both_orders("תיק גב שחור עם רוכסן צהוב", "תרמיל כהה ריצ׳רץ׳ בצבע לימון",
                               "רוכסן צהוב", "רוכסן צבע לימון", accept=True)

    def test_hebrew_counts_and_controls(self):
        self.check_both_orders("שלט עם שלושה כפתורים", "שלט עם שלושה לחצנים",
                               "שלושה כפתורים", "שלושה לחצנים", accept=True)
        self.check_both_orders(SOURCE, ITEM, "שני כיסים", "זוג כיסים", accept=True)

    def test_unrelated_counts_are_not_compared(self):
        self.check_both_orders("תיק עם שני כיסים ורוכסן צהוב", "תרמיל עם שלושה תאים ורוכסן צהוב",
                               "רוכסן צהוב", "רוכסן צהוב", accept=True)

    def test_identical_colour_on_different_parts_is_insufficient(self):
        self.check_both_orders("תיק עם כיס אדום", "תיק עם רוכסן אדום", "כיס אדום", "רוכסן אדום")

    def test_conflicting_colours_of_quoted_part(self):
        self.check_both_orders("תיק עם רוכסן אדום", "תיק עם רוכסן כחול",
                               "רוכסן אדום", "רוכסן כחול")

    def test_omitted_negation_is_detected(self):
        for negation in ("בלי", "ללא", "אין", "לא"):
            self.check_both_orders("תיק עם רוכסן", f"תיק {negation} רוכסן", "רוכסן", "רוכסן")

    def test_unquoted_conflicting_counts(self):
        self.check_both_orders(SOURCE, "תרמיל כחול עם שלושה כיסים", "כחול", "כחול")
        self.check_both_orders("תיק שחור עם תא אחד", "תיק שחור עם שלושה תאים", "שחור", "שחור")
        self.check_both_orders("שלט שחור עם שני לחצנים", "שלט שחור עם ארבעה כפתורים",
                               "שחור", "שחור")

    def test_conflicting_capacity_or_screen_size(self):
        self.check_both_orders("דיסק 64GB עם טבעת", "דיסק 128GB עם טבעת", "טבעת", "טבעת")
        self.check_both_orders("טאבלט שחור 11 אינץ׳", "טאבלט שחור 8 אינץ׳", "שחור", "שחור")

    def test_same_measurement_in_two_notations(self):
        self.check_both_orders("דיסק 32GB", "זיכרון 32 ג׳יגה", "32GB", "32GB", accept=True)

    def test_description_without_a_distinguishing_feature(self):
        self.check_both_orders("שעון כחול", "שעון כחול", "שעון", "שעון")

    def test_cannot_hide_negated_colour(self):
        self.check_both_orders("ארנק כחול", "ארנק לא כחול", "כחול", "כחול")

    def test_equivalent_colour_phrase(self):
        self.check_both_orders("כיסוי טורקיז", "כיסוי כחול ירקרק",
                               "טורקיז", "כחול ירקרק", accept=True)

    def test_mesh_synonym_with_context(self):
        self.check_both_orders("תיק עם כיס רשת", "תרמיל עם תא בד רשת",
                               "כיס רשת", "תא בד רשת", accept=True)

    def test_transport_failures_still_reach_the_worker(self):
        for failure in (TimeoutError, ConnectionError):
            self.post.side_effect = failure("temporary")
            with self.assertRaises(failure):
                compare_text(SOURCE, {"c0": ITEM})


if __name__ == "__main__":
    unittest.main()
