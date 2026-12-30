"""J09A / AB#109. Exercise the worker boundary using synthetic HTTP answers only."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from matching_engine import compare_text, rank_text


DEV = Path(__file__).parent / "fixtures/text_matching/cases.json"
REMOTE = next(row for row in json.loads(DEV.read_text(encoding="utf-8"))
              if row["case_id"] == "DEV-006")


def suggestion(query, candidate, label="c0"):
    return {"label": label, "evidence": [query, candidate]}


class QualityTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict("os.environ", {"GEMINI_API_KEY": "offline-key"})
        env.start()
        self.addCleanup(env.stop)
        transport = patch("matching_gemini._post")
        self.post = transport.start()
        self.addCleanup(transport.stop)

    def answer(self, *rows):
        text = json.dumps({"matches": list(rows)})
        answer = {"finishReason": "STOP", "content": {"parts": [{"text": text}]}}
        self.post.return_value = json.dumps({"candidates": [answer]}).encode()

    def both(self, a, b, x, y, *, accept=False):
        for query, candidate, first, second in ((a, b, x, y), (b, a, y, x)):
            with self.subTest(reversed=query == b):
                self.answer(suggestion(first, second))
                if accept:
                    self.assertEqual(compare_text(query, {"local": candidate}), ["local"])
                else:
                    with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
                        compare_text(query, {"local": candidate})

    def test_dev006_original_and_edits_in_either_order(self):
        for lost, found in (("", ""), (" פס כחול", ""), (" פס כחול", " פס כחול")):
            with self.subTest(loss_edit=bool(lost), find_edit=bool(found)):
                self.both(REMOTE["lost"] + lost, REMOTE["found"] + found,
                          "שלושה כפתורים", "שלושה לחצנים", accept=True)

    def test_real_empty_shape_is_not_overridden_by_the_client(self):
        self.answer()
        self.assertEqual(compare_text(REMOTE["lost"] + " פס כחול", {"a": REMOTE["found"]}), [])
        self.post.assert_called_once()

    def test_instruction_and_filtered_data_are_sent_separately(self):
        self.answer()
        compare_text(REMOTE["lost"] + " פס כחול רמז: צהוב",
                     {"server-key": REMOTE["found"] + " קוד 7890 סגול"})
        request = json.loads(self.post.call_args.args[1])
        prompt = request["systemInstruction"]["parts"][0]["text"].lower()
        for instruction in ("missing detail is unknown", "same part", "negation", "contiguous"):
            self.assertIn(instruction, prompt)
        body = request["contents"][0]["parts"][0]["text"]
        descriptions = json.loads(body)
        self.assertEqual(set(descriptions), {"query", "candidates"})
        self.assertEqual(set(descriptions["candidates"]), {"c0"})
        self.assertIn("פס כחול", descriptions["query"])
        self.assertNotIn("פס כחול", descriptions["candidates"]["c0"])
        for forbidden in ("DEV-", "server-key", "offline-key", "צהוב", "סגול", "7890"):
            self.assertNotIn(forbidden, body)

    def test_generic_type_color_or_material_alone_is_insufficient(self):
        for phrase in ("תיק גב כחול", "אוזניות שחורות", "ארנק עור", "תיק עם רוכסן",
                       "טלפון נייד שחור", "דיסק און קי", "קלמר כתום"):
            with self.subTest(phrase=phrase):
                self.both(phrase, phrase, phrase, phrase)

    def test_supported_feminine_count_and_synonyms(self):
        self.both("ילקוט ירוק עם 2 רצועות", "תרמיל עם זוג רצועות",
                  "שתי רצועות", "זוג רצועות", accept=True)

    def test_spelling_and_shape_with_synonymous_part(self):
        self.both("אזניות עם מדבקה עגולה", "אוזניות עם סטיקר עגול",
                  "מדבקה עגולה", "סטיקר עגול", accept=True)

    def test_same_feature_on_clearly_different_objects(self):
        self.both("ארנק עם שני תאים", "מזוודה עם שני תאים", "שני תאים", "שני תאים")

    def test_new_detail_is_unknown_until_explicitly_contradicted(self):
        bag = "תרמיל עם שלושה כיסים"
        left = bag + " עם רצועה כתומה"
        self.both(left, bag, "שלושה כיסים", "שלושה כיסים", accept=True)
        for suffix in (" ללא רצועה", " עם רצועה שחורה", " עם רצועה שאינה כתומה"):
            self.both(left, bag + suffix, "שלושה כיסים", "שלושה כיסים")

    def test_negation_has_local_scope(self):
        base = "קלמר עם שתי לולאות"
        self.both(base + " ופס כחול", base + " ללא פס אדום", "שתי לולאות", "שתי לולאות", accept=True)
        self.both(base + " ופס כחול", base + " ללא פס כחול", "שתי לולאות", "שתי לולאות")

    def test_damage_denied_on_both_sides_cannot_be_quoted_as_damage(self):
        self.both("מסך לא סדוק", "מסך שאינו סדוק", "סדוק", "סדוק")

    def test_damage_contradicts_no_damage_on_the_same_component(self):
        self.both("מזוודה עם שני תאים וידית שבורה", "טרולי עם שני תאים וידית לא שבורה",
                  "שני תאים", "שני תאים")

    def test_unquoted_stripe_color_overrules_supported_count(self):
        self.both("שלט עם ארבעה לחצנים ופס לבן", "שלט עם ארבעה כפתורים ופס אדום",
                  "ארבעה לחצנים", "ארבעה כפתורים")

    def test_unquoted_accessory_conflicts(self):
        for first, second in (("פס כחול", "בלי פס"), ("ידית קדמית", "ידית אחורית"),
                              ("רוכסן בצד שמאל", "רוכסן בצד ימין"),
                              ("שתי ידיות", "שלוש ידיות"),
                              ("רוכסן", "נטול רוכסן"), ("רוכסן", "רוכסן חסר")):
            with self.subTest(first=first):
                self.both("קלמר עם מדבקה עגולה " + first, "קלמר עם סטיקר עגול " + second,
                          "מדבקה עגולה", "סטיקר עגול")

    def test_object_and_component_colors_are_separate(self):
        self.both("תיק כחול עם כיס רשת", "תרמיל עם כיס רשת ורוכסן אדום",
                  "כיס רשת", "כיס רשת", accept=True)
        self.both("תיק כחול עם כיס רשת", "תרמיל אדום עם כיס רשת",
                  "כיס רשת", "כיס רשת")

    def test_unrelated_parts_do_not_inherit_negation(self):
        self.both("ילקוט עם שני תאים וידית לא כחולה", "תיק עם שני תאים ופס כחול",
                  "שני תאים", "שני תאים", accept=True)

    def test_contradictory_accessory_colors_cannot_be_swapped(self):
        self.both("תיק עם כיס רשת ופס צהוב ורוכסן שחור",
                  "תרמיל עם כיס רשת ופס שחור ורוכסן צהוב", "כיס רשת", "כיס רשת")

    def test_contradictory_sticker_shapes(self):
        self.both("שעון עם רצועה אדומה וסטיקר עגול", "שעון עם רצועה אדומה ומדבקה משולשת",
                  "רצועה אדומה", "רצועה אדומה")

    def test_batch_failure_has_static_diagnostic_only(self):
        query = "תיק עם שני כיסים ופס ירוק"
        conflict = "תרמיל עם שני כיסים ופס אדום"
        self.answer(suggestion("שני כיסים", "שני כיסים"), suggestion("שני כיסים", "שני כיסים", "c1"))
        with self.assertLogs("matching_validation", level="INFO") as log:
            with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
                rank_text(query, {"a-local-id": query, "b-local-id": conflict})
        self.assertEqual([record.getMessage() for record in log.records],
                         ["matching_rejection=conflicting_facts"])

    def test_unusable_description_cannot_turn_into_a_miss(self):
        for source, candidate, code in (("עובד ותיק", "תיק עם כיס", "no_query_text"),
                                        ("תיק עם כיס", "טלפון 0500000000", "no_candidate_text")):
            with self.assertRaisesRegex(ValueError, "^" + code + "$"):
                compare_text(source, {"a": candidate})
        self.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
